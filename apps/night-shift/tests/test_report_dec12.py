"""12 Dec 2026 morning: the model put the block height on the Chain line again (third time, after
4 and 7 Dec), and the side-by-side Portal turn stopped at the provider's 120 s request timeout twice."""
import json
from pathlib import Path

import pytest

import night_shift.agent as agent_mod
from night_shift.agent import PORTAL_COMPARE_TIMEOUT_SECONDS, prompt_metrics, run_portal_side_by_side_comparison
from night_shift.config import NightShiftConfig

STORED_12_DEC = {
    "explorer.total_blocks": 3298554.0,
    "explorer.latest_block_height": 3299507.0,
    "explorer.latest_block_tx_count": 2.0,
    "explorer.latest_block_gas_used": 253062.0,
    "explorer.transactions_today": 35384.0,
    "dashboard.active_nodes_5m": 19.0,
    "dashboard.total_nodes_registered": 36.0,
}


def test_the_reporter_does_not_see_the_latest_block_figures() -> None:
    seen = prompt_metrics(STORED_12_DEC)
    assert "explorer.latest_block_height" not in seen
    assert "explorer.latest_block_tx_count" not in seen
    assert "explorer.latest_block_gas_used" not in seen
    assert seen["explorer.total_blocks"] == 3298554.0
    assert seen["dashboard.active_nodes_5m"] == 19.0


class _StopAfterConfig(Exception):
    pass


def test_portal_requests_get_the_whole_turn_budget(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = NightShiftConfig.from_env()
    cfg = cfg.__class__(**{**cfg.__dict__, "cortensor_api_key": "test-key"})
    written: dict[str, object] = {}

    def fake_from_config_path(path: str, home_root: Path):
        written.update(json.loads(Path(path).read_text(encoding="utf-8")))
        raise _StopAfterConfig()

    monkeypatch.setattr(agent_mod.APIRuntime, "from_config_path", staticmethod(fake_from_config_path))
    with pytest.raises(_StopAfterConfig):
        run_portal_side_by_side_comparison(
            cfg,
            prompt="hi",
            flat_metrics={},
            extra_values=[],
            primary_latency_ms=10.0,
            home_root=tmp_path,
            session_id="s1",
        )
    portal = written["providers"]["openai"]  # type: ignore[index]
    assert portal["api_key_env"] == "CORTENSOR_API_KEY"
    assert portal["timeout_seconds"] == int(PORTAL_COMPARE_TIMEOUT_SECONDS)


# Repair turn on a VM rerun with the 12 Dec data: the task_update call as a line of text, then the report.
LEAKED_TASK_UPDATE_LINE = (
    "task_update(expected_revision=0, objective_kind='verbatim', objective='Summarise this stored snapshot "
    "(collected by Night Shift, dated 2026-12-12 09:00 UTC; everything needed is below, no lookup).', "
    "user_quote='Summarise this stored snapshot (collected by Night Shift, dated 2026-12-12 09:00 UTC; everything "
    "needed is below, no lookup).\nYour previous draft used numbers that are not in the data above: "
    "[\'8\', \'1000\']. Write the report again.')\n"
    "Cortensor Night Shift — 2026-12-12\n"
    "- Chain: 3299741 blocks, 35384 tx today.\n"
    "- Block time: 5.531s avg.\n"
    "- Nodes: 19 active / 36 registered.\n"
    "- Portal: health check ok, 11 sessions; model probe today: 2 of 4 models answered.\n"
    "What changed since yesterday: active nodes unchanged, tx today -2367, blocks +17232.\n"
    "Incidents: None in the last 24 hours."
)


def test_the_report_starts_at_its_title_line() -> None:
    from night_shift.agent import _report_from_reporter_text, is_phone_report_format

    text = _report_from_reporter_text(LEAKED_TASK_UPDATE_LINE)
    assert text.startswith("Cortensor Night Shift — 2026-12-12\n- Chain: 3299741 blocks")
    assert "task_update" not in text
    assert is_phone_report_format(text, "2026-12-12")


def test_a_reply_without_a_report_is_left_as_it_is() -> None:
    from night_shift.agent import _report_from_reporter_text

    only_call = "task_update:\naction: start\nexpected_revision: 0"
    assert _report_from_reporter_text(only_call) == only_call


# Verifier on a VM rerun with the 12 Dec data: CORRECTED, same text, the title still masked.
VERIFIER_CORRECTED_MASKED = (
    "Cortensor Night Shift — <REPORT_DATE>\n- Chain: 3299741 blocks, 35384 tx today.\n- Block time: 5.5s avg.\n"
    "- Nodes: 19 active / 36 registered.\n"
    "- Portal: health check ok, 11 sessions; model probe today: 2 of 4 models answered.\n"
    "- Gas price: 0.29.\n- Total addresses: 172.\n"
    "What changed since yesterday: active nodes unchanged, tx today -2367, blocks +17232.\n"
    "Incidents: None in the last 24 hours."
)


def test_a_verifier_correction_gets_the_report_date_back() -> None:
    from night_shift.agent import is_phone_report_format, restore_masked_date

    draft = VERIFIER_CORRECTED_MASKED.replace("<REPORT_DATE>", "2026-12-12")
    restored = restore_masked_date(VERIFIER_CORRECTED_MASKED, draft)
    assert restored == draft
    assert is_phone_report_format(restored, "2026-12-12")
    assert not is_phone_report_format(VERIFIER_CORRECTED_MASKED, "2026-12-12")


def test_the_mask_stays_when_the_draft_date_is_ambiguous() -> None:
    from night_shift.agent import restore_masked_date

    assert restore_masked_date("x <REPORT_DATE>", "2026-12-11 and 2026-12-12") == "x <REPORT_DATE>"
