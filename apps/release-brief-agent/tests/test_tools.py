import json
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from tools import parse_commits, render_changelog, summarize_commits  # noqa: E402

SAMPLE = """\
a1b2c3d feat(api): add session export
e4f5a6b fix!: drop legacy token format
1234567 docs: clarify setup steps
random non-conventional line
"""


class TestTools(unittest.TestCase):
    def test_parse_keeps_every_line(self):
        records = parse_commits(SAMPLE)
        self.assertEqual(len(records), 4)
        self.assertEqual(records[3]["type"], "other")

    def test_breaking_flag_and_scope(self):
        records = parse_commits(SAMPLE)
        self.assertTrue(records[1]["breaking"])
        self.assertEqual(records[0]["scope"], "api")
        self.assertEqual(records[0]["hash"], "a1b2c3d")

    def test_summary_counts(self):
        data = json.loads(summarize_commits(SAMPLE))
        self.assertEqual(data["total"], 4)
        self.assertEqual(data["breaking_changes"],
                         ["drop legacy token format"])
        self.assertIn("Features", data["sections"])

    def test_changelog_render(self):
        md = render_changelog(SAMPLE, "v0.2.0")
        self.assertIn("## v0.2.0", md)
        self.assertIn("Breaking changes", md)
        self.assertIn("add session export", md)

    def test_empty_input(self):
        self.assertEqual(json.loads(summarize_commits(""))["total"], 0)
        self.assertIn("No changes", render_changelog(""))


if __name__ == "__main__":
    unittest.main()
