from __future__ import annotations

import unittest

from main import build_parser


class AgentPlannerCliTests(unittest.TestCase):
    def test_plan_approval_rejection_and_execution_commands_parse(self):
        parser = build_parser()
        plan = parser.parse_args(["agents", "plan", "request.json"])
        self.assertEqual(plan.agents_command, "plan")
        self.assertEqual(str(plan.request), "request.json")

        show = parser.parse_args(["agents", "show-plan", "proposal_123"])
        self.assertEqual(show.agents_command, "show-plan")
        self.assertEqual(show.proposal_id, "proposal_123")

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

        cancel = parser.parse_args([
            "agents", "cancel-plan", "proposal_123",
            "--cancelled-by", "local_user", "--reason", "Пока не запускать",
        ])
        self.assertEqual(cancel.agents_command, "cancel-plan")
        self.assertEqual(cancel.cancelled_by, "local_user")

        stop = parser.parse_args([
            "agents", "stop", "workflow_123",
            "--requested-by", "local_user", "--reason", "Остановить выполнение",
        ])
        self.assertEqual(stop.agents_command, "stop")
        self.assertEqual(stop.workflow_id, "workflow_123")

        execute = parser.parse_args(["agents", "execute-plan", "proposal_123"])
        self.assertEqual(execute.agents_command, "execute-plan")
        self.assertEqual(execute.proposal_id, "proposal_123")


if __name__ == "__main__":
    unittest.main()
