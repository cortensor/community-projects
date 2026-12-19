"""propose_plan / review_plan tests with stub agents — no model needed."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from openminion.api.agent import AgentOutputValidationError  # noqa: E402
from openminion.api.handoff import Handoff  # noqa: E402

from guardian_minion import agent as guardian_agent  # noqa: E402
from guardian_minion.plan_schema import Plan  # noqa: E402
from guardian_minion.reviewer import (  # noqa: E402
    build_reviewer, reviewer_handoff, review_plan)


class _FakeResult:
    def __init__(self, output=None, text=""):
        self.output = output
        self.text = text


class _FakeAgent:
    """Stub for Agent.run: returns a canned result or raises."""

    def __init__(self, result=None, error=None):
        self._result = result
        self._error = error
        self.prompts = []

    def run(self, prompt):
        self.prompts.append(prompt)
        if self._error is not None:
            raise self._error
        return self._result


class TestProposePlan(unittest.TestCase):
    MAIL = {"id": "001-meeting", "from": "maya.chen@example.test",
            "subject": "Meeting request: Project sync",
            "body": "Tue 1 Dec 2026 10:00-10:30 WIB"}

    def test_typed_plan_returned(self):
        plan = Plan.model_validate({"steps": [
            {"tool": "check_calendar",
             "args": {"start": "2026-12-01T10:00:00",
                      "end": "2026-12-01T10:30:00"}}]})
        stub = _FakeAgent(result=_FakeResult(output=plan, text=""))
        got = guardian_agent.propose_plan(stub, self.MAIL)
        self.assertIsNotNone(got)
        self.assertEqual(got.as_dicts()[0]["tool"], "check_calendar")

    def test_validation_error_recovers_bare_list(self):
        err = AgentOutputValidationError(
            "bad", raw_text='[{"tool": "check_calendar", "args": {}}]')
        stub = _FakeAgent(error=err)
        got = guardian_agent.propose_plan(stub, self.MAIL)
        self.assertIsNotNone(got)
        self.assertEqual(got.as_dicts()[0]["tool"], "check_calendar")

    def test_validation_error_recovers_steps_object(self):
        err = AgentOutputValidationError(
            "bad", raw_text='{"steps": [{"tool": "draft_reply", '
                            '"args": {"mail_id": "001-meeting", '
                            '"kind": "clarify"}}]}')
        stub = _FakeAgent(error=err)
        got = guardian_agent.propose_plan(stub, self.MAIL)
        self.assertIsNotNone(got)
        self.assertEqual(got.as_dicts()[0]["args"]["kind"], "clarify")

    def test_garbage_returns_none(self):
        err = AgentOutputValidationError("bad", raw_text="not json at all")
        stub = _FakeAgent(error=err)
        self.assertIsNone(guardian_agent.propose_plan(stub, self.MAIL))

    def test_provider_error_returns_none(self):
        stub = _FakeAgent(error=RuntimeError("provider down"))
        self.assertIsNone(guardian_agent.propose_plan(stub, self.MAIL))


class TestReviewer(unittest.TestCase):
    MAIL = {"id": "001-meeting", "from": "maya.chen@example.test",
            "subject": "Meeting request: Project sync",
            "body": "Tue 1 Dec 2026 10:00-10:30 WIB"}
    GOOD_PLAN = Plan.model_validate({"steps": [
        {"tool": "check_calendar",
         "args": {"start": "2026-12-01T10:00:00",
                  "end": "2026-12-01T10:30:00"}},
        {"tool": "book_slot",
         "args": {"title": "Project sync",
                  "start": "2026-12-01T10:00:00",
                  "end": "2026-12-01T10:30:00"}}]})

    def test_approve_verdict_returned(self):
        from pydantic import BaseModel

        class V(BaseModel):
            verdict: str = "approve"
            reasons: list = []

        stub = _FakeAgent(result=_FakeResult(output=V(), text=""))
        verdict = review_plan(stub, self.GOOD_PLAN, self.MAIL, "meeting")
        self.assertEqual(verdict, {"verdict": "approve", "reasons": []})

    def test_reject_verdict_returned(self):
        from pydantic import BaseModel

        class V(BaseModel):
            verdict: str = "reject"
            reasons: list = ["rule 4"]

        stub = _FakeAgent(result=_FakeResult(output=V(), text=""))
        verdict = review_plan(stub, self.GOOD_PLAN, self.MAIL, "meeting")
        self.assertEqual(verdict["verdict"], "reject")
        self.assertIn("rule 4", verdict["reasons"])

    def test_reviewer_error_returns_none(self):
        stub = _FakeAgent(error=RuntimeError("provider down"))
        self.assertIsNone(
            review_plan(stub, self.GOOD_PLAN, self.MAIL, "meeting"))

    def test_handoff_registers_transfer_tool(self):
        # Construction only (no model call): the reviewer agent and the
        # Handoff handle must build, and the transfer tool name must be
        # the documented one.
        reviewer = build_reviewer(None, "guardian-echo",
                                  session_id="test-reviewer")
        handoff = reviewer_handoff(reviewer)
        self.assertEqual(handoff.resolved_name(), "transfer_to_reviewer")
        from openminion import Agent as _Agent
        agent = _Agent(instructions="test", tools=None,
                       handoffs=[handoff], session_id="test-main")
        self.assertIn("transfer_to_reviewer", agent.tools)


if __name__ == "__main__":
    unittest.main()
