"""scripts/provider_matrix.py: one probe per building block and provider; BUILDING_BLOCKS.md shows the saved report."""

import importlib.util
import json
import re
import tomllib
from pathlib import Path

from followthrough import config

ROOT = Path(__file__).resolve().parents[1]
PIN = re.search(r'"openminion==([0-9.]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8")).group(1)


def _script():
    spec = importlib.util.spec_from_file_location("provider_matrix", ROOT / "scripts/provider_matrix.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _report():
    matrix = config.load("ops")["matrix"]
    return json.loads((ROOT / matrix["file"]).read_text(encoding="utf-8")), matrix


def test_every_configured_block_has_a_probe():
    assert set(config.load("ops")["matrix"]["blocks"]) == set(_script().PROBES)


def test_saved_report_covers_every_provider_and_block_on_the_pinned_sdk():
    report, matrix = _report()
    assert list(report["providers"]) == matrix["providers"]
    assert report["openminion"] == PIN
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", report["date"])
    assert report["command"].startswith("uv run python scripts/provider_matrix.py")
    ran = [cells for cells in report["providers"].values() if cells != "not run"]
    assert ran, "at least one provider must have been run"
    for name, cells in report["providers"].items():
        if cells == "not run":
            continue
        assert set(cells) == set(matrix.get("presets", {}).get(name, {}).get("probes") or matrix["blocks"])
        repeats = report.get("columns", {}).get(name, {}).get("repeats", report["repeats"])
        for c in cells.values():
            assert len(c["runs"]) == repeats and c["passed"] == sum(r["ok"] for r in c["runs"])
            assert all(r["seen"] for r in c["runs"])


def test_building_blocks_shows_the_saved_report_word_for_word():
    report, matrix = _report()
    text = (ROOT / "BUILDING_BLOCKS.md").read_text(encoding="utf-8")
    assert _script().render_table(report, matrix["blocks"]) in text
    assert f"`{report['command']}`" in text and report["date"] in text


def test_a_provider_that_was_not_run_reads_not_tested():
    blocks = {"closure_judge": "Closure judge"}
    runs = [{"ok": True, "seen": "run_state completed"}, {"ok": False, "seen": "run_state unverified"}]
    report = {"providers": {"echo": {"closure_judge": {"passed": 1, "runs": runs}}, "anthropic": "not run"}}
    table = _script().render_table(report, blocks)
    assert table.splitlines()[-1] == ("| Closure judge | 1 of 2 passed; failed: run_state unverified "
                                      "| not tested |")


def test_scripted_endpoint_calls_the_offered_tool_once_then_replies():
    script = _script()
    first = script.scripted({"tools": [{"name": "post_note"}], "messages": [{"role": "user", "content": "x"}]})
    assert first[0]["type"] == "tool_use" and first[0]["input"] == script.NOTE
    done = script.scripted({"tools": [{"name": "post_note"}], "messages": [
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "tu_note", "content": "posted"}]}]})
    assert done == [{"type": "text", "text": "done"}]


def test_echo_provider_reaches_the_approval_callback_but_never_calls_a_tool_itself(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    script = _script()
    matrix = tomllib.loads((ROOT / "config/ops.toml").read_text(encoding="utf-8"))["matrix"]
    with script.home("echo") as path:
        run = script.Runner(path, matrix, None, "echo")
        approved, seen = script.probe_approval(run)
        called, _ = script.probe_typed_arguments(run)
    assert approved, seen
    assert not called


def test_preset_column_takes_adapter_address_model_and_key_name_from_the_sdk_catalog():
    from openminion.modules.llm.setup_catalog import get_setup_preset

    matrix = config.load("ops")["matrix"]
    for name, spec in matrix["presets"].items():
        assert name in matrix["providers"]
        preset = get_setup_preset(spec["preset"])
        adapter, settings = _script().preset_settings(spec["preset"])
        assert adapter == preset.runtime_adapter
        assert settings["base_url"] == preset.default_base_url
        assert settings["api_key_env"] == preset.credential_env
        assert settings["model"] == preset.recommended_models[0]


def test_preset_column_writes_its_settings_into_the_throwaway_home():
    script = _script()
    adapter, settings = script.preset_settings("cortensor-portal")
    with script.home(adapter, settings=settings) as path:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    for key, value in settings.items():
        assert data["providers"][adapter][key] == value


def test_runner_takes_the_column_timeout_and_counts_reported_tokens():
    class Stats:
        def __init__(self, stats):
            self.stats, self.text, self.run_state = stats, "done", "completed"

    matrix = {"timeout_s": 120, "freshness_marks": []}
    run = _script().Runner("unused", matrix, None, "m", timeout_s=480)
    assert run.timeout_s == 480
    run.count(Stats({"input_tokens": 10, "output_tokens": 4}))
    run.count(Stats({}))
    assert run.tokens == {"input": 10, "output": 4, "turns": 2, "turns_without_usage": 1}


def test_one_column_run_is_merged_into_the_saved_report_and_can_be_extended():
    script = _script()
    saved = {"repeats": 3, "providers": {"echo": {"closure_judge": {"passed": 3, "runs": [{"ok": True}] * 3}}}}
    cells = {"closure_judge": {"passed": 0, "runs": [{"ok": False, "seen": "error TimeoutError"}]}}
    meta = {"repeats": 1, "input": 5, "output": 1, "turns": 1, "turns_without_usage": 0}
    merged = script.merge(saved, "cortensor-portal", cells, meta, append=False)
    assert merged["providers"]["echo"] == saved["providers"]["echo"]
    assert merged["columns"]["cortensor-portal"]["repeats"] == 1
    again = script.merge(merged, "cortensor-portal", cells, meta, append=True)
    col = again["providers"]["cortensor-portal"]["closure_judge"]
    assert len(col["runs"]) == 2 and col["passed"] == 0
    assert again["columns"]["cortensor-portal"]["repeats"] == 2
    assert again["columns"]["cortensor-portal"]["input"] == 10


def test_a_failed_turn_records_the_provider_status_and_code_not_only_the_error_type():
    """The Portal column once read "error ProviderError" while the error carried HTTP 503 and the router's code."""
    from openminion.modules.llm.providers.contracts import ProviderError

    script = _script()
    portal = ProviderError("openai request failed with HTTP 503", code="PROVIDER_ERROR",
                           details={"status_code": 503, "upstream_code": "router_capacity_full",
                                    "request_id": "gw-1", "url": "https://example.invalid/v1/chat/completions"})
    assert script.error_seen(portal) == "error ProviderError HTTP 503 router_capacity_full"
    assert script.error_seen(ProviderError("no facts")) == "error ProviderError"
    assert script.error_seen(TimeoutError("slow")) == "error TimeoutError"


def test_a_column_can_turn_off_fact_extraction_and_run_only_some_probes():
    script = _script()
    matrix = config.load("ops")["matrix"]
    spec = matrix["presets"]["cortensor-portal-facts-off"]
    assert spec["preset"] == matrix["presets"]["cortensor-portal"]["preset"]
    assert list(script.column_probes(spec)) == spec["probes"]
    assert list(script.column_probes(matrix["presets"]["cortensor-portal"])) == list(script.PROBES)
    from openminion.base.config import load_config
    from openminion.modules.brain.config import from_base_config

    adapter, settings = script.preset_settings(spec["preset"])
    seen = []
    for brain in (spec["brain"], None):
        with script.home(adapter, settings=settings, brain=brain) as path:
            root = Path(path).parent
            derived = from_base_config(base_config=load_config(path), home_root=root, data_root=root)
            seen.append(derived.brain.auto_fact_extraction.enabled)
    assert seen == [False, True]  # the SDK reads the switch; without it the SDK default (on) stays

def test_a_block_a_column_did_not_run_reads_not_in_this_column():
    blocks = {"typed_output": "Typed output", "closure_judge": "Closure judge"}
    runs = [{"ok": True, "seen": "run_state completed"}]
    report = {"providers": {"part": {"closure_judge": {"passed": 1, "runs": runs}}}}
    assert _script().render_table(report, blocks).splitlines()[2] == "| Typed output | not in this column |"


def test_a_run_refused_for_capacity_is_run_again_and_keeps_the_refusals(monkeypatch):
    from openminion import ProviderError

    script = _script()
    waits = []
    monkeypatch.setattr(script, "SLEEP", waits.append)
    retry = {"code": "router_capacity_full", "wait_s": 900, "times": 2}

    def refused(code):
        exc = ProviderError("refused")
        exc.details = {"status_code": 503, "upstream_code": code}
        return exc

    answers = iter([refused("router_capacity_full"), (True, "tool called")])

    def probe(_run):
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    record = script.attempt(probe, None, retry)
    assert record["ok"] and waits == [900]
    assert record["earlier"][0]["seen"] == "error ProviderError HTTP 503 router_capacity_full"

    waits.clear()
    always = lambda _run: (_ for _ in ()).throw(refused("router_capacity_full"))
    record = script.attempt(always, None, retry)
    assert not record["ok"] and len(record["earlier"]) == 2 and waits == [900, 900]

    waits.clear()
    other = lambda _run: (_ for _ in ()).throw(refused("router_timeout"))
    assert "earlier" not in script.attempt(other, None, retry) and waits == []
    assert "earlier" not in script.attempt(always, None, None) and waits == []


def test_http_log_summary_keeps_status_code_and_seconds_only():
    lines = [
        json.dumps({"ev": "request", "tools": ["submit_output"],
                    "tool_choice": {"type": "function", "function": {"name": "submit_output"}}}),
        json.dumps({"ev": "http_error", "status": 504, "secs": 438.0, "request_id": "gw-x",
                    "body": json.dumps({"error": {"message": "m", "code": "router_timeout"}})}),
        json.dumps({"ev": "request", "tools": ["record_reading"], "tool_choice": "auto"}),
        json.dumps({"ev": "http_error", "status": 502, "secs": 1.5, "body": "not json"}),
        json.dumps({"ev": "request", "tools": [], "tool_choice": None}),
        json.dumps({"ev": "response", "status": 200, "secs": 3.0, "body": "secret text"}),
        json.dumps({"ev": "transport_error", "type": "URLError", "secs": 94.2, "detail": "timed out"}),
        "",
    ]
    assert _script().http_summary(lines) == {
        "requests": 3, "forced_submit_output": 1, "answered": 1, "answer_seconds": [3.0],
        "errors": [{"status": 504, "code": "router_timeout", "seconds": 438.0},
                   {"status": 502, "code": None, "seconds": 1.5},
                   {"status": None, "code": "no response: timed out", "seconds": 94.2}]}
