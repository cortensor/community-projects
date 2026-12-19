"""Direct adapter path tests — _complete is stubbed, no network."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from openminion.api.agent import AgentOutputValidationError  # noqa: E402

from guardian_minion import direct as direct_mod  # noqa: E402
from guardian_minion.plan_schema import Plan  # noqa: E402
from guardian_minion.reviewer import ReviewVerdict  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG = REPO_ROOT / ".openminion" / "agents.json"


class TestExtractJson(unittest.TestCase):
    def test_plain_object(self):
        self.assertEqual(
            direct_mod.extract_json('{"steps": []}'), '{"steps": []}')

    def test_markdown_fence(self):
        self.assertEqual(
            direct_mod.extract_json(
                '```json\n{"steps": [{"tool": "check_calendar", "args": {}}]}\n```'),
            '{"steps": [{"tool": "check_calendar", "args": {}}]}')

    def test_prose_around_object(self):
        self.assertEqual(
            direct_mod.extract_json('Here is the plan: {"steps": []} done.'),
            '{"steps": []}')

    def test_bare_list(self):
        self.assertEqual(
            direct_mod.extract_json('[{"tool": "check_calendar"}]'),
            '[{"tool": "check_calendar"}]')


class TestRetryAfter(unittest.TestCase):
    def test_parsed(self):
        self.assertEqual(
            direct_mod._retry_after_seconds(
                "HTTP 402: Free limit reached. Retry after 32s, or get a key"),
            32)

    def test_none_when_absent(self):
        self.assertIsNone(
            direct_mod._retry_after_seconds("HTTP 500: boom"))


class TestLoadProviderConfig(unittest.TestCase):
    def test_pollinations_slot(self):
        cfg = direct_mod.load_provider_config(str(CONFIG),
                                              "guardian-pollinations")
        self.assertEqual(cfg["base_url"], "https://text.pollinations.ai/v1")
        self.assertEqual(cfg["model"], "openai-fast")
        self.assertFalse(cfg["http_connection_reuse_enabled"])


class TestDirectAgent(unittest.TestCase):
    def setUp(self):
        self._orig = direct_mod._complete

    def tearDown(self):
        direct_mod._complete = self._orig

    def test_valid_plan(self):
        direct_mod._complete = lambda *a: (
            '{"steps": [{"tool": "check_calendar", "args": '
            '{"start": "2026-12-01T10:00:00", "end": "2026-12-01T10:30:00"}}]}')
        agent = direct_mod.DirectAgent({}, "sys", Plan)
        result = agent.run("prompt")
        self.assertEqual(result.output.as_dicts()[0]["tool"],
                         "check_calendar")

    def test_bare_list_recovered_via_raw_text(self):
        direct_mod._complete = lambda *a: (
            '[{"tool": "draft_reply", "args": {"mail_id": "001-meeting", '
            '"kind": "clarify"}}]')
        agent = direct_mod.DirectAgent({}, "sys", Plan)
        with self.assertRaises(AgentOutputValidationError) as ctx:
            agent.run("prompt")
        self.assertIn("draft_reply", ctx.exception.raw_text)

    def test_garbage_raises_with_raw_text(self):
        direct_mod._complete = lambda *a: "not json at all"
        agent = direct_mod.DirectAgent({}, "sys", Plan)
        with self.assertRaises(AgentOutputValidationError) as ctx:
            agent.run("prompt")
        self.assertEqual(ctx.exception.raw_text, "not json at all")

    def test_provider_failure_raises(self):
        direct_mod._complete = lambda *a: None
        agent = direct_mod.DirectAgent({}, "sys", Plan)
        with self.assertRaises(RuntimeError):
            agent.run("prompt")

    def test_reviewer_verdict(self):
        direct_mod._complete = lambda *a: (
            '{"verdict": "reject", "reasons": ["rule 4"]}')
        agent = direct_mod.DirectAgent({}, "sys", ReviewVerdict)
        result = agent.run("prompt")
        self.assertEqual(result.output.verdict, "reject")
        self.assertEqual(result.output.reasons, ["rule 4"])


if __name__ == "__main__":
    unittest.main()
