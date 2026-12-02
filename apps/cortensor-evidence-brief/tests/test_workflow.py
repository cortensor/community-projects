"""Automated verification tests for Cortensor Evidence Brief Agent + OpenMinion 0.1 SDK."""

from __future__ import annotations

import json
from pathlib import Path

import openminion

from evidence_brief_agent.cli import ALL_TOOLS, _brief_schema_instruction, _render_markdown_report
from evidence_brief_agent.models import EvidenceBrief, QuantitativeCheck
from evidence_brief_agent.tools import compute_yoy_threshold, export_brief_csv


def test_openminion_root_exports():
    assert hasattr(openminion, "APIRuntime")
    assert hasattr(openminion, "Agent")
    assert hasattr(openminion, "tool")
    assert hasattr(openminion, "subagent")
    assert openminion.__version__.startswith("0.1.")


def test_read_only_tool_decorations():
    assert len(ALL_TOOLS) == 4
    for fn in ALL_TOOLS:
        assert callable(fn), f"{fn} should remain directly callable"
        decl = getattr(fn, "tool_decl", None)
        assert decl is not None, f"{fn.__name__} missing OpenMinion tool_decl"
        assert getattr(fn, "tool_args_model", None) is not None


def test_compute_yoy_threshold_exact_math():
    raw = compute_yoy_threshold(
        prev_month_yoy_pct=5.7,
        prior_year_same_month_mom_pct=0.1,
        target_yoy_pct=6.0,
    )
    res = json.loads(raw)
    # (1.060 * 1.001 / 1.057 - 1) * 100 = 0.3841059...
    assert abs(res["required_mom_point_pct"] - 0.3841) < 0.001
    assert abs(res["required_mom_rounding_floor_pct"] - 0.2392) < 0.001


def test_pydantic_brief_and_csv_export(tmp_path: Path):
    brief = EvidenceBrief(
        topic="China NBS Nov 2026 PPI >= +6.0% YoY",
        verdict_direction="downward",
        confidence="high",
        primary_source_url="https://www.stats.gov.cn/english/PressRelease/",
        as_of_utc="2026-12-02T02:00:00Z",
        key_facts=["Oct 2026 PPI YoY +5.7%", "Nov 2026 PMI Ex-Factory Price 46.3%"],
        calculations=[
            QuantitativeCheck(
                metric="required_nov_mom",
                value=0.3841,
                unit="%",
                formula="(1.060 * 1.001 / 1.057 - 1) * 100",
            )
        ],
        summary_note="Required +0.384% MoM contradicts Nov PMI price contraction (46.3%).",
    )
    assert brief.verdict_direction == "downward"
    csv_path = export_brief_csv([brief.calculations[0].model_dump()], tmp_path / "proof.csv")
    text = csv_path.read_text(encoding="utf-8")
    assert "required_nov_mom" in text
    assert "0.3841" in text


def test_schema_instruction_and_report_renderer():
    instr = _brief_schema_instruction()
    assert "verdict_direction" in instr
    assert "primary_source_url" in instr

    md = _render_markdown_report(
        {
            "workflow": "rhine-kaub",
            "generated_at_utc": "2026-12-02T16:00:00Z",
            "openminion_version": openminion.__version__,
            "provider": "ollama",
            "model": "qwen2.5:3b",
            "session_id": "test-session",
            "primary_tool": {"name": "fetch_rhine_hydrograph", "elapsed_ms": 420.0},
            "miner_turn": {"elapsed_ms": 1850.0},
            "reviewer_turn": {"elapsed_ms": 920.0},
            "session_recall_verified": True,
            "reviewer_audit": "- Consistent dates.\nAUDIT VERDICT: PASS",
            "evidence_brief": {
                "verdict_direction": "downward",
                "confidence": "high",
                "primary_source_url": "https://pegelonline.wsv.de/",
                "summary_note": "Kaub gauge fell to 112 cm.",
                "key_facts": ["Kaub = 112 cm"],
                "calculations": [{"metric": "kaub_margin", "value": -3.0, "unit": "cm", "formula": "112 - 115"}],
            },
        }
    )
    assert "AUDIT VERDICT: PASS" in md
    assert "kaub_margin" in md


def test_openminion_api_runtime_echo_and_subagent_turn():
    """Verify full APIRuntime + Agent + bounded subagent lifecycle with OpenMinion's built-in echo provider."""
    cfg_path = Path(__file__).resolve().parents[1] / ".openminion" / "agents.json"
    assert cfg_path.is_file(), "Run `openminion config init --provider echo` first"
    runtime = openminion.APIRuntime.from_config_path(str(cfg_path))
    try:
        with openminion.Agent(
            name="evidence-brief-test",
            runtime=runtime,
            session_id="pytest-echo-session",
        ) as agent:
            res = agent.run("Verify OpenMinion 0.1 runtime lifecycle.")
            assert res.text
            assert res.session_id == "pytest-echo-session"

            reviewer = openminion.subagent(
                agent,
                name="pytest-fact-reviewer",
                instructions="Audit concisely.",
                timeout_seconds=30,
            )
            audit = reviewer.run("Audit this test evidence brief.")
            assert audit.text
    finally:
        runtime.close()


def test_openminion_isolated_sessions_do_not_collide():
    """Verify distinct session_ids produce independent durable sessions on shared APIRuntime."""
    cfg_path = Path(__file__).resolve().parents[1] / ".openminion" / "agents.json"
    runtime = openminion.APIRuntime.from_config_path(str(cfg_path))
    try:
        with openminion.Agent(name="s1", runtime=runtime, session_id="pytest-iso-a") as a1:
            r1 = a1.run("Topic Alpha")
        with openminion.Agent(name="s2", runtime=runtime, session_id="pytest-iso-b") as a2:
            r2 = a2.run("Topic Beta")
        assert r1.session_id == "pytest-iso-a"
        assert r2.session_id == "pytest-iso-b"
        assert r1.session_id != r2.session_id
    finally:
        runtime.close()
