from __future__ import annotations

from pathlib import Path

from openminion.modules.policy.runtime.action_policy import build_action_policy_service
from openminion.modules.tool.framework import build_registrar
from openminion.modules.tool.registry import ToolRegistry
from openminion.base.config import OpenMinionConfig

from minion_sentinel.tools import ALL_AUDIT_TOOLS, READ_ONLY_AUDIT_TOOLS, write_audit_report


def test_read_only_vs_write_tool_risk_classification(tmp_path: Path) -> None:
    registry = ToolRegistry()
    for fn in ALL_AUDIT_TOOLS:
        build_registrar(fn.tool_family_spec()).register(registry)

    policy = build_action_policy_service(
        config=OpenMinionConfig(),
        tool_registry=registry,
        data_root=tmp_path,
    )
    try:
        for fn in READ_ONLY_AUDIT_TOOLS:
            name = fn.tool_decl.name
            decision = policy.check({"tool": name, "method": "default", "args": {}}, {})
            assert decision.decision == "ALLOW"
            assert decision.risk.risk_class == "read"

        write_name = write_audit_report.tool_decl.name
        write_decision = policy.check(
            {"tool": write_name, "method": "default", "args": {}}, {}
        )
        assert write_decision.decision == "REQUIRE_CONFIRM"
        assert write_decision.risk.risk_class == "write"
        assert write_decision.risk.default_confirm is True
    finally:
        policy.close()
