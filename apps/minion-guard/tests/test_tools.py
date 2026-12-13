"""Unit tests for minion_guard domain tools and path confinement."""

from __future__ import annotations

import json
from pathlib import Path
import pytest

from minion_guard.tools import (
    WorkspaceContext,
    audit_secrets_impl,
    build_audit_tools,
    inspect_config_impl,
    scan_workspace_impl,
)


def test_scan_workspace_detects_missing_docs(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("# Demo\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text("[project]\nname='demo'\n", encoding="utf-8")

    res = scan_workspace_impl(tmp_path)
    assert res["ok"] is True
    assert "README.md" in res["present_cortensor_docs"]
    assert "LICENSE" in res["missing_cortensor_docs"]
    assert "PROJECTS.yml" in res["missing_cortensor_docs"]


def test_audit_secrets_redacts_findings_never_raw_value(tmp_path: Path) -> None:
    (tmp_path / ".env.sample").write_text(
        "OPENMINION_DISABLE_SECURITY_POLICY=1\nCORTENSOR_API_KEY=EXAMPLE_PLAIN_VALUE_12345\n",
        encoding="utf-8",
    )
    res = audit_secrets_impl(tmp_path)
    assert res["ok"] is True
    assert res["finding_count"] >= 2
    rules = {f["rule"] for f in res["findings"]}
    assert "DISABLE_SECURITY_POLICY" in rules
    assert "INLINE_API_KEY_VALUE" in rules
    serialized = json.dumps(res)
    assert "EXAMPLE_PLAIN_VALUE_12345" not in serialized


def test_inspect_config_flags_inline_key_session1_and_empty_agents(tmp_path: Path) -> None:
    (tmp_path / "openminion.yaml").write_text(
        "providers:\n  cortensor:\n    api_key: dummy_value\n    session_id: 1\n",
        encoding="utf-8",
    )
    res = inspect_config_impl(tmp_path, "openminion.yaml")
    codes = {w["code"] for w in res["warnings"]}
    assert "INLINE_PROVIDER_API_KEY" in codes
    assert "DEFAULT_CORTENSOR_SESSION_ID" in codes
    assert "EMPTY_AGENTS_CATALOG" in codes


def test_tools_enforce_workspace_confinement_against_path_traversal(tmp_path: Path) -> None:
    out_dir = tmp_path / "out"
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    ctx = WorkspaceContext(target_root=target_dir, output_root=out_dir)
    tools = {t.tool_decl.name: t for t in build_audit_tools(ctx)}

    with pytest.raises(ValueError, match="escapes allowed root"):
        tools["scan_workspace_layout"](subpath="../outside")
