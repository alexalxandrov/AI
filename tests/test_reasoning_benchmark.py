from __future__ import annotations

import unittest
from pathlib import Path

from origin.core.reasoning_benchmark import load_manifest, run_suite

MANIFEST = Path(__file__).parents[1] / "benchmarks" / "reasoning-integration-v0" / "manifest.json"


class ReasoningBenchmarkTests(unittest.TestCase):
    def test_fixed_end_to_end_suite_is_correct_and_deterministic(self):
        report = run_suite(load_manifest(MANIFEST))
        self.assertTrue(report.success, report.to_dict())
        self.assertEqual(report.total, 2)
        self.assertEqual(report.passed, 2)
        self.assertEqual(report.deterministic, 2)


if __name__ == "__main__":
    unittest.main()
