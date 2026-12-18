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
