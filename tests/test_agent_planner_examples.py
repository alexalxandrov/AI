from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from origin.agents.factory import AgentFactory, load_agent_spec
from origin.core.storage import SQLiteStore


ROOT = Path(__file__).resolve().parents[1]


class AgentPlannerExamplesTests(unittest.TestCase):
    def test_reference_agent_specs_and_typed_task_request_are_valid(self):
        with tempfile.TemporaryDirectory() as temporary, SQLiteStore(":memory:") as store:
            factory = AgentFactory(Path(temporary), store)
            executor = load_agent_spec(ROOT / "examples" / "agents" / "math-specialist.json")
            verifier = load_agent_spec(ROOT / "examples" / "agents" / "math-verifier.json")
            executor_candidate = factory.create_candidate(executor)
            verifier_candidate = factory.create_candidate(verifier)
            self.assertEqual(executor_candidate.spec.agent_id, "math-specialist")
            self.assertEqual(verifier_candidate.spec.agent_id, "math-verifier")
            self.assertEqual(
                [item.capability_id for item in executor_candidate.spec.capabilities],
                ["math.evaluate"],
            )
            self.assertEqual(
                [item.capability_id for item in verifier_candidate.spec.capabilities],
                ["math.verify_rational"],
            )
            request = json.loads((ROOT / "examples" / "tasks" / "math-evaluate.json").read_text(encoding="utf-8"))
            self.assertEqual(request["task_type"], "math.evaluate")
            self.assertTrue(request["requires_verification"])


if __name__ == "__main__":
    unittest.main()
