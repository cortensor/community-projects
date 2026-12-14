"""Offline tests for PR Saring (no model, no network).

Run:  .venv/bin/python -m unittest discover -s tests -v
"""

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pr_saring import github, memory
from pr_saring.config import build_config, resolve_provider
from pr_saring.models import PRReview
from pr_saring.report import render_markdown, write_report
from pr_saring.tools import RunContext, make_tools


def sample_review() -> PRReview:
    return PRReview.model_validate(
        {
            "verdict": "request-changes",
            "summary": "Adds the feature but misses tests and leaks a token.",
            "checks": {
                "has_tests": False,
                "docs_updated": False,
                "secrets_risk": True,
                "breaking_change": False,
                "notes": "token in the diff",
            },
            "findings": [
                {
                    "file": "src/app.py",
                    "line": 42,
                    "severity": "blocker",
                    "category": "security",
                    "summary": "Hardcoded API token in the diff.",
                    "evidence": 'TOKEN = "sk-..."',
                    "suggestion": "Read the token from the environment.",
                },
                {
                    "file": "src/app.py",
                    "line": 10,
                    "severity": "major",
                    "category": "tests",
                    "summary": "New behaviour has no tests.",
                    "evidence": "+def new_feature():",
                    "suggestion": "Add a unit test for new_feature.",
                },
            ],
        }
    )


class TestSchema(unittest.TestCase):
    def test_review_validates(self):
        review = sample_review()
        self.assertEqual(review.verdict, "request-changes")
        self.assertEqual(len(review.findings), 2)

    def test_review_rejects_bad_verdict(self):
        data = sample_review().model_dump()
        data["verdict"] = "maybe"
        with self.assertRaises(Exception):
            PRReview.model_validate(data)

    def test_submit_review_tool_schema(self):
        ctx = RunContext(owner="o", repo="r", number=1,
                         workdir="/tmp", memory_path="/tmp/memory.json")
        tools = make_tools(ctx)
        submit = [t for t in tools if getattr(t, "tool_decl", None)
                  and t.tool_decl.name == "submit_review"]
        self.assertEqual(len(submit), 1)
        decl = submit[0].tool_decl
        self.assertTrue(decl.dangerous is False)
        # The tool args schema must carry the full PRReview shape.
        schema = decl.args_model.model_json_schema()
        props = schema.get("properties", {})
        self.assertIn("review", props)
        review_schema = props["review"]
        # Pydantic inlines $defs; resolve the reference if present.
        if "$ref" in review_schema:
            ref = review_schema["$ref"].split("/")[-1]
            review_schema = schema["$defs"][ref]
        for field in ("verdict", "summary", "checks", "findings"):
            self.assertIn(field, review_schema.get("properties", {}))

    def test_tool_names(self):
        ctx = RunContext(owner="o", repo="r", number=1,
                         workdir="/tmp", memory_path="/tmp/memory.json")
        names = sorted(t.tool_decl.name for t in make_tools(ctx))
        self.assertEqual(names, ["get_pr", "get_pr_diff", "list_pr_files",
                                 "recall_past_reviews", "submit_review"])


class TestGithubHelpers(unittest.TestCase):
    def test_truncate_diff_short(self):
        diff, truncated = github.truncate_diff("abc", limit=100)
        self.assertEqual((diff, truncated), ("abc", False))

    def test_truncate_diff_long(self):
        diff = "x\n" * 5000
        capped, truncated = github.truncate_diff(diff, limit=1000)
        self.assertTrue(truncated)
        self.assertLess(len(capped), 1200)
        self.assertIn("truncated", capped)

    def test_evidence_pack_with_mocked_gh(self):
        pr = {"title": "T", "user": {"login": "a"}, "state": "open",
              "body": "b", "additions": 3, "deletions": 1, "changed_files": 1}
        files = [{"filename": "f.py", "status": "added",
                  "additions": 3, "deletions": 0}]
        with mock.patch.object(github, "get_pr", return_value=pr), \
             mock.patch.object(github, "list_pr_files", return_value=files), \
             mock.patch.object(github, "get_pr_diff", return_value="+x\n"):
            pack = github.evidence_pack("o", "r", 7)
        self.assertEqual(pack["repo"], "o/r")
        self.assertEqual(pack["title"], "T")
        self.assertEqual(pack["files"][0]["filename"], "f.py")
        self.assertFalse(pack["diff_truncated"])

    def test_render_comment(self):
        body = github.render_comment(sample_review().model_dump(), "o/r", 7)
        self.assertIn("request-changes", body)
        self.assertIn("Hardcoded API token", body)
        self.assertIn("PR Saring", body)


class TestReportAndMemory(unittest.TestCase):
    def test_write_report_roundtrip(self):
        review = sample_review()
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_report(review, repo="o/r", number=7, title="T",
                                 author="a", model="m", run_dir=tmp)
            with open(paths["review_md"], encoding="utf-8") as fh:
                md = fh.read()
            with open(paths["review_json"], encoding="utf-8") as fh:
                data = json.load(fh)
        self.assertIn("request-changes", md)
        self.assertIn("Hardcoded API token", md)
        self.assertEqual(data["verdict"], "request-changes")
        self.assertEqual(data["number"], 7)

    def test_memory_record_recall(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "memory.json")
            data = memory.load(path)
            memory.record(data, repo="o/r", number=7, title="T",
                          verdict="approve", findings_count=0,
                          model="m", run_dir=tmp)
            memory.record(data, repo="o/r", number=8, title="U",
                          verdict="comment", findings_count=1,
                          model="m", run_dir=tmp)
            memory.save(data, path)
            loaded = memory.load(path)
            self.assertEqual(len(memory.recall(loaded, "o/r", 7)), 1)
            self.assertEqual(len(memory.recall_repo(loaded, "o/r")), 2)
            self.assertEqual(memory.recall_repo(loaded, "o/r")[0]["number"], 8)


class TestConfig(unittest.TestCase):
    def test_pollinations_default(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("PR_SARING_PROVIDER", None)
            os.environ.pop("PROVIDER_BASE_URL", None)
            os.environ.pop("PROVIDER_MODEL", None)
            os.environ.pop("PROVIDER_API_KEY", None)
            os.environ.pop("OPENAI_COMPATIBLE_API_KEY", None)
            provider = resolve_provider()
        self.assertEqual(provider["base_url"],
                         "https://text.pollinations.ai/openai")
        self.assertEqual(provider["model"], "openai")

    def test_build_config_shape(self):
        cfg = build_config({"name": "pollinations",
                            "base_url": "https://example.test/v1",
                            "model": "m1", "api_key": "k"})
        self.assertEqual(cfg["providers"]["openai"]["base_url"],
                         "https://example.test/v1")
        self.assertEqual(cfg["agents"]["pr-saring"]["model_connections"]
                         ["custom-openai-compatible"]["models"], ["m1"])


if __name__ == "__main__":
    unittest.main()
