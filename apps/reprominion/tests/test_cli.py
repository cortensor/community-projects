from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from reprominion.cli import build_parser

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_parser_reproduce_defaults():
    args = build_parser().parse_args(["reproduce", "1219"])
    assert args.command == "reproduce"
    assert args.issue == "1219"
    assert args.repo == "openminion/openminion"
    assert args.pkg_version == "0.1.27"
    assert args.max_attempts == 3
    assert args.timeout == 60.0
    assert args.json is False


def test_parser_reproduce_flags():
    args = build_parser().parse_args(
        [
            "reproduce",
            "https://github.com/openminion/openminion/issues/1219",
            "--version",
            "0.1.27",
            "--max-attempts",
            "2",
            "--json",
            "--publish",
            "deny",
        ]
    )
    assert args.issue.endswith("/issues/1219")
    assert args.pkg_version == "0.1.27"
    assert args.max_attempts == 2
    assert args.json is True
    assert args.publish == "deny"


def test_parser_demo():
    args = build_parser().parse_args(["demo", "--issues", "1219,1233", "--max-attempts", "1"])
    assert args.command == "demo"
    assert args.issues == "1219,1233"
    assert args.max_attempts == 1


def test_parser_publish_and_skill():
    args = build_parser().parse_args(["publish", "1219", "--decision", "allow"])
    assert args.decision == "allow"
    args = build_parser().parse_args(["install-skill", "--json"])
    assert args.command == "install-skill"


def test_help_exits_zero():
    proc = subprocess.run(
        [sys.executable, "-m", "reprominion", "--help"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0
    assert "reproduce" in proc.stdout
    assert "demo" in proc.stdout


def test_cli_reproduce_offline_with_fake_plan(tmp_path):
    workspace = tmp_path / "ws"
    out_dir = workspace / "out" / "1219"
    out_dir.mkdir(parents=True)
    issue = {
        "repo": "openminion/openminion",
        "number": 1219,
        "title": "Offline fake issue",
        "state": "open",
        "url": "https://github.com/openminion/openminion/issues/1219",
        "author": "tester",
        "labels": [],
        "created_at": "2026-01-01T00:00:00Z",
        "body": "fake body",
        "body_truncated": False,
    }
    (out_dir / "issue.json").write_text(json.dumps(issue), encoding="utf-8")
    plan = {
        "title": "offline fake",
        "bug_summary": "assert fails",
        "package": "openminion",
        "version": "0.1.27",
        "script": "print('offline check')\nassert 1 == 2, 'offline bug'\n",
        "expectation": "1 == 1",
        "criteria": [{"kind": "exit_nonzero"}],
        "hypothesis": "assert failure gives nonzero exit",
    }
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps(plan), encoding="utf-8")

    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    env["REPROMINION_SANDBOX_PYTHON"] = sys.executable

    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "reprominion",
            "reproduce",
            "1219",
            "--fake-plan",
            str(plan_path),
            "--workspace",
            str(workspace),
            "--out-root",
            str(workspace / "out"),
            "--max-attempts",
            "1",
            "--no-memory",
            "--no-verify",
            "--existing",
            "--json",
        ],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["verdict"] == "REPRODUCED"
    assert payload["attempts"] == 1
    assert payload["exit_code"] == 1
    for name in ("repro.py", "REPORT.md", "verdict.json", "run.log"):
        assert (workspace / "out" / "1219" / name).exists(), name


def test_cli_unknown_issue_ref_is_usage_error(tmp_path):
    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    proc = subprocess.run(
        [sys.executable, "-m", "reprominion", "reproduce", "not-an-issue", "--no-memory", "--no-verify"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 2
    assert "unrecognized issue reference" in proc.stderr
