from __future__ import annotations

import unittest

from main import build_parser


class AgentPlannerCliTests(unittest.TestCase):
    def test_plan_approval_rejection_and_execution_commands_parse(self):
        parser = build_parser()
        plan = parser.parse_args(["agents", "plan", "request.json"])
        self.assertEqual(plan.agents_command, "plan")
        self.assertEqual(str(plan.request), "request.json")

        approve = parser.parse_args([
            "agents", "approve-plan", "proposal_123",
            "--approved-by", "local_user", "--note", "Разрешаю",
        ])
        self.assertEqual(approve.agents_command, "approve-plan")
        self.assertEqual(approve.approved_by, "local_user")

        reject = parser.parse_args([
            "agents", "reject-plan", "proposal_123",
            "--rejected-by", "local_user", "--reason", "Не запускать",
        ])
        self.assertEqual(reject.agents_command, "reject-plan")
        self.assertEqual(reject.reason, "Не запускать")

        execute = parser.parse_args(["agents", "execute-plan", "proposal_123"])
        self.assertEqual(execute.agents_command, "execute-plan")
        self.assertEqual(execute.proposal_id, "proposal_123")


if __name__ == "__main__":
    unittest.main()
