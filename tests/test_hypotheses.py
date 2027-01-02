from __future__ import annotations

import io
import unittest

from origin.core import HypothesisError, HypothesisManager, SQLiteStore, TaskEnvelope, TaskRuntime
from origin.tui.reasoning_stream import StreamRenderer


class HypothesisBranchStreamTests(unittest.TestCase):
    def setUp(self):
        self.store = SQLiteStore(":memory:")
        self.runtime = TaskRuntime(self.store)
        self.task = TaskEnvelope(source_text="Проверить гипотезу", task_type="reasoning.v0")
        self.runtime.submit_task(self.task)
        self.stream = io.StringIO()
        self.manager = HypothesisManager(
            self.runtime,
            on_event=lambda item: StreamRenderer(self.stream).render(item),
        )

    def tearDown(self):
        self.store.close()

    def test_hypothesis_and_branch_lifecycle_is_durable_and_streamed_in_russian(self):
        hypothesis = self.manager.propose(
            self.task.task_id, "Граф содержит путь от A до C",
            rationale="Проверить по рёбрам графа.", hypothesis_id="hyp_path",
        )
        self.assertEqual(hypothesis.status, "proposed")
        hypothesis = self.manager.transition_hypothesis(
            self.task.task_id, hypothesis.hypothesis_id, "testing",
            reason="Запущена проверка существования пути.",
        )
        self.assertEqual(hypothesis.status, "testing")
        branch = self.manager.fork_branch(
            self.task.task_id, hypothesis.hypothesis_id,
            title="Путь через B", condition="A→B и B→C существуют",
            branch_id="branch_via_b",
        )
        self.assertEqual(branch.status, "open")
        branch = self.manager.transition_branch(
            self.task.task_id, branch.branch_id, "running",
            reason="Проверяются оба ребра.",
        )
        self.assertEqual(branch.status, "running")
        branch = self.manager.transition_branch(
            self.task.task_id, branch.branch_id, "supported",
            reason="Оба ребра найдены.",
        )
        self.assertEqual(branch.status, "supported")
        hypothesis = self.manager.transition_hypothesis(
            self.task.task_id, hypothesis.hypothesis_id, "supported",
            reason="Ветвь подтверждена независимой проверкой.",
        )
        self.assertEqual(hypothesis.status, "supported")

        events = self.store.list_events(task_id=self.task.task_id)
        types = [item.event_type for item in events]
        self.assertEqual(types.count("reasoning.hypothesis_created"), 1)
        self.assertEqual(types.count("reasoning.hypothesis_status_changed"), 2)
        self.assertEqual(types.count("reasoning.branch_created"), 1)
        self.assertEqual(types.count("reasoning.branch_status_changed"), 2)
        self.assertTrue(all(item.provenance_ids for item in events if item.event_type.startswith("reasoning.")))
        rendered = self.stream.getvalue()
        self.assertIn("ГИПОТЕЗА СОЗДАНА", rendered)
        self.assertIn("ВЕТВЬ ОТКРЫТА", rendered)
        self.assertIn("ПОДТВЕРЖДЕНА", rendered)
        trace = self.runtime.get_trace(self.task.task_id)
        self.assertGreaterEqual(len(trace.provenance), 6)

    def test_branch_evidence_is_append_only_idempotent_and_provenance_linked(self):
        hypothesis = self.manager.propose(
            self.task.task_id, "Назначение удовлетворяет формуле",
            rationale="Алгоритм построил строку таблицы истинности.",
            hypothesis_id="hyp_evidence",
        )
        branch = self.manager.fork_branch(
            self.task.task_id, hypothesis.hypothesis_id,
            title="Назначение p=И",
            condition="Формула проверяется при p=И.",
            branch_id="branch_evidence",
        )
        self.manager.transition_branch(
            self.task.task_id, branch.branch_id, "running",
            reason="Назначение передано на проверку.",
        )
        evidence = {
            "kind": "truth_table_assignment",
            "assignment": {"p": True},
            "formula_value": True,
            "decision": "supported",
            "reason": "формула истинна при назначении",
        }
        first = self.manager.record_branch_evidence(self.task.task_id, branch.branch_id, evidence)
        second = self.manager.record_branch_evidence(self.task.task_id, branch.branch_id, evidence)
        self.assertEqual(first.evidence_ids, second.evidence_ids)
        self.assertEqual(len(first.evidence_ids), 1)
        evidence_events = [
            item for item in self.store.list_events(task_id=self.task.task_id)
            if item.event_type == "reasoning.branch_evidence_recorded"
        ]
        self.assertEqual(len(evidence_events), 1)
        self.assertEqual(evidence_events[0].payload["evidence"]["assignment"], {"p": True})
        self.assertTrue(evidence_events[0].provenance_ids)
        self.manager.transition_branch(
            self.task.task_id, branch.branch_id, "supported",
            reason="Независимая проверка подтвердила evidence.",
        )
        repeated = self.manager.record_branch_evidence(self.task.task_id, branch.branch_id, evidence)
        self.assertEqual(repeated.status, "supported")
        self.assertEqual(len([
            item for item in self.store.list_events(task_id=self.task.task_id)
            if item.event_type == "reasoning.branch_evidence_recorded"
        ]), 1)
        self.assertIn("ДОКАЗАТЕЛЬСТВО ВЕТВИ", self.stream.getvalue())

    def test_invalid_transitions_and_cross_task_references_are_rejected(self):
        hypothesis = self.manager.propose(
            self.task.task_id, "Проверочная гипотеза", rationale="Проверить.",
            hypothesis_id="hyp_invalid",
        )
        with self.assertRaises(HypothesisError):
            self.manager.transition_hypothesis(
                self.task.task_id, hypothesis.hypothesis_id, "supported",
                reason="Нельзя пропустить стадию проверки.",
            )
        other = TaskEnvelope(source_text="Другая задача", task_type="reasoning.v0")
        self.runtime.submit_task(other)
        with self.assertRaises(HypothesisError):
            self.manager.fork_branch(
                other.task_id, hypothesis.hypothesis_id,
                title="Чужая ветвь", condition="Неверная связь",
            )


    def test_hypothesis_replay_fails_closed_on_orphan_or_invalid_transition(self):
        from dataclasses import replace

        hypothesis = self.manager.propose(
            self.task.task_id, "Проверить replay гипотезы",
            rationale="История должна быть непротиворечивой.", hypothesis_id="hyp_replay",
        )
        transition = self.manager.transition_hypothesis(
            self.task.task_id, hypothesis.hypothesis_id, "testing",
            reason="Начата проверка.",
        )
        event = next(
            item for item in self.store.list_events(task_id=self.task.task_id)
            if item.event_type == "reasoning.hypothesis_status_changed"
        )
        payload = dict(event.payload)
        payload["previous_status"] = "rejected"
        with self.store.transaction():
            self.store._connection.execute(
                "UPDATE events SET record_json = ? WHERE event_id = ?",
                (replace(event, payload=payload).to_json(), event.event_id),
            )
        with self.assertRaisesRegex(HypothesisError, "status mismatch"):
            self.manager.list_hypotheses(self.task.task_id)

    def test_branch_replay_fails_closed_on_invalid_evidence_identity(self):
        from dataclasses import replace

        hypothesis = self.manager.propose(
            self.task.task_id, "Проверить evidence replay",
            rationale="Проверить целостность ветви.", hypothesis_id="hyp_branch_replay",
        )
        branch = self.manager.fork_branch(
            self.task.task_id, hypothesis.hypothesis_id,
            title="Ветвь evidence", condition="Evidence должно быть неизменным.",
            branch_id="branch_replay_evidence",
        )
        self.manager.record_branch_evidence(
            self.task.task_id, branch.branch_id,
            {"kind": "test_evidence", "decision": "supported", "value": 7},
        )
        event = next(
            item for item in self.store.list_events(task_id=self.task.task_id)
            if item.event_type == "reasoning.branch_evidence_recorded"
        )
        payload = dict(event.payload)
        payload["evidence_id"] = "evidence_forged"
        with self.store.transaction():
            self.store._connection.execute(
                "UPDATE events SET record_json = ? WHERE event_id = ?",
                (replace(event, payload=payload).to_json(), event.event_id),
            )
        with self.assertRaisesRegex(HypothesisError, "evidence identity"):
            self.manager.list_branches(self.task.task_id)

    def test_branch_replay_fails_closed_on_orphan_transition(self):
        from dataclasses import replace

        hypothesis = self.manager.propose(
            self.task.task_id, "Проверить orphan branch event",
            rationale="Проверить ссылочную целостность.", hypothesis_id="hyp_orphan_branch",
        )
        branch = self.manager.fork_branch(
            self.task.task_id, hypothesis.hypothesis_id,
            title="Основная ветвь", condition="Состояние должно быть восстановлено.",
            branch_id="branch_orphan",
        )
        self.manager.transition_branch(
            self.task.task_id, branch.branch_id, "running", reason="Начата проверка.",
        )
        event = next(
            item for item in self.store.list_events(task_id=self.task.task_id)
            if item.event_type == "reasoning.branch_status_changed"
        )
        payload = dict(event.payload)
        payload["branch_id"] = "branch_missing"
        with self.store.transaction():
            self.store._connection.execute(
                "UPDATE events SET record_json = ? WHERE event_id = ?",
                (replace(event, payload=payload).to_json(), event.event_id),
            )
        with self.assertRaisesRegex(HypothesisError, "missing branch"):
            self.manager.list_branches(self.task.task_id)


    def test_child_hypothesis_provenance_links_parent_hypothesis(self):
        parent = self.manager.propose(
            self.task.task_id, "Базовая гипотеза", rationale="Исходная проверка.",
            hypothesis_id="hyp_parent_lineage",
        )
        child = self.manager.propose(
            self.task.task_id, "Уточнённая гипотеза", rationale="Уточнить исходную.",
            parent_hypothesis_id=parent.hypothesis_id, hypothesis_id="hyp_child_lineage",
        )
        creation = next(
            event for event in self.store.list_events(task_id=self.task.task_id)
            if event.event_type == "reasoning.hypothesis_created"
            and event.payload["hypothesis_id"] == child.hypothesis_id
        )
        provenance = self.store.get_provenance(creation.provenance_ids[0])
        self.assertTrue(set(parent.provenance_ids).issubset(set(provenance.parent_ids)))
        self.assertEqual(
            self.manager.list_hypotheses(self.task.task_id)[1].hypothesis_id,
            child.hypothesis_id,
        )

    def test_hypothesis_transition_replay_fails_closed_when_provenance_parent_is_removed(self):
        from dataclasses import replace

        hypothesis = self.manager.propose(
            self.task.task_id, "Проверить lineage перехода",
            rationale="Переход обязан ссылаться на предыдущую запись.",
            hypothesis_id="hyp_transition_lineage",
        )
        self.manager.transition_hypothesis(
            self.task.task_id, hypothesis.hypothesis_id, "testing",
            reason="Начата проверка.",
        )
        event = next(
            item for item in self.store.list_events(task_id=self.task.task_id)
            if item.event_type == "reasoning.hypothesis_status_changed"
        )
        provenance = self.store.get_provenance(event.provenance_ids[0])
        corrupted = replace(provenance, parent_ids=())
        with self.store.transaction():
            self.store._connection.execute(
                "UPDATE provenance SET record_json = ? WHERE provenance_id = ?",
                (corrupted.to_json(), provenance.provenance_id),
            )
        with self.assertRaisesRegex(HypothesisError, "lineage omits prior evidence"):
            self.manager.list_hypotheses(self.task.task_id)

    def test_branch_evidence_replay_fails_closed_when_branch_lineage_is_removed(self):
        from dataclasses import replace

        hypothesis = self.manager.propose(
            self.task.task_id, "Проверить lineage evidence",
            rationale="Evidence обязано ссылаться на предыдущие записи.",
            hypothesis_id="hyp_evidence_lineage",
        )
        branch = self.manager.fork_branch(
            self.task.task_id, hypothesis.hypothesis_id,
            title="Проверка lineage", condition="Сохраняется цепочка происхождения.",
            branch_id="branch_evidence_lineage",
        )
        self.manager.transition_branch(
            self.task.task_id, branch.branch_id, "running", reason="Проверка начата.",
        )
        self.manager.record_branch_evidence(
            self.task.task_id, branch.branch_id,
            {"kind": "lineage_test", "decision": "unclassified"},
        )
        event = next(
            item for item in self.store.list_events(task_id=self.task.task_id)
            if item.event_type == "reasoning.branch_evidence_recorded"
        )
        provenance = self.store.get_provenance(event.provenance_ids[0])
        corrupted = replace(provenance, parent_ids=())
        with self.store.transaction():
            self.store._connection.execute(
                "UPDATE provenance SET record_json = ? WHERE provenance_id = ?",
                (corrupted.to_json(), provenance.provenance_id),
            )
        with self.assertRaisesRegex(HypothesisError, "lineage omits prior evidence"):
            self.manager.list_branches(self.task.task_id)

    def test_rejected_hypothesis_cannot_spawn_new_branches(self):
        hypothesis = self.manager.propose(
            self.task.task_id, "Ложная гипотеза", rationale="Контрпример.",
            hypothesis_id="hyp_false",
        )
        self.manager.transition_hypothesis(
            self.task.task_id, hypothesis.hypothesis_id, "rejected",
            reason="Найден контрпример.",
        )
        with self.assertRaises(HypothesisError):
            self.manager.fork_branch(
                self.task.task_id, hypothesis.hypothesis_id,
                title="Недопустимая ветвь", condition="Условие",
            )


if __name__ == "__main__":
    unittest.main()
