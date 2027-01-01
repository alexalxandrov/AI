from __future__ import annotations

import unittest

from origin.core.models import VerificationStatus
from origin.math.audit import verify_rational_audited


class RationalVerifierTests(unittest.TestCase):
    def test_mismatch_is_a_failed_independent_verdict(self):
        result = verify_rational_audited(
            "2+2", 5, 1, "a" * 64, task_id="task-mismatch",
        )
        self.assertEqual(result.output["verdict"], "failed")
        self.assertEqual(result.output["expected_numerator"], 4)
        self.assertEqual(result.output["expected_denominator"], 1)
        self.assertEqual(result.verification.status, VerificationStatus.PASSED)
        self.assertEqual(result.verification.details["verdict"], "failed")
        self.assertTrue(result.verification.independent)
        self.assertEqual(result.event.event_type, "math.rational_verified")

    def test_unsupported_expression_is_inconclusive_not_passed(self):
        result = verify_rational_audited(
            "2+(", 2, 1, "b" * 64, task_id="task-inconclusive",
        )
        self.assertEqual(result.output["verdict"], "inconclusive")
        self.assertNotIn("expected_numerator", result.output)
        self.assertEqual(result.verification.status, VerificationStatus.PASSED)
        self.assertEqual(result.verification.details["verdict"], "inconclusive")
        self.assertTrue(result.verification.independent)

    def test_output_hash_must_be_a_valid_sha256_digest(self):
        with self.assertRaisesRegex(ValueError, "output_sha256"):
            verify_rational_audited(
                "1+1", 2, 1, "not-a-hash", task_id="task-invalid-hash",
            )


if __name__ == "__main__":
    unittest.main()
