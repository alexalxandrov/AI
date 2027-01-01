            0,
        )
        self.assertEqual(
            self.store._connection.execute(
                "SELECT COUNT(*) FROM verifications WHERE subject_type = 'agent_execution'"
            ).fetchone()[0],
            0,
        )

        recovered = self.runtime.execute(
            "arithmetic-helper", {"expression": "8*8"},
            operations(), bindings(),
        )
        self.assertEqual(recovered.status, AgentExecutionStatus.SUCCEEDED)
        self.assertTrue(recovered.duplicate)
        self.assertEqual(recovered.output, {"numerator": 64, "denominator": 1})
        agent_events = self.store.list_events(event_type="agent.execution_completed")
        self.assertEqual(len(agent_events), 1)
        self.assertTrue(agent_events[0].payload["reasoning_duplicate"])



    def test_multi_node_reference_plan_is_namespaced_without_breaking_dependency_bindings(self):
        plan = [
            {
                "node_id": "first",
                "capability": "math.evaluate",
                "arguments": {"expression": "2+2"},
            },
            {
                "node_id": "second",
                "capability": "math.evaluate",
                "depends_on": ["first"],
                "arguments": {
                    "expression": {"$ref": "first", "path": ["canonical"]},
                },
            },
        ]
        output_map = {
            "numerator": {"$ref": "second", "path": ["numerator"]},
            "denominator": {"$ref": "second", "path": ["denominator"]},
        }
        # Input contract remains required even when this plan uses literal arguments.
        result = self.runtime.execute(
            "arithmetic-helper", {"expression": "unused by this plan"}, plan, output_map,
        )
        self.assertEqual(result.status, AgentExecutionStatus.SUCCEEDED)
        self.assertEqual(result.output, {"numerator": 4, "denominator": 1})
        event = self.store.get_event(result.event_id)
        node_map = event.payload["node_id_map"]
        self.assertEqual(set(node_map), {"first", "second"})
        graph = self.store.list_task_graphs(result.task_id)[0]
        by_id = {node.node_id: node for node in graph.nodes}
        self.assertEqual(by_id[node_map["second"]].dependencies, (node_map["first"],))
        self.assertEqual(
            self.store.get_task(result.task_id).status,
            TaskStatus.SUCCEEDED,
        )

    def test_execution_title_is_part_of_runtime_idempotency_identity(self):
        first = self.runtime.execute(
            "arithmetic-helper", {"expression": "3+4"},
            operations(), bindings(), title="Первый запуск",
        )
        second = self.runtime.execute(
            "arithmetic-helper", {"expression": "3+4"},
            operations(), bindings(), title="Повтор с другим заголовком",
        )
        self.assertNotEqual(first.execution_id, second.execution_id)
        self.assertNotEqual(first.task_id, second.task_id)
        self.assertFalse(second.duplicate)
        self.assertEqual(len(self.store.list_events(event_type="agent.execution_completed")), 2)


    def test_concurrent_identical_invocations_are_serialized_and_idempotent(self):
        def invoke():
            return self.runtime.execute(
                "arithmetic-helper", {"expression": "11*11"},
                operations(), bindings(),
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = list(pool.map(lambda _: invoke(), range(2)))
        self.assertEqual(first.execution_id, second.execution_id)
        self.assertEqual(first.status, AgentExecutionStatus.SUCCEEDED)
        self.assertEqual(second.status, AgentExecutionStatus.SUCCEEDED)
        self.assertEqual(sorted([first.duplicate, second.duplicate]), [False, True])
        self.assertEqual(len(self.store.list_events(event_type="agent.execution_completed")), 1)

    def test_reasoning_failure_is_recorded_without_claiming_output_verification(self):
        streamed = []
        result = self.runtime.execute(
            "arithmetic-helper", {"expression": "1/0"},
            operations(), bindings(), on_event=streamed.append,
        )
        self.assertEqual(result.status, AgentExecutionStatus.FAILED)
        self.assertEqual(result.verification_status, VerificationStatus.NOT_RUN)
        self.assertIsNone(result.output)
        self.assertEqual(self.store.get_task(result.task_id).status, TaskStatus.FAILED)
        event = self.store.get_event(result.event_id)
        self.assertEqual(event.event_type, "agent.execution_failed")
        self.assertIn("ReasoningExecutionError", event.payload["error"])
        self.assertEqual(streamed[0].event.event_type, "agent.execution_started")
        self.assertEqual(streamed[-1].event.event_type, "agent.execution_failed")
        self.assertEqual(streamed[-1].event.payload["verification_status"], "not_run")

    def test_output_binding_failure_is_durably_verified_as_failed(self):
        result = self.runtime.execute(
            "arithmetic-helper", {"expression": "2+2"},
            operations(), bindings(["does_not_exist"]),
        )
        self.assertEqual(result.status, AgentExecutionStatus.FAILED)
        self.assertEqual(result.verification_status, VerificationStatus.FAILED)
        verification = self.store.get_verification(result.verification_id)
        self.assertEqual(verification.status, VerificationStatus.FAILED)
        event = self.store.get_event(result.event_id)
        self.assertEqual(event.event_type, "agent.output_contract_failed")
        self.assertIn("cannot resolve object key", event.payload["error"])

    def test_output_contract_type_failure_is_durably_recorded(self):
        self.store.close()
        self.store = SQLiteStore(self.root / "origin.sqlite3")
        self.factory = AgentFactory(self.root, self.store)
        # Build a second version whose output contract deliberately expects strings.
        candidate = self.factory.create_candidate(agent_spec("0.2.0", output_type="string"))
        with patch("origin.agents.factory.run_regression_suite", return_value=fake_regression()):
            self.factory.validate_candidate(candidate.candidate_id)
        self.factory.approve_candidate(candidate.candidate_id, approved_by="reviewer", note="test")
        self.factory.activate_candidate(candidate.candidate_id, activated_by="operator")
        self.runtime = AgentRuntime(self.root, self.store, factory=self.factory)

        result = self.runtime.execute(
            "arithmetic-helper", {"expression": "2+2"},
            operations(), bindings(),
        )
        self.assertEqual(result.status, AgentExecutionStatus.FAILED)
        self.assertEqual(result.verification_status, VerificationStatus.FAILED)
        self.assertIn("must be a string", result.error)

    def test_unknown_output_node_is_rejected_before_reasoning_task_is_created(self):
        invalid = {
            "numerator": {"$ref": "missing", "path": ["numerator"]},
            "denominator": {"$ref": "sum", "path": ["denominator"]},
        }
        with self.assertRaisesRegex(AgentExecutionError, "unknown operation node"):
            self.runtime.execute(
                "arithmetic-helper", {"expression": "2+2"},
                operations(), invalid,
            )
        self.assertEqual(self.store.list_events(event_type="task.received"), ())

    def test_execution_refuses_active_agent_version_change_during_reasoning(self):
        original_execute = self.runtime.engine.execute

        def switch_version(request, *, on_event=None):
            result = original_execute(request, on_event=on_event)
            # Repoint the runtime to an alternate active version after computation.
            first = self.factory.get_candidate(self.candidate.candidate_id)
            newer = self.factory.create_candidate(agent_spec("0.2.0"))
            with patch("origin.agents.factory.run_regression_suite", return_value=fake_regression()):
                self.factory.validate_candidate(newer.candidate_id)
            self.factory.approve_candidate(newer.candidate_id, approved_by="reviewer", note="switch")
            self.factory.activate_candidate(newer.candidate_id, activated_by="operator")
            return result
