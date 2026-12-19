"""Executable SDK findings (openminion==0.1.27)."""
import pytest
def test_top_level_imports():
    from openminion import Agent, tool
    assert Agent is not None and callable(tool)
def test_empty_config_rejected():
    from openminion.api import APIRuntime
    from openminion.base.config.core import OpenMinionConfig
    from pathlib import Path
    with pytest.raises(Exception) as e:
        APIRuntime.from_config(config=OpenMinionConfig(),
                               home_root=Path("/tmp/tg-h"), data_root=Path("/tmp/tg-d"))
    assert "agents is empty" in str(e.value)
def test_tool_decls_and_config():
    from termin_guard.agent import build_config, check_termin_claim, write_claim_report
    assert check_termin_claim.tool_decl.name=="check_termin_claim"
    assert write_claim_report.tool_decl.name=="write_claim_report"
    cfg=build_config(); assert cfg.default_agent in cfg.agents
    cfg2=build_config("cortensor"); assert cfg2.agents["termin-guard"].provider=="cortensor"
