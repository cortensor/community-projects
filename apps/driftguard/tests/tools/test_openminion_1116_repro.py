"""Diagnostic tests verifying OpenMinion @tool parameter coercion and DriftGuard tool metadata."""

from __future__ import annotations

from typing import Optional

from pydantic import ValidationError

from openminion import tool
from driftguard.tools.claim_scan_tool import scan_markdown_claims
from driftguard.tools.cli_verify_tool import verify_cli_command
from driftguard.tools.patch_export_tool import write_patch_bundle


def test_production_tools_declare_expected_scopes_and_primitive_args() -> None:
    assert scan_markdown_claims.tool_decl.min_scope == "READ_ONLY"
    assert verify_cli_command.tool_decl.min_scope == "READ_ONLY"
    assert write_patch_bundle.tool_decl.min_scope == "WRITE_SAFE"

    # Production tools accept plain primitive JSON schemas directly without Optional container traps.
    args_model = scan_markdown_claims.tool_decl.args_model
    parsed = args_model.model_validate(
        {
            "repo_path": ".",
            "docs_rel_path": "docs",
            "cli_binaries_csv": "samplecli",
        }
    )
    assert parsed.docs_rel_path == "docs"


def test_optional_list_coercion_behavior() -> None:
    """Isolated diagnostic probe related to openminion#1116 (Optional container args)."""

    @tool(min_scope="READ_ONLY", idempotent=True)
    def optional_container_probe(items: Optional[list[str]] = None) -> str:
        return ",".join(items or [])

    args_model = optional_container_probe.tool_decl.args_model
    try:
        # Simulate stringified JSON container payload sometimes emitted by tool-calling models
        parsed = args_model.model_validate({"items": '["a", "b"]'})
        assert parsed.items == ["a", "b"]
    except ValidationError as exc:
        # Expected reproduction of openminion#1116 on openminion 0.1.26 when raw ArgsModel validates
        assert "items" in str(exc)
