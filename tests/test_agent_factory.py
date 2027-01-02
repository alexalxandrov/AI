from __future__ import annotations

import hashlib
from dataclasses import replace
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from origin.agents.factory import (
    AgentFactory,
    AgentFactoryError,
    CandidateNotFoundError,
    CandidateStatus,
    CandidateTransitionError,
    load_agent_spec,
    run_regression_suite,
)
from origin.core.storage import SQLiteStore


def spec(version="0.1.0", **overrides):
    value = {
        "format_version": "1.0.0",
        "agent_id": "arithmetic-helper",
        "name": "Агент точной арифметики",
        "version": version,
        "description": "Декларативный тестовый агент.",
        "purpose": "Вычислять точные арифметические выражения.",
        "autonomy_level": "A0",
        "memory_policy": {"mode": "none", "max_bytes": 0, "retention_seconds": 0},
        "capabilities": [{
            "capability_id": "math.evaluate",
            "version": "0.1.0",
            "scope": ["typed_json_request", "math.exact_arithmetic"],
        }],
        "skill_refs": [],
        "input_contract": {
            "type": "object",
            "required": ["expression"],
            "properties": {"expression": {"type": "string", "maxLength": 4096}},
        },
        "output_contract": {
            "type": "object",
            "required": ["numerator", "denominator"],
            "properties": {
                "numerator": {"type": "integer"},
                "denominator": {"type": "integer", "minimum": 1},
            },
        },
        "budgets": {"max_operations": 1, "max_input_bytes": 4096, "max_output_bytes": 4096},
    }
    value.update(overrides)
    return value


def passed_regression():
    suites = [
        {"suite_id": name, "passed": 1, "total": 1, "deterministic": 1, "success": True}
        for name in (
            "exact_math", "linear_equations", "propositional_logic",
            "horn_deduction", "graph_path", "reasoning_integration",
        )
    ]
    return {"suite_count": 6, "passed_suites": 6, "success": True, "suites": suites}


class AgentFactoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = SQLiteStore(self.root / "origin.sqlite3")
        self.factory = AgentFactory(self.root, self.store)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_spec_hash_is_canonical_and_nested_contracts_are_immutable(self):
        original = spec()
        reordered = dict(reversed(list(original.items())))
        first = self.factory.create_candidate(original)
        second = self.factory.create_candidate(reordered)
        self.assertEqual(first.candidate_id, second.candidate_id)
        self.assertEqual(first.spec.spec_sha256, second.spec.spec_sha256)
        self.assertEqual(first.spec.capabilities[0].scope, (
            "typed_json_request", "math.exact_arithmetic",
        ))
        with self.assertRaises(TypeError):
            first.spec.input_contract["type"] = "string"

    def test_spec_rejects_unknown_fields_invalid_scope_and_privileged_autonomy(self):
        unknown = spec()
        unknown["shell"] = True
        with self.assertRaises(AgentFactoryError):
            self.factory.create_candidate(unknown)

        invalid_scope = spec()
        invalid_scope["capabilities"][0]["scope"] = []
        with self.assertRaises(AgentFactoryError):
            self.factory.create_candidate(invalid_scope)

        privileged = spec(autonomy_level="A4")
        with self.assertRaises(AgentFactoryError):
            self.factory.create_candidate(privileged)

        invalid_constraint = spec()
        invalid_constraint["input_contract"]["properties"]["expression"]["minimum"] = 1
        with self.assertRaises(AgentFactoryError):
            self.factory.create_candidate(invalid_constraint)

    def test_duplicate_json_keys_are_rejected(self):
        path = self.root / "duplicate.json"
        path.write_text('{"format_version":"1.0.0","format_version":"1.0.0"}', encoding="utf-8")
        with self.assertRaises(AgentFactoryError):
            load_agent_spec(path)

    def test_candidate_must_pass_validation_and_explicit_approval_before_activation(self):
        candidate = self.factory.create_candidate(spec())
        with self.assertRaises(CandidateTransitionError):
            self.factory.activate_candidate(candidate.candidate_id, activated_by="user")

        with patch("origin.agents.factory.run_regression_suite", return_value=passed_regression()):
            tested = self.factory.validate_candidate(candidate.candidate_id, actor="validator")
        self.assertEqual(tested.status, CandidateStatus.TESTED)
        self.assertTrue(tested.validation_report["success"])
        self.assertEqual(tested.validation_report["regression"]["passed_suites"], 6)

        with self.assertRaises(CandidateTransitionError):
            self.factory.activate_candidate(candidate.candidate_id, activated_by="user")

        approved = self.factory.approve_candidate(
            candidate.candidate_id, approved_by="user", note="Одобрено после проверки.",
        )
        self.assertEqual(approved.status, CandidateStatus.APPROVED)
        active = self.factory.activate_candidate(candidate.candidate_id, activated_by="user")
        self.assertEqual(active.status, CandidateStatus.ACTIVE)
        record = self.factory.get_active_agent("arithmetic-helper")
        self.assertEqual(record["pointer"]["version"], "0.1.0")
        self.assertEqual(record["artifact"]["spec_sha256"], candidate.spec.spec_sha256)

    def test_candidate_state_event_and_provenance_survive_database_reopen(self):
        candidate = self.factory.create_candidate(spec())
        with patch("origin.agents.factory.run_regression_suite", return_value=passed_regression()):
            self.factory.validate_candidate(candidate.candidate_id)
        self.factory.approve_candidate(candidate.candidate_id, approved_by="reviewer", note="ok")

        provenance = self.store.list_provenance(
            subject_type="agent_candidate", subject_id=candidate.candidate_id,
        )
        events = self.store.list_events(correlation_id=candidate.candidate_id)
        self.assertGreaterEqual(len(provenance), 4)
        self.assertEqual(len(events), len(provenance))
        self.assertTrue(all(event.provenance_ids for event in events))
        self.store.close()
        self.store = SQLiteStore(self.root / "origin.sqlite3")
        self.factory = AgentFactory(self.root, self.store)
        restored = self.factory.get_candidate(candidate.candidate_id)
        self.assertEqual(restored.status, CandidateStatus.APPROVED)
        self.assertEqual(len(restored.transitions), 4)

    def test_skill_reference_requires_active_exact_hash_and_existing_bytes(self):
        skill_bytes = b"# trusted active skill\n"
        digest = hashlib.sha256(skill_bytes).hexdigest()
        skill_path = self.root / "skills" / "active" / "calculator.md"
        skill_path.parent.mkdir(parents=True)
        skill_path.write_bytes(skill_bytes)
        registry_path = self.root / "skills" / "registry.json"
        registry_path.write_text(json.dumps([{
            "id": "calculator", "version": "1.0.0", "sha256": digest,
            "stored_path": "skills/active/calculator.md", "status": "active",
        }]), encoding="utf-8")
        candidate_spec = spec(skill_refs=[{
            "skill_id": "calculator", "version": "1.0.0", "sha256": digest,
        }])
        candidate = self.factory.create_candidate(candidate_spec)
        with patch("origin.agents.factory.run_regression_suite", return_value=passed_regression()):
            tested = self.factory.validate_candidate(candidate.candidate_id)
        self.assertEqual(tested.status, CandidateStatus.TESTED)
        self.assertTrue(any(
            item["check"] == "skill_reference" and item["passed"]
            for item in tested.validation_report["static_checks"]
        ))


    def test_skill_references_select_exact_version_when_same_id_has_history(self):
        sources = {
            "1.0.0": b"# first immutable version\n",
            "2.0.0": b"# second immutable version\n",
        }
        records = []
        hashes = {}
        for version, raw in sources.items():
            digest = hashlib.sha256(raw).hexdigest()
            hashes[version] = digest
            path = self.root / "skills" / "active" / "calculator" / version / "skill.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
            records.append({
                "id": "calculator", "version": version, "sha256": digest,
                "stored_path": str(path.relative_to(self.root)), "status": "active",
            })
        (self.root / "skills" / "registry.json").write_text(
            json.dumps(records), encoding="utf-8",
        )
        candidate = self.factory.create_candidate(spec(skill_refs=[{
            "skill_id": "calculator", "version": "2.0.0",
            "sha256": hashes["2.0.0"],
        }]))
        with patch("origin.agents.factory.run_regression_suite", return_value=passed_regression()):
            tested = self.factory.validate_candidate(candidate.candidate_id)
        self.assertEqual(tested.status, CandidateStatus.TESTED)
        checks = tested.validation_report["static_checks"]
        exact_ref = next(item for item in checks if item["check"] == "skill_reference")
        self.assertEqual(exact_ref["version"], "2.0.0")
        self.assertEqual(exact_ref["sha256"], hashes["2.0.0"])

    def test_pending_skill_is_blocked_and_never_activated(self):
        skill_path = self.root / "skills" / "inbox" / "pending.md"
        skill_path.parent.mkdir(parents=True)
        content = b"# pending\n"
        skill_path.write_bytes(content)
        digest = hashlib.sha256(content).hexdigest()
        (self.root / "skills" / "registry.json").write_text(json.dumps([{
            "id": "pending-skill", "version": "1.0.0", "sha256": digest,
            "stored_path": "skills/inbox/pending.md", "status": "pending_review",
        }]), encoding="utf-8")
        candidate = self.factory.create_candidate(spec(skill_refs=[{
            "skill_id": "pending-skill", "version": "1.0.0", "sha256": digest,
        }]))
        blocked = self.factory.validate_candidate(candidate.candidate_id)
        self.assertEqual(blocked.status, CandidateStatus.BLOCKED)
        with self.assertRaises(CandidateTransitionError):
            self.factory.approve_candidate(candidate.candidate_id, approved_by="user", note="No")

    def test_skill_source_hash_mismatch_blocks_candidate(self):
        original = b"# skill\n"
        path = self.root / "skills" / "active" / "skill.md"
        path.parent.mkdir(parents=True)
        path.write_bytes(original)
        digest = hashlib.sha256(original).hexdigest()
        (self.root / "skills" / "registry.json").write_text(json.dumps([{
            "id": "skill", "version": "1.0.0", "sha256": digest,
            "stored_path": "skills/active/skill.md", "status": "active",
        }]), encoding="utf-8")
        path.write_bytes(b"# changed\n")
        candidate = self.factory.create_candidate(spec(skill_refs=[{
            "skill_id": "skill", "version": "1.0.0", "sha256": digest,
        }]))
        blocked = self.factory.validate_candidate(candidate.candidate_id)
        self.assertEqual(blocked.status, CandidateStatus.BLOCKED)
        self.assertIn("hash mismatch", blocked.validation_report["error"])

    def test_regression_failure_blocks_candidate_and_preserves_report(self):
        candidate = self.factory.create_candidate(spec())
        failure = passed_regression()
        failure["success"] = False
        failure["passed_suites"] = 5
        with patch("origin.agents.factory.run_regression_suite", return_value=failure):
            blocked = self.factory.validate_candidate(candidate.candidate_id)
        self.assertEqual(blocked.status, CandidateStatus.BLOCKED)
        self.assertFalse(blocked.validation_report["success"])

    def test_activation_revalidates_capability_version(self):
        candidate = self.factory.create_candidate(spec())
        with patch("origin.agents.factory.run_regression_suite", return_value=passed_regression()):
            self.factory.validate_candidate(candidate.candidate_id)
        self.factory.approve_candidate(candidate.candidate_id, approved_by="reviewer", note="ok")
        changed_registry = type("ChangedRegistry", (), {
            "get": lambda self, key: type("Capability", (), {"version": "9.9.9"})(),
        })()
        self.factory.registry = changed_registry
        with self.assertRaises(AgentFactoryError):
            self.factory.activate_candidate(candidate.candidate_id, activated_by="user")

    def test_version_activation_and_rollback_restore_immutable_artifact(self):
        first = self.factory.create_candidate(spec("0.1.0"))
        second = self.factory.create_candidate(spec("0.2.0"))
        with patch("origin.agents.factory.run_regression_suite", return_value=passed_regression()):
            for candidate in (first, second):
                self.factory.validate_candidate(candidate.candidate_id)
                self.factory.approve_candidate(candidate.candidate_id, approved_by="reviewer", note="ok")
                self.factory.activate_candidate(candidate.candidate_id, activated_by="operator")
        self.assertEqual(self.factory.get_active_agent("arithmetic-helper")["pointer"]["version"], "0.2.0")
        pointer = self.factory.rollback_agent(
            "arithmetic-helper", target_version="0.1.0", rolled_back_by="operator",
        )
        self.assertEqual(pointer["version"], "0.1.0")
        self.assertEqual(self.factory.get_candidate(first.candidate_id).status, CandidateStatus.ACTIVE)
        self.assertEqual(self.factory.get_candidate(second.candidate_id).status, CandidateStatus.ROLLED_BACK)


    def test_declared_scope_does_not_grant_runtime_permission_and_memory_is_metadata_only(self):
        candidate = self.factory.create_candidate(spec(
            autonomy_level="A1",
            memory_policy={"mode": "ephemeral", "max_bytes": 1024, "retention_seconds": 60},
        ))
        with patch("origin.agents.factory.run_regression_suite", return_value=passed_regression()):
            tested = self.factory.validate_candidate(candidate.candidate_id)
        checks = tested.validation_report["static_checks"]
        permission = next(item for item in checks if item["check"] == "declarative_permissions")
        memory = next(item for item in checks if item["check"] == "memory_policy")
        self.assertFalse(permission["granted"])
        self.assertFalse(memory["implemented"])
        self.assertEqual(permission["autonomy_level"], "A1")

    def test_trusted_repository_baseline_suites_really_execute_and_pass(self):
        report = run_regression_suite()
        self.assertEqual(report["suite_count"], 6)
        self.assertEqual(report["passed_suites"], 6)
        self.assertTrue(report["success"])
        self.assertTrue(all(item["total"] > 0 for item in report["suites"]))


    def test_active_agent_prepares_only_declared_typed_capabilities_with_input_bindings(self):
        candidate = self.factory.create_candidate(spec())
        with patch("origin.agents.factory.run_regression_suite", return_value=passed_regression()):
            self.factory.validate_candidate(candidate.candidate_id)
        self.factory.approve_candidate(candidate.candidate_id, approved_by="reviewer", note="ok")
        self.factory.activate_candidate(candidate.candidate_id, activated_by="operator")

        operations = [{
            "node_id": "sum",
            "capability": "math.evaluate",
            "arguments": {"expression": {"$input": "expression"}},
        }]
        request = self.factory.prepare_execution_request(
            "arithmetic-helper", {"expression": "2+2"}, operations,
        )
        self.assertEqual(request["operations"][0]["arguments"]["expression"], "2+2")
        self.assertEqual(request["request_id"][:6], "agent-")
        repeated = self.factory.prepare_execution_request(
            "arithmetic-helper", {"expression": "2+2"}, operations,
        )
        changed = self.factory.prepare_execution_request(
            "arithmetic-helper", {"expression": "3+3"}, operations,
        )
        self.assertEqual(request["request_id"], repeated["request_id"])
        self.assertNotEqual(request["request_id"], changed["request_id"])

        output = self.factory.validate_agent_output(
            "arithmetic-helper", {"numerator": 4, "denominator": 1},
        )
        self.assertEqual(output["numerator"], 4)

    def test_active_agent_rejects_invalid_inputs_unknown_capabilities_and_outputs(self):
        candidate = self.factory.create_candidate(spec())
        with patch("origin.agents.factory.run_regression_suite", return_value=passed_regression()):
            self.factory.validate_candidate(candidate.candidate_id)
        self.factory.approve_candidate(candidate.candidate_id, approved_by="reviewer", note="ok")
        self.factory.activate_candidate(candidate.candidate_id, activated_by="operator")

        valid_operation = [{
            "node_id": "sum", "capability": "math.evaluate",
            "arguments": {"expression": {"$input": "expression"}},
        }]
        with self.assertRaises(AgentFactoryError):
            self.factory.prepare_execution_request("arithmetic-helper", {"expression": 7}, valid_operation)
        with self.assertRaises(AgentFactoryError):
            self.factory.prepare_execution_request("arithmetic-helper", {"expression": "2+2"}, [{
                "node_id": "bad", "capability": "desktop.click_scoped",
                "arguments": {},
            }])
        with self.assertRaises(AgentFactoryError):
            self.factory.prepare_execution_request("arithmetic-helper", {"expression": "2+2"}, [{
                "node_id": "bad", "capability": "math.evaluate",
                "arguments": {"expression": {"$input": "missing"}},
            }])
        with self.assertRaises(AgentFactoryError):
            self.factory.validate_agent_output(
                "arithmetic-helper", {"numerator": 4, "denominator": 0},
            )
        with self.assertRaises(AgentFactoryError):
            self.factory.validate_agent_output(
                "arithmetic-helper", {"numerator": 4, "denominator": 1, "unexpected": True},
            )

    def test_output_contract_validation_keeps_a_finite_node_budget(self):
        bounded = spec()
        bounded["output_contract"] = {
            "type": "object",
            "required": ["payload"],
            "properties": {
                "payload": {"type": "array", "items": {"type": "integer"}},
            },
        }
        bounded["budgets"]["max_output_bytes"] = 65_536
        candidate = self.factory.create_candidate(bounded)
        with patch("origin.agents.factory.run_regression_suite", return_value=passed_regression()):
            self.factory.validate_candidate(candidate.candidate_id)
        self.factory.approve_candidate(candidate.candidate_id, approved_by="reviewer", note="ok")
        self.factory.activate_candidate(candidate.candidate_id, activated_by="operator")

        # The JSON payload is below the byte budget but exceeds the 8192-node
        # contract-validation budget (root object + array + 8191 integer items).
        with self.assertRaisesRegex(AgentFactoryError, "complexity limit"):
            self.factory.validate_agent_output(
                bounded["agent_id"], {"payload": list(range(8191))},
            )

    def test_active_agent_operation_and_output_budgets_are_enforced(self):
        limited = spec()
        limited["budgets"]["max_operations"] = 1
        limited["budgets"]["max_input_bytes"] = 4
        limited["budgets"]["max_output_bytes"] = 20
        candidate = self.factory.create_candidate(limited)
        with patch("origin.agents.factory.run_regression_suite", return_value=passed_regression()):
            self.factory.validate_candidate(candidate.candidate_id)
        self.factory.approve_candidate(candidate.candidate_id, approved_by="reviewer", note="ok")
        self.factory.activate_candidate(candidate.candidate_id, activated_by="operator")
        operation = {"node_id": "sum", "capability": "math.evaluate",
                     "arguments": {"expression": {"$input": "expression"}}}
        with self.assertRaises(AgentFactoryError):
            self.factory.prepare_execution_request(
                "arithmetic-helper", {"expression": "12345"}, [operation],
            )
        with self.assertRaises(AgentFactoryError):
            self.factory.validate_agent_output(
                "arithmetic-helper", {"numerator": 123456, "denominator": 1},
            )
        with self.assertRaises(AgentFactoryError):
            self.factory.prepare_execution_request(
                "arithmetic-helper", {"expression": "2+2"}, [operation, operation],
            )

    def test_event_failure_rolls_back_candidate_file_and_provenance(self):
        with patch.object(self.factory.events, "publish", side_effect=OSError("journal unavailable")):
            with self.assertRaisesRegex(OSError, "journal unavailable"):
                self.factory.create_candidate(spec())
        self.assertEqual(self.factory.list_candidates(), ())
        self.assertEqual(self.store.list_provenance(
            subject_type="agent_candidate",
            subject_id="candidate_" + hashlib.sha256(
                json.dumps(spec(), ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
            ).hexdigest()[:24],
        ), ())


    def test_candidate_journal_recovers_deleted_or_stale_workspace_snapshot(self):
        candidate = self.factory.create_candidate(spec())
        with patch("origin.agents.factory.run_regression_suite", return_value=passed_regression()):
            tested = self.factory.validate_candidate(candidate.candidate_id)
        path = self.factory._candidate_path(candidate.candidate_id)
        path.unlink()
        restored = self.factory.get_candidate(candidate.candidate_id)
        self.assertEqual(restored.status, CandidateStatus.TESTED)
        self.assertTrue(path.is_file())

        path.write_text(json.dumps({**restored.to_dict(), "status": "draft"}), encoding="utf-8")
        repaired = self.factory.get_candidate(candidate.candidate_id)
        self.assertEqual(repaired.status, CandidateStatus.TESTED)
        self.assertEqual(self.factory.list_candidates(), (repaired,))

    def test_workspace_file_without_durable_creation_event_is_not_a_candidate(self):
        orphan_spec = spec("0.9.0")
        canonical = json.dumps(
            orphan_spec, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False,
        )
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        candidate_id = "candidate_" + digest[:24]
        path = self.factory._candidate_path(candidate_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({
            "candidate_id": candidate_id, "spec": orphan_spec, "status": "draft",
            "created_at": "2027-01-01T00:00:00Z", "updated_at": "2027-01-01T00:00:00Z",
            "transitions": [], "validation_report": None,
            "approved_by": None, "approval_note": None,
        }), encoding="utf-8")
        with self.assertRaises(CandidateNotFoundError):
            self.factory.get_candidate(candidate_id)
        recreated = self.factory.create_candidate(orphan_spec)
        self.assertEqual(recreated.candidate_id, candidate_id)
        self.assertEqual(recreated.status, CandidateStatus.DRAFT)


    def test_public_agent_spec_object_cannot_bypass_spec_validation(self):
        path = self.root / "agent-spec.json"
        path.write_text(json.dumps(spec(), ensure_ascii=False), encoding="utf-8")
        parsed = load_agent_spec(path)
        invalid = replace(parsed, autonomy_level="A4")
        with self.assertRaises(AgentFactoryError):
            self.factory.create_candidate(invalid)

    def test_rollback_is_atomic_when_a_lifecycle_event_fails(self):
        first = self.factory.create_candidate(spec("0.1.0"))
        second = self.factory.create_candidate(spec("0.2.0"))
        with patch("origin.agents.factory.run_regression_suite", return_value=passed_regression()):
            for candidate in (first, second):
                self.factory.validate_candidate(candidate.candidate_id)
                self.factory.approve_candidate(
                    candidate.candidate_id, approved_by="reviewer", note="ok",
                )
                self.factory.activate_candidate(candidate.candidate_id, activated_by="operator")

        before_pointer = self.factory.get_active_agent("arithmetic-helper")["pointer"]
        before_events = self.store.list_events()
        before_provenance = self.store.list_provenance(
            subject_type="agent_candidate", subject_id=first.candidate_id,
        ) + self.store.list_provenance(
            subject_type="agent_candidate", subject_id=second.candidate_id,
        )
        original_publish = self.factory.events.publish
        calls = {"count": 0}

        def fail_third(event):
            calls["count"] += 1
            if calls["count"] == 3:
                raise OSError("injected rollback journal failure")
            return original_publish(event)

        with patch.object(self.factory.events, "publish", side_effect=fail_third):
            with self.assertRaisesRegex(OSError, "injected rollback journal failure"):
                self.factory.rollback_agent(
                    "arithmetic-helper", target_version="0.1.0", rolled_back_by="operator",
                )

        self.assertEqual(self.factory.get_active_agent("arithmetic-helper")["pointer"], before_pointer)
        self.assertEqual(self.factory.get_candidate(first.candidate_id).status, CandidateStatus.ROLLED_BACK)
        self.assertEqual(self.factory.get_candidate(second.candidate_id).status, CandidateStatus.ACTIVE)
        self.assertEqual(self.store.list_events(), before_events)
        after_provenance = self.store.list_provenance(
            subject_type="agent_candidate", subject_id=first.candidate_id,
        ) + self.store.list_provenance(
            subject_type="agent_candidate", subject_id=second.candidate_id,
        )
        self.assertEqual(after_provenance, before_provenance)

    def test_candidate_storage_rejects_symlink_escape(self):
        outside = self.root.parent / (self.root.name + "-outside")
        outside.mkdir()
        try:
            link = self.root / "agents" / "candidates" / "escape"
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(outside, target_is_directory=True)
            with self.assertRaises(AgentFactoryError):
                self.factory._safe_path(link / "file.json")
            inside_target = self.root / "agents" / "inside-target"
            inside_target.mkdir(parents=True, exist_ok=True)
            inside_link = self.root / "agents" / "candidates" / "inside-link"
            inside_link.symlink_to(inside_target, target_is_directory=True)
            with self.assertRaises(AgentFactoryError):
                self.factory._safe_path(inside_link / "file.json")
        finally:
            import shutil
            shutil.rmtree(outside, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
