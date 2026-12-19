"""Unit tests for local JSON extraction + validation of model text."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from triageminion.parse import (  # noqa: E402
    DecisionParseError,
    extract_json_object,
    parse_decision,
)

VALID = (
    '{"category": "bug", "severity": "high", '
    '"summary": "Login fails after password reset.", '
    '"duplicate_of": null, "duplicate_confidence": 0.0, '
    '"reply_draft": "Thanks, we are looking into it.", '
    '"rationale": "HTTP 500 on a core flow."}'
)


class ExtractJsonObjectTest(unittest.TestCase):
    def test_bare_object(self) -> None:
        self.assertEqual(extract_json_object(VALID), VALID)

    def test_fenced_object(self) -> None:
        text = f"```json\n{VALID}\n```"
        decision = parse_decision(text)
        self.assertEqual(decision.category.value, "bug")

    def test_prose_wrapped_object(self) -> None:
        text = (
            "openminion: The issue involves a password reset returning a "
            "server error. Here is my classification:\n"
            + VALID
            + "\nLet me know if you need anything else."
        )
        decision = parse_decision(text)
        self.assertEqual(decision.severity.value, "high")

    def test_prefers_object_with_category(self) -> None:
        text = '{"note": "thinking out loud"} some words ' + VALID
        self.assertEqual(extract_json_object(text), VALID)

    def test_braces_inside_strings_do_not_break_balance(self) -> None:
        payload = VALID.replace(
            "Thanks, we are looking into it.",
            "Use {curly} braces in the template.",
        )
        decision = parse_decision(payload)
        self.assertIn("{curly}", decision.reply_draft)

    def test_no_json_raises(self) -> None:
        with self.assertRaises(DecisionParseError):
            parse_decision("The issue is clearly a bug, quite severe.")

    def test_invalid_enum_raises(self) -> None:
        bad = VALID.replace('"category": "bug"', '"category": "defect"')
        with self.assertRaises(DecisionParseError):
            parse_decision(bad)

    def test_missing_field_raises(self) -> None:
        bad = '{"category": "bug", "severity": "high"}'
        with self.assertRaises(DecisionParseError):
            parse_decision(bad)


if __name__ == "__main__":
    unittest.main()
