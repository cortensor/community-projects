"""Reproductions of OpenMinion 0.1.27 issues #1188 and #1189."""

from __future__ import annotations

import sys

import pytest
from openminion.base.config import OpenMinionConfig
from openminion.base.config.action_policy import map_action_policy_mode


def test_issue_1189_invalid_action_policy_mode_silently_coerced_inconsistently() -> None:
    """Repro #1189: Invalid action_policy.mode is silently swallowed with inconsistent fallbacks.

    `OpenMinionConfig.from_dict({'action_policy': {'mode': 'yolo'}})` does not raise a
    ValueError; instead it silently coerces the unknown mode to 'auto' (enforce_safe),
    whereas `map_action_policy_mode('yolo')` falls back to 'enforce'.
    """
    cfg = OpenMinionConfig.from_dict({"action_policy": {"mode": "yolo"}})
    assert cfg.action_policy.mode == "auto"
    assert map_action_policy_mode("yolo") == "enforce"


@pytest.mark.skipif(
    sys.version_info < (3, 14),
    reason="PEP 649 deferred annotations are default on Python 3.14+",
)
def test_issue_1188_tool_decorator_pep649_return_annotation_crash_on_py314() -> None:
    """Repro #1188: @openminion.tool crashes on Python 3.14 with TYPE_CHECKING return annotations."""
    from openminion import tool

    namespace = {"tool": tool}
    code = (
        "import typing\n"
        "if typing.TYPE_CHECKING:\n"
        "    class OnlyForTypeCheck: pass\n"
        "@tool(min_scope='READ_ONLY', idempotent=True)\n"
        "def sample_tool(query: str) -> OnlyForTypeCheck:\n"
        "    return {'q': query}\n"
    )
    with pytest.raises(NameError, match="OnlyForTypeCheck"):
        exec(compile(code, "<repro>", "exec", dont_inherit=True), namespace)
