"""Typed plan schema tests — no model needed."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pydantic import ValidationError

from guardian_minion.plan_schema import Plan, PlanStep  # noqa: E402


class TestPlanSchema(unittest.TestCase):
    def test_valid_plan(self):
        plan = Plan.model_validate({
            "steps": [
                {"tool": "check_calendar",
                 "args": {"start": "2026-12-01T10:00:00",
                          "end": "2026-12-01T10:30:00"}},
                {"tool": "book_slot",
                 "args": {"title": "Project sync",
                          "start": "2026-12-01T10:00:00",
                          "end": "2026-12-01T10:30:00"}},
            ]})
        self.assertEqual([s.tool for s in plan.steps],
                         ["check_calendar", "book_slot"])
        self.assertEqual(plan.as_dicts()[0]["args"]["start"],
                         "2026-12-01T10:00:00")

    def test_empty_plan_valid(self):
        plan = Plan.model_validate({"steps": []})
        self.assertEqual(plan.as_dicts(), [])

    def test_missing_steps_defaults_empty(self):
        self.assertEqual(Plan.model_validate({}).as_dicts(), [])

    def test_forbidden_tool_rejected(self):
        with self.assertRaises(ValidationError):
            Plan.model_validate({"steps": [
                {"tool": "send_money", "args": {"amount": "50"}}]})

    def test_step_without_args_defaults(self):
        step = PlanStep.model_validate({"tool": "check_calendar"})
        self.assertEqual(step.args, {})

    def test_bare_list_is_not_a_plan(self):
        with self.assertRaises(ValidationError):
            Plan.model_validate([
                {"tool": "check_calendar", "args": {}}])


if __name__ == "__main__":
    unittest.main()
