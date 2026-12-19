import json

from andal import cli, doctor, fuzz, observe, report


LINE = {"ts": "2026-12-18T21:25:09", "t": 1000.0, "id": "abc123", "alias": "portal/oss-20b", "arm": "andal",
        "status": 200, "latency_ms": 4000, "attempts": 2, "repairs": ["retry:network", "failover:portal/qwen"],
        "would_repair": [], "served_by": "portal/qwen", "prompt_tokens": 10, "completion_tokens": 5,
        "trail": [["portal/oss-20b", 599, 3000], ["portal/qwen", 200, 1000]]}


def test_otel_export_has_call_and_attempt_spans():
    spans = observe.otel([LINE])["resourceSpans"][0]["scopeSpans"][0]["spans"]
    assert len(spans) == 3 and spans[1]["parentSpanId"] == spans[0]["spanId"]
    attrs = {a["key"]: a["value"] for a in spans[0]["attributes"]}
    assert attrs["gen_ai.response.model"] == {"stringValue": "portal/qwen"}
    assert attrs["gen_ai.usage.input_tokens"] == {"intValue": "10"}


def test_top_summary_counts_failovers():
    text = observe.summary([LINE])
    assert "portal/oss-20b" in text and "failover x1" in text


def test_hedge_estimate_is_an_upper_bound_from_the_trail():
    assert doctor.hedge_estimate([LINE], after_s=1) == {"after_seconds": 1, "calls_affected": 1,
                                                       "seconds_saved_upper_bound": 2}


def test_wilson_interval_is_honest_at_small_n():
    lo, hi = report.wilson(0, 4)
    assert lo == 0 and 0.45 < hi < 0.5
    assert report.wilson(13, 16)[0] > report.wilson(6, 24)[1]  # the Portal call-level result does not overlap


def test_field_corpus_replays_real_answers(tmp_path):
    req = {"messages": [{"role": "user", "content": "x"}],
           "tools": [{"type": "function", "function": {"name": "submit_output", "parameters": {"type": "object"}}}],
           "tool_choice": {"type": "function", "function": {"name": "submit_output"}}}
    body = {"choices": [{"message": {"role": "assistant", "content": '{"a": 1}'}}]}
    trace = {"ledger": {"arm": "andal", "alias": "portal/oss-20b"}, "request": req,
             "trail": [{"status": 200, "body": body}]}
    (tmp_path / "t1.json").write_text(json.dumps(trace))
    rows = fuzz.field_corpus([tmp_path])
    assert len(rows) == 1 and not rows[0]["raw_usable"] and rows[0]["andal_usable"]


def test_verify_ledger_anchor(tmp_path):
    from andal import gateway as G
    cfg = G.load_config(None)
    cfg.update(ledger=str(tmp_path / "l.jsonl"))
    gw = G.Gateway(cfg)
    out = G.Outcome(status=200, body={"choices": [{"message": {"content": "x"}}]}, text="")
    gw.record({"model": "m"}, out, gw.resolve("gpt-oss-20b"), 0.0)
    assert cli.main(["verify-ledger", str(tmp_path / "l.jsonl"), "--anchor", str(tmp_path / "A.md")]) == 0
    assert gw._last_hash in (tmp_path / "A.md").read_text()


def test_pass_hat_k_rewards_consistency():
    steady = {"a": [3, 3], "b": [0, 3]}
    flaky = {"a": [2, 3], "b": [1, 3]}
    assert report.pass_hat_k(steady, 1) == report.pass_hat_k(flaky, 1) == 0.5
    assert report.pass_hat_k(steady, 3) == 0.5 and report.pass_hat_k(flaky, 3) == 0.0


def test_resample_outcomes_split_by_reask():
    rows = [dict(LINE, repairs=["retry:empty", "reask_with_error"], status=200),
            dict(LINE, repairs=["retry:forced_tool_missing"], status=200),
            dict(LINE, repairs=["retry:empty"], status=502)]
    assert doctor.resample_outcomes(rows) == {"with_reask": [1, 1], "blind": [1, 2]}


def test_otel_spans_follow_the_otlp_json_encoding():
    # OTLP/JSON rules: ids are lowercase hex (16-byte trace, 8-byte span), times are decimal strings
    # of unix nanoseconds, kind 3 = CLIENT, status code 1 = OK / 2 = ERROR, attributes are key/value
    import re
    doc = observe.otel([LINE, dict(LINE, id="def456", status=503)])
    spans = doc["resourceSpans"][0]["scopeSpans"][0]["spans"]
    for s in spans:
        assert re.fullmatch(r"[0-9a-f]{32}", s["traceId"]) and re.fullmatch(r"[0-9a-f]{16}", s["spanId"])
        assert s["startTimeUnixNano"].isdigit() and int(s["endTimeUnixNano"]) >= int(s["startTimeUnixNano"])
        assert s["kind"] == 3 and s["status"]["code"] in (1, 2)
        assert all(set(a) == {"key", "value"} and len(a["value"]) == 1 for a in s["attributes"])
    assert len({s["spanId"] for s in spans}) == len(spans)
    json.dumps(doc)  # serialisable as-is


def test_card_counts_raw_and_andal_separately(tmp_path):
    from andal import card
    led = tmp_path / "l.jsonl"
    rows = [dict(LINE, id="a", alias="raw/portal/x", upstream_model="x", status=502, error="model_tool_contract_violation"),
            dict(LINE, id="b", alias="portal/x", upstream_model="x", status=200, repairs=["retry:http_503", "forced_tool_emulated"])]
    led.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    c = card.build([led, led])["portal/x"]  # the same ledger twice counts once
    assert (c["raw_calls"], c["raw_ok"], c["andal_ok"]) == (1, 0, 1)
    assert c["raw_errors"] == {"tool_contract_502": 1} and c["repair_classes"] == {"transport": 2}
    assert c["budget_burn_raw"] == 20.0 and c["budget_burn_andal"] == 0.0


def test_explain_matches_calls_by_arm_and_window(tmp_path):
    from andal import explain
    led = tmp_path / "l.jsonl"
    led.write_text("\n".join(json.dumps(r) for r in [
        {"t": 5, "alias": "raw/m", "status": 402, "error": "credits", "repairs": [], "would_repair": []},
        {"t": 6, "alias": "m", "status": 200, "repairs": ["task_update_normalized"], "would_repair": []}]) + "\n")
    bench = tmp_path / "b.jsonl"
    bench.write_text("\n".join(json.dumps(r) for r in [
        {"run": 0, "task": "x", "arm": "raw", "outcome": "canned", "passed": False, "t0": 4, "t1": 7,
         "text": "Please restate the current task"},
        {"run": 0, "task": "x", "arm": "andal", "outcome": "pass", "passed": True, "t0": 4, "t1": 7}]) + "\n")
    rows = explain.explain(bench, led)
    assert len(rows) == 1 and rows[0]["calls"] == 1 and rows[0]["cause"].startswith("provider billing")
