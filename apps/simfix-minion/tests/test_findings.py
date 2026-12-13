"""Pins the OpenMinion 0.1.26 behaviours that FINDINGS.md reports, so a fix upstream shows up here."""
from importlib.metadata import version

import pytest

pytestmark = pytest.mark.skipif(version("openminion") != "0.1.26", reason="findings recorded on 0.1.26")


def test_f3_json_looking_string_args_are_decoded():
    from openminion.modules.llm.providers.message_payloads import _normalize_submit_output_arguments
    out = _normalize_submit_output_arguments(
        "submit_output", {"satisfied": True, "next_action": "close", "final_answer": '{"status": "fixed"}'})
    assert isinstance(out["final_answer"], dict)  # a str field comes back as a dict


def test_f3_prefixed_answer_survives():
    from openminion.modules.llm.providers.message_payloads import _normalize_submit_output_arguments
    out = _normalize_submit_output_arguments(
        "submit_output", {"satisfied": True, "next_action": "close", "final_answer": 'REPORT: {"status": "fixed"}'})
    assert out["final_answer"] == 'REPORT: {"status": "fixed"}'


def test_f1_output_type_is_post_hoc_only():
    import inspect
    from openminion.api import agent
    src = inspect.getsource(agent.Agent._coerce_output)
    assert "model_validate_json" in src
