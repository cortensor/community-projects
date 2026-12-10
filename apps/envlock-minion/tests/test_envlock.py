"""Unit and SDK contract tests for EnvLock Minion."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from envlock_minion.agent import (
    apply_env_remediation,
    plan_env_remediation,
    scan_env_hygiene,
)
from envlock_minion.scanner import (
    apply_remediation_to_disk,
    build_remediation_plan,
    scan_repository,
)

SAMPLE_REPO = Path(__file__).resolve().parent.parent / "samples" / "leaky-repo"


def test_scan_detects_missing_gitignore_leaks_and_drift(tmp_path: Path) -> None:
    target = tmp_path / "repo"
    shutil.copytree(SAMPLE_REPO, target)

    report = scan_repository(target)
    rule_ids = {f["rule_id"] for f in report["findings"]}

    assert report["status"] == "FAIL"
    assert report["hygiene_score"] < 50
    assert report["gitignore_covers_env"] is False
    assert "ENV_NOT_GITIGNORED" in rule_ids
    assert "SECRET_OPENAI_LIKE_KEY" in rule_ids
    assert "DRIFT_MISSING_IN_EXAMPLE" in rule_ids
    assert "REDIS_URL" in report["missing_in_example"]


def test_remediation_plan_is_non_destructive(tmp_path: Path) -> None:
    target = tmp_path / "repo"
    shutil.copytree(SAMPLE_REPO, target)
    before_gitignore = (target / ".gitignore").read_text(encoding="utf-8")
    before_example = (target / ".env.example").read_text(encoding="utf-8")

    plan = build_remediation_plan(target)
    assert plan["needs_gitignore_patch"] is True
    assert plan["needs_example_rewrite"] is True
    assert "OPENAI_API_KEY=REPLACE_ME_OPENAI_API_KEY" in plan["scrubbed_example_preview"]
    assert "sk-demo" not in plan["scrubbed_example_preview"]

    # Disk must remain untouched
    assert (target / ".gitignore").read_text(encoding="utf-8") == before_gitignore
    assert (target / ".env.example").read_text(encoding="utf-8") == before_example


def test_apply_remediation_fixes_gitignore_and_example_without_touching_env(tmp_path: Path) -> None:
    target = tmp_path / "repo"
    shutil.copytree(SAMPLE_REPO, target)
    original_env = (target / ".env").read_text(encoding="utf-8")

    result = apply_remediation_to_disk(target)
    assert ".gitignore" in result["modified_files"]
    assert ".env.example" in result["modified_files"]
    assert result["gitignore_covers_env"] is True

    # .env must never be modified or deleted
    assert (target / ".env").read_text(encoding="utf-8") == original_env

    post = scan_repository(target)
    rule_ids = {f["rule_id"] for f in post["findings"]}
    assert "ENV_NOT_GITIGNORED" not in rule_ids
    assert "DRIFT_MISSING_IN_EXAMPLE" not in rule_ids
    assert not any(f["file"] == ".env.example" for f in post["findings"])


def test_openminion_tools_return_valid_json(tmp_path: Path) -> None:
    target = tmp_path / "repo"
    shutil.copytree(SAMPLE_REPO, target)

    scan_out = json.loads(scan_env_hygiene(str(target)))
    plan_out = json.loads(plan_env_remediation(str(target)))
    apply_out = json.loads(apply_env_remediation(str(target)))

    assert scan_out["status"] == "FAIL"
    assert plan_out["needs_gitignore_patch"] is True
    assert apply_out["gitignore_covers_env"] is True
