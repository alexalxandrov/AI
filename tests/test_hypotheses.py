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
