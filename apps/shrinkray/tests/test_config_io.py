"""Tests for shrinkray.config_io — diffing, validation, atomic writes."""

from __future__ import annotations

import json

import pytest

from shrinkray.config_io import (
    ConfigValidationError,
    load_json_config,
    render_json,
    unified_diff,
    validate_with_openminion,
    write_config_atomic,
)


def test_load_json_config_missing_returns_empty(tmp_path):
    assert load_json_config(tmp_path / "nope.json") == {}


def test_unified_diff_shows_changes():
    old = {"a": 1, "b": {"c": 2}}
    new = {"a": 1, "b": {"c": 3}, "d": []}
    diff = unified_diff(old, new)
    assert "agents.json (current)" in diff
    assert "agents.json (hardened)" in diff
    assert '"c": 2' in diff and '"c": 3' in diff


def test_validate_with_openminion_accepts_valid_candidate():
    candidate = {
        "action_policy": {
            "mode": "ask",
            "default_action": "require_confirm",
            "rules": [
                {"match": {"tool_name": "read_repo_file", "min_risk_class": ""}, "mode": "auto"},
                {"match": {"tool_name": "delete_repo_file", "min_risk_class": ""}, "mode": "block"},
            ],
        }
    }
    config = validate_with_openminion(candidate)
    assert config.action_policy.mode == "ask"
    assert len(config.action_policy.rules) == 2


def test_validate_with_openminion_rejects_glob_rule():
    candidate = {
        "action_policy": {
            "mode": "ask",
            "rules": [
                {"match": {"tool_name": "file.*", "min_risk_class": ""}, "mode": "block"},
            ],
        }
    }
    with pytest.raises(ConfigValidationError):
        validate_with_openminion(candidate)


def test_validate_with_openminion_rejects_tool_category():
    candidate = {
        "action_policy": {
            "mode": "ask",
            "rules": [
                {"match": {"tool_name": "x", "tool_category": "file"}, "mode": "block"},
            ],
        }
    }
    with pytest.raises(ConfigValidationError):
        validate_with_openminion(candidate)


def test_write_config_atomic_creates_backup_and_writes(tmp_path):
    target = tmp_path / "agents.json"
    target.write_text(json.dumps({"old": True}))
    write_config_atomic(target, {"new": True})
    written = json.loads(target.read_text())
    assert written == {"new": True}
    backups = list(tmp_path.glob("agents.backup-*.json"))
    assert len(backups) == 1
    assert json.loads(backups[0].read_text()) == {"old": True}


def test_write_config_atomic_no_leftover_temp(tmp_path):
    target = tmp_path / "agents.json"
    write_config_atomic(target, {"x": 1}, backup=False)
    assert not list(tmp_path.glob(".agents-*.tmp"))
    assert json.loads(target.read_text()) == {"x": 1}


def test_render_json_is_sorted_and_terminated():
    out = render_json({"b": 1, "a": 2})
    assert out.endswith("\n")
    assert out.index('"a"') < out.index('"b"')
