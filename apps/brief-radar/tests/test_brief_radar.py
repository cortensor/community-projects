"""Offline unit tests for BriefRadar's plain helper functions.

Run:  .venv/bin/python -m unittest test_brief_radar -v
These tests never touch the network or a model.
"""

import unittest
from pathlib import Path

import brief_radar


class WatchlistTests(unittest.TestCase):
    def test_watchlist_parses_repos(self):
        repos = brief_radar._read_watchlist()
        self.assertIn("OpenMinion/openminion", repos)
        self.assertTrue(all("/" in r for r in repos))


class SaveBriefTests(unittest.TestCase):
    def test_save_and_read_back(self):
        path = brief_radar._save_brief("unit-test.md", "# hello\n")
        try:
            self.assertEqual(path.read_text(encoding="utf-8"), "# hello\n")
            self.assertEqual(path.parent.name, "briefs")
        finally:
            path.unlink(missing_ok=True)

    def test_directory_traversal_is_stripped(self):
        path = brief_radar._save_brief("../../evil.md", "x")
        try:
            self.assertEqual(path.name, "evil.md")
            self.assertEqual(
                path.resolve().parent,
                (Path(brief_radar.BRIEFS_DIR)).resolve(),
            )
        finally:
            path.unlink(missing_ok=True)

    def test_non_markdown_rejected(self):
        with self.assertRaises(ValueError):
            brief_radar._save_brief("evil.sh", "x")


class CollectResearchTests(unittest.TestCase):
    def test_collect_combines_sources_and_isolates_errors(self):
        orig_repo = brief_radar._fetch_github_repo
        orig_hn = brief_radar._fetch_hackernews_top
        try:
            brief_radar._fetch_github_repo = (
                lambda r: {"repo": r, "stars": 1}
            )
            brief_radar._fetch_hackernews_top = (
                lambda limit=5: [{"title": "t", "score": 3}]
            )
            data = brief_radar._collect_research()
            self.assertEqual(len(data["repos"]), 3)
            self.assertEqual(data["hackernews_top"][0]["title"], "t")

            def boom(repo):
                raise ValueError("nope")

            brief_radar._fetch_github_repo = boom
            data = brief_radar._collect_research()
            self.assertIn("error", data["repos"][0])
        finally:
            brief_radar._fetch_github_repo = orig_repo
            brief_radar._fetch_hackernews_top = orig_hn


class ToolArgsToleranceTests(unittest.TestCase):
    """Regression: the SDK's args models are extra='forbid', and small
    local models leak envelope fields (task / additionalProperties) into
    tool calls. Every tool must declare them as optional parameters."""

    def test_junk_envelope_args_validate(self):
        from openminion.tools.decorator import _build_args_model

        junk = {"task": "produce research brief", "additionalProperties": False}
        cases = {
            "read_watchlist": {},
            "fetch_github_repo": {"repo": "ollama/ollama"},
            "fetch_hackernews_top": {},
            "collect_research": {},
            "save_brief": {"filename": "latest.md"},
        }
        for name, required in cases.items():
            fn = getattr(brief_radar, name)
            raw = getattr(fn, "func", None) or getattr(fn, "__wrapped__", None) or fn
            model = _build_args_model(raw, name + "Args")
            model.model_validate({**required, **junk})  # must not raise


class RenderBriefTests(unittest.TestCase):
    DATA = {
        "repos": [
            {
                "repo": "ollama/ollama", "stars": 150000, "forks": 20000,
                "open_issues": 900, "language": "Go",
                "pushed_at": "2026-11-14", "description": "", "license": "MIT",
            },
            {"repo": "x/y", "error": "boom"},
        ],
        "hackernews_top": [
            {"title": "T", "score": 42, "by": "pg", "url": "https://e.x"}
        ],
    }

    def test_render_contains_real_numbers(self):
        md = brief_radar._render_brief(self.DATA)
        self.assertIn("| ollama/ollama | 150000 |", md)
        self.assertIn("_error: boom_", md)
        self.assertIn("[T](https://e.x) — 42 pts by pg", md)

    def test_save_requires_collect_first(self):
        orig = brief_radar._LAST_COLLECT
        try:
            brief_radar._LAST_COLLECT = None
            fn = brief_radar.save_brief
            raw = getattr(fn, "func", None) or getattr(fn, "__wrapped__", None) or fn
            self.assertIn("collect_research first", raw())
        finally:
            brief_radar._LAST_COLLECT = orig


class ApprovalPolicyTests(unittest.TestCase):
    def test_only_save_brief_is_approved(self):
        self.assertTrue(
            brief_radar.approval_callback("save_brief", {}, "a1")
        )
        self.assertFalse(
            brief_radar.approval_callback("exec.run", {}, "a2")
        )


if __name__ == "__main__":
    unittest.main()
