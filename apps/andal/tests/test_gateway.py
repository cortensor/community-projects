"""Gateway behaviour against a scripted upstream (no network).

The scripted failures are the ones recorded live through OpenRouter:
Groq rejecting a sampled tool call with HTTP 400, Bedrock returning an empty
message after stripping a hallucinated tool call, and the empty+length trap.
"""

import json

import httpx

from andal import gateway as G
from andal import repairs as R

TOOLS = [{"type": "function", "function": {"name": "submit_output", "parameters": {}}}]
FORCED = {"type": "function", "function": {"name": "submit_output"}}


def ok(content=None, tool_calls=None, finish="stop"):
    msg = {"role": "assistant", "content": content}
    if tool_calls:
        msg["tool_calls"] = tool_calls
    return httpx.Response(200, json={"choices": [{"index": 0, "message": msg, "finish_reason": finish}]})


GROQ_400 = httpx.Response(400, json={"error": {"message": "Upstream error from Groq: Tool call validation failed: "
                                                "parameters for tool submit_output did not match schema"}})
SUBMIT = [{"id": "c", "type": "function", "function": {"name": "submit_output", "arguments": '{"a": 1}'}}]


def make(script, tmp_path, **cfg):
    seen = []

    def handler(request: httpx.Request):
        seen.append(json.loads(request.content))
        return script.pop(0)

    config = G.load_config(None)
    config.update(ledger=str(tmp_path / "ledger.jsonl"), **cfg)
    return G.Gateway(config, transport=httpx.MockTransport(handler)), seen


def request(model="gpt-oss-20b", **extra):
    return dict({"model": model, "messages": [{"role": "user", "content": "x"}], "tools": TOOLS,
                 "tool_choice": FORCED, "max_tokens": 512}, **extra)


def test_retries_upstream_tool_validation_400(tmp_path, monkeypatch):
    monkeypatch.setattr(G.time, "sleep", lambda s: None)
    gw, seen = make([GROQ_400, ok(tool_calls=SUBMIT, finish="tool_calls")], tmp_path)
    out, route = gw.complete(request())
    assert out.status == 200 and out.repairs == ["retry:upstream_tool_validation_400", "forced_tool_emulated"]
    assert "tools" not in seen[1]  # the resample asks for plain JSON args
    assert seen[0]["model"] == "openai/gpt-oss-20b" and route.raw is False


def test_raw_arm_does_not_retry_but_records_what_it_would_do(tmp_path):
    gw, seen = make([GROQ_400], tmp_path)
    out, _ = gw.complete(request("raw/gpt-oss-20b"))
    assert out.status == 400 and len(seen) == 1
    assert out.would_repair == ["retry:upstream_tool_validation_400"] and out.repairs == []


def test_retries_empty_message_then_succeeds(tmp_path):
    gw, seen = make([ok(content=None), ok(tool_calls=SUBMIT, finish="tool_calls")], tmp_path)
    out, _ = gw.complete(request())
    assert out.repairs == ["retry:empty", "reask_with_error"] and out.attempts == 2
    # the resample says why the first answer failed (re-ask), instead of a blind retry
    assert seen[1]["messages"][-1]["content"].startswith("[andal] Your previous reply could not be used")
    assert len(seen[1]["messages"]) == 2


def test_escalates_max_tokens_on_empty_truncation(tmp_path):
    gw, seen = make([ok(content="", finish="length"), ok(tool_calls=SUBMIT, finish="tool_calls")], tmp_path)
    out, _ = gw.complete(request())
    assert out.repairs == [G.MAX_TOKENS_ESCALATED]
    assert [s["max_tokens"] for s in seen] == [512, 1024]


def test_forced_tool_recovered_without_a_retry(tmp_path):
    gw, seen = make([ok(content='{"a": 1}')], tmp_path)
    out, _ = gw.complete(request())
    assert len(seen) == 1 and out.repairs == ["forced_tool_call_from_content"]


def test_gives_up_after_budget_and_reports_honestly(tmp_path, monkeypatch):
    monkeypatch.setattr(G.time, "sleep", lambda s: None)
    gw, seen = make([GROQ_400, GROQ_400, GROQ_400], tmp_path, max_retries=2)
    out, _ = gw.complete(request())
    assert out.status == 400 and len(seen) == 3 and "Groq" in out.error


def test_ledger_line_written(tmp_path):
    gw, _ = make([ok(tool_calls=SUBMIT, finish="tool_calls")], tmp_path)
    req = request()
    out, route = gw.complete(req)
    gw.record(req, out, route, started=0.0)
    line = json.loads((tmp_path / "ledger.jsonl").read_text().splitlines()[0])
    assert line["arm"] == "andal" and line["tool_calls"] == ["submit_output"] and line["status"] == 200


def test_sse_chunks_round_trip():
    body = {"id": "x", "choices": [{"message": {"content": None, "tool_calls": SUBMIT}, "finish_reason": "tool_calls"}]}
    chunks = [c.decode() for c in G.sse_chunks(body)]
    assert chunks[-1] == "data: [DONE]\n\n"
    assert '"tool_calls"' in chunks[1] and '"finish_reason": "tool_calls"' in chunks[2]


def test_portal_tool_contract_502_switches_to_emulated_forced_call(tmp_path):
    import json as _json
    import httpx as _httpx
    from andal import gateway as _G
    from andal import repairs as _R
    seen = []

    def handler(req):
        body = _json.loads(req.content)
        seen.append(body)
        if body.get("tools"):
            return _httpx.Response(502, json={"error": {"message": "Model tool arguments do not match the advertised schema.",
                                                       "code": "model_tool_contract_violation"}})
        return _httpx.Response(200, json={"choices": [{"index": 0, "finish_reason": "stop", "message": {
            "role": "assistant", "content": '{"kind": "general", "normalized_key": "x", "extra": null}'}}]})

    cfg = _G.load_config(None)
    cfg["ledger"] = str(tmp_path / "l.jsonl")
    gw = _G.Gateway(cfg, transport=_httpx.MockTransport(handler))
    schema = {"type": "object", "additionalProperties": False, "required": ["kind"],
              "properties": {"kind": {"type": "string"}, "normalized_key": {"type": "string"}}}
    request = {"model": "portal/oss-20b", "messages": [{"role": "user", "content": "q"}],
               "tools": [{"type": "function", "function": {"name": "submit_output", "parameters": schema}}],
               "tool_choice": {"type": "function", "function": {"name": "submit_output"}}}
    out, _ = gw.complete(request)
    call = out.body["choices"][0]["message"]["tool_calls"][0]["function"]
    assert call["name"] == "submit_output"
    assert _json.loads(call["arguments"]) == {"kind": "general", "normalized_key": "x"}
    assert out.repairs[:2] == ["retry:upstream_tool_contract", _R.FORCED_EMULATED]
    assert _R.FORCED_FROM_CONTENT in out.repairs and _R.SCHEMA_CONFORMED in out.repairs
    assert "tools" not in seen[1] and "submit_output" in seen[1]["messages"][-1]["content"]


def test_handler_blocks_browser_style_requests(tmp_path):
    import threading
    import httpx as _httpx
    from andal import gateway as _G
    cfg = _G.load_config(None)
    cfg.update(ledger=str(tmp_path / "l.jsonl"), listen="127.0.0.1:0")
    server = _G.serve(cfg)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/v1/chat/completions"
    try:
        # text/plain is what a cross-site form/fetch can send without a CORS preflight
        assert _httpx.post(url, content=b"{}", headers={"Content-Type": "text/plain"}).status_code == 415
        assert _httpx.post(url, content=b"{}", headers={"Content-Type": "text/plain; x=application/json"}).status_code == 415
        assert _httpx.post(url, json={}, headers={"Origin": "https://evil.example"}).status_code == 403
        assert _httpx.post(url, json={}, headers={"Host": "evil.example"}).status_code == 403
        server.gateway.config["gateway_key"] = "k"
        assert _httpx.post(url, json={}, headers={"Authorization": "Bearer nope"}).status_code == 401
    finally:
        server.shutdown()


# ---- failover, hedging, hash chain, replay ---------------------------------------------

def _portal(script_by_model, tmp_path, **cfg):
    """A scripted Portal: each model has its own queue of answers."""
    seen = []

    def handler(req: httpx.Request):
        model = json.loads(req.content)["model"]
        seen.append(model)
        item = script_by_model[model].pop(0)
        if callable(item):  # a slow upstream: the function sleeps, then returns or raises
            item = item()
        if isinstance(item, Exception):
            raise item
        return item

    config = G.load_config(None)
    config.update(ledger=str(tmp_path / "ledger.jsonl"), retry_sleep=False, **cfg)
    config["upstreams"]["portal"]["api_key"] = "k"
    return G.Gateway(config, transport=httpx.MockTransport(handler)), seen


PLAIN = {"model": "portal/oss-20b", "messages": [{"role": "user", "content": "hi"}]}


def test_dead_upstream_fails_over_to_next_model(tmp_path):
    gw, seen = _portal({"oss-20b": [httpx.Response(503, text="busy")], "qwen": [ok("hello")]}, tmp_path)
    out, _ = gw.complete(dict(PLAIN))
    assert out.status == 200 and seen == ["oss-20b", "qwen"]
    assert out.repairs == ["retry:http_503", "failover:portal/qwen"] and out.served_by == "portal/qwen"


def test_raw_arm_never_fails_over(tmp_path):
    gw, seen = _portal({"oss-20b": [httpx.Response(503, text="busy")]}, tmp_path)
    out, _ = gw.complete(dict(PLAIN, model="raw/portal/oss-20b"))
    assert out.status == 503 and seen == ["oss-20b"]


def test_hedge_takes_the_first_usable_answer(tmp_path):
    import threading
    release = threading.Event()

    def handler(req: httpx.Request):
        if json.loads(req.content)["model"] == "oss-20b":
            release.wait(5)  # the primary hangs
            return ok("late")
        return ok("fast")

    config = G.load_config(None)
    config.update(ledger=str(tmp_path / "l.jsonl"), retry_sleep=False, hedge_after_seconds=0.05)
    config["upstreams"]["portal"]["api_key"] = "k"
    gw = G.Gateway(config, transport=httpx.MockTransport(handler))
    out, _ = gw.complete(dict(PLAIN))
    release.set()
    assert out.body["choices"][0]["message"]["content"] == "fast" and out.served_by == "portal/qwen"
    assert [t.get("won") for t in out.trail if t["alias"] == "portal/qwen"] == [True]


def test_ledger_is_hash_chained_and_tamper_evident(tmp_path):
    gw, _ = _portal({"oss-20b": [ok("a"), ok("b")]}, tmp_path)
    for _ in range(2):
        out, route = gw.complete(dict(PLAIN))
        gw.record(dict(PLAIN), out, route, G.time.monotonic())
    path = tmp_path / "ledger.jsonl"
    assert G.verify_ledger(path) == (2, 0, [])
    lines = path.read_text().splitlines()
    path.write_text(lines[0].replace('"status": 200', '"status": 500') + "\n" + lines[1] + "\n")
    assert G.verify_ledger(path)[2]  # the edit is detected


def test_replay_reproduces_a_live_rescue_offline(tmp_path, monkeypatch):
    from andal import replay
    contract_502 = httpx.Response(502, json={"error": {"code": "model_tool_contract_violation"}})
    gw, _ = _portal({"oss-20b": [contract_502, ok('{"a": 1}')]}, tmp_path)
    monkeypatch.setenv("ANDAL_TRACE_DIR", str(tmp_path / "traces"))
    req = dict(PLAIN, tools=TOOLS, tool_choice=FORCED)
    out, route = gw.complete(req)
    gw.record(req, out, route, G.time.monotonic())
    assert out.status == 200 and "forced_tool_emulated" in out.repairs
    rows = replay.replay_dir(tmp_path / "traces", str(tmp_path / "replay.jsonl"))
    assert rows == [dict(rows[0], raw_usable=False, andal_usable=True, matches=True)]
    assert "Calls Andal rescued" in replay.render(rows)


def test_pinned_request_never_fails_over_and_option_is_not_forwarded(tmp_path):
    gw, seen = _portal({"oss-20b": [httpx.Response(503, text="busy")] * 4, "qwen": [ok("x")]}, tmp_path)
    out, _ = gw.complete(dict(PLAIN, andal={"pin": True}))
    assert set(seen) == {"oss-20b"} and out.status == 503


def test_breaker_moves_a_failing_model_to_the_back(tmp_path):
    busy = lambda: httpx.Response(503, text='{"error":{"code":"router_capacity_full"}}')
    gw, seen = _portal({"oss-20b": [busy(), busy()], "qwen": [ok("a"), ok("b")]}, tmp_path)
    gw.complete(dict(PLAIN))  # oss-20b fails, qwen serves
    gw.complete(dict(PLAIN, model="portal/qwen"))  # unrelated
    assert not gw.cooling("portal/oss-20b")  # one failure is not an outage
    gw._breaker("portal/oss-20b", 503, "busy")  # second failure in a row: breaker opens
    assert gw.cooling("portal/oss-20b")
    seen.clear()
    gw2_script = {"oss-20b": [], "qwen": [ok("c")]}
    gw.client = httpx.Client(transport=httpx.MockTransport(
        lambda r: (seen.append(json.loads(r.content)["model"]), gw2_script[seen[-1]].pop(0))[1]))
    out, _ = gw.complete(dict(PLAIN))
    assert seen == ["qwen"] and out.repairs == ["cooldown_skip:portal/oss-20b"] and out.status == 200


def test_quota_guard_refuses_locally_when_the_window_is_spent(tmp_path):
    gw, seen = _portal({"oss-20b": [ok("x")]}, tmp_path)
    gw._usage["https://api.cortensor.app/v1"].append((G.time.time(), 190000))
    out, _ = gw.complete(dict(PLAIN))
    assert out.status == 429 and G.QUOTA_GUARD in out.error and seen == []


def test_quota_usage_survives_a_restart_via_the_ledger(tmp_path):
    gw, _ = _portal({"oss-20b": [httpx.Response(200, json={"choices": [{"message": {"content": "x"}}],
                                                           "usage": {"prompt_tokens": 900, "completion_tokens": 100}})]},
                    tmp_path)
    out, route = gw.complete(dict(PLAIN))
    gw.record(dict(PLAIN), out, route, G.time.monotonic())
    again, _ = _portal({}, tmp_path)
    assert again.quota_left("https://api.cortensor.app/v1") == 190000 - 1000


def test_consensus_delivers_the_majority_forced_call(tmp_path):
    vote = lambda v: ok(tool_calls=[{"id": "c", "type": "function",
                                     "function": {"name": "submit_output", "arguments": json.dumps({"v": v})}}],
                        finish="tool_calls")
    gw, seen = make([vote("close"), vote("continue"), vote("continue")], tmp_path, consensus_samples=3)
    out, _ = gw.complete(request())
    args = json.loads(out.body["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"])
    assert args == {"v": "continue"} and out.repairs == ["consensus:2/3"] and len(seen) == 3


def test_tool_contract_without_forced_tool_reasks_with_portal_message(tmp_path):
    violation = httpx.Response(502, json={"error": {"message": "Model tool arguments do not match the advertised schema.",
                                                    "code": "model_tool_contract_violation"}})
    req = dict(PLAIN, tools=TOOLS)  # tools offered, none forced: nothing to emulate
    gw, seen = _portal({"oss-20b": [violation, ok("fine")]}, tmp_path)
    out, _ = gw.complete(req)
    assert out.status == 200 and "reask_with_error" in out.repairs


def test_replay_of_a_hedge_where_both_attempts_failed(tmp_path):
    # backup started but nobody won: replay must still consume the backup's recorded answer
    from andal import replay
    def slow_failure():
        G.time.sleep(0.3)
        return httpx.ConnectError("t")

    gw, _ = _portal({"oss-20b": [slow_failure], "qwen": [httpx.ConnectError("t"), httpx.Response(503, text="busy")],
                     "gemma4": [httpx.Response(503, text="busy")]}, tmp_path, hedge_after_seconds=0.01, max_retries=0,
                    trace_dir=str(tmp_path / "tr"))
    out, route = gw.complete(dict(PLAIN))
    gw.record(dict(PLAIN), out, route, G.time.monotonic())
    trace = json.loads(next((tmp_path / "tr").glob("*.json")).read_text())
    assert any(t.get("hedge") == "backup" for t in trace["trail"])
    row = replay.replay_trace(trace, str(tmp_path / "rl.jsonl"))
    assert row["matches"] and row["repairs"] == out.repairs


def test_retry_budget_stops_a_retry_storm(tmp_path):
    busy = lambda: httpx.Response(503, text='{"error":{"code":"router_capacity_full"}}')
    gw, seen = _portal({"oss-20b": [busy() for _ in range(20)], "qwen": [busy() for _ in range(20)],
                        "gemma4": [busy() for _ in range(20)]}, tmp_path, retry_budget=1.0, retry_budget_min=2,
                       breaker_failures=0)
    first, _ = gw.complete(dict(PLAIN))
    second, _ = gw.complete(dict(PLAIN))
    # budget = max(2, 1.0 x requests): the first call spends it, the second stops at once
    assert "retry_budget_exhausted" in second.repairs
    assert second.attempts < first.attempts


def test_hedging_is_suppressed_while_the_router_is_saturated(tmp_path):
    gw, seen = _portal({"oss-20b": [ok("x")]}, tmp_path, hedge_after_seconds=0.01)
    for _ in range(4):
        gw._note("cap")
    out, _ = gw.complete(dict(PLAIN))
    assert out.repairs == ["hedge_suppressed"] and seen == ["oss-20b"]


def test_breaker_cooldown_doubles_on_repeated_trips(tmp_path):
    gw, _ = _portal({}, tmp_path, cooldown_seconds=60)
    for _ in range(4):
        gw._breaker("portal/qwen", 503, "busy")
    left = gw._cool_until["portal/qwen"] - G.time.monotonic()
    assert 100 < left <= 120  # second trip: 2 x 60 s
    gw._breaker("portal/qwen", 200, "")
    assert gw._trips["portal/qwen"] == 0


def test_quota_counts_other_gateways_on_the_same_account(tmp_path):
    other = tmp_path / "ledger-other.jsonl"
    other.write_text(json.dumps({"upstream": "https://api.cortensor.app/v1", "t": G.time.time(),
                                 "prompt_tokens": 150000, "completion_tokens": 0}) + "\n")
    gw, _ = _portal({}, tmp_path)
    assert gw.quota_left("https://api.cortensor.app/v1") == 40000


def test_strict_profile_resamples_instead_of_reinterpreting(tmp_path):
    schema = {"type": "object", "additionalProperties": False, "required": ["kind"],
              "properties": {"kind": {"type": "string"}, "refs": {"type": "array"}}}
    call = lambda args: [{"id": "c1", "type": "function", "function": {"name": "submit_output", "arguments": args}}]
    answers = [ok(tool_calls=call('{"kind": "x", "refs": null}'), finish="tool_calls"),
               ok(tool_calls=call('{"kind": "x"}'), finish="tool_calls")]
    gw, seen = _portal({"oss-20b": answers}, tmp_path, strict=True)
    request = {"model": "portal/oss-20b", "messages": [{"role": "user", "content": "q"}],
               "tools": [{"type": "function", "function": {"name": "submit_output", "parameters": schema}}]}
    out, _ = gw.complete(request)
    args = json.loads(out.body["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"])
    # the null is never rewritten: strict asks the model again, with the reason, and delivers its own fix
    assert args == {"kind": "x"} and out.repairs == ["retry:tool_args_off_schema", R.REASK]
    assert not [r for r in out.repairs if R.repair_class(r) == "lenient"]
    assert G.replay_config(gw.config)["strict"] is True


def test_inflight_402_is_retried_but_out_of_credit_402_is_final(tmp_path, monkeypatch):
    monkeypatch.setattr(G.time, "sleep", lambda s: None)
    inflight = httpx.Response(402, json={"error": {"message": "This request would exceed your available credits given "
                                                   "your current in-flight requests. Retry after in-flight requests settle, or add credits."}})
    gw, seen = make([inflight, ok(tool_calls=SUBMIT, finish="tool_calls")], tmp_path)
    out, _ = gw.complete(request())
    assert out.status == 200 and out.repairs[0] == "retry:payment_402_inflight"
    broke = httpx.Response(402, json={"error": {"message": "Insufficient credits"}})
    gw, seen = make([broke], tmp_path)
    out, _ = gw.complete(request())
    assert out.status == 402 and len(seen) == 1 and out.repairs == []


def test_markup_without_tools_is_reasked_and_a_clean_respond_envelope_is_decoded(tmp_path, monkeypatch):
    monkeypatch.setattr(G.time, "sleep", lambda s: None)
    plain = {"model": "gpt-oss-20b", "messages": [{"role": "user", "content": "7 crates of 12 plus 5?"}], "max_tokens": 512}
    gw, seen = make([ok(content="<reasoning_effort>0</reasoning_effort>\n<reasoning_effort>0</reasoning_effort>"),
                     ok(content="89")], tmp_path)
    out, _ = gw.complete(dict(plain))
    assert out.body["choices"][0]["message"]["content"] == "89"
    assert out.repairs == ["retry:markup_without_tools", R.REASK] and "plain text" in json.dumps(seen[1]["messages"])
    env = '<invoke name="respond">\n<parameter name="answer">89</parameter>\n</invoke>'
    gw, seen = make([ok(content=env)], tmp_path)
    out, _ = gw.complete(dict(plain))
    assert out.body["choices"][0]["message"]["content"] == "89" and out.repairs == [R.RESPOND_ENVELOPE] and len(seen) == 1


def test_chaos_injects_recorded_portal_faults_and_andal_rides_them_out(tmp_path, monkeypatch):
    monkeypatch.setattr(G.time, "sleep", lambda s: None)
    gw, seen = make([], tmp_path, chaos=1.0)
    out, _ = gw.complete(request("raw/gpt-oss-20b"))
    assert out.status in (502, 503, 599) and seen == []  # every attempt is a fault; upstream never called
    gw, seen = make([ok(tool_calls=SUBMIT, finish="tool_calls") for _ in range(5)], tmp_path, chaos=0.5, chaos_seed=1)
    out, _ = gw.complete(request())
    assert out.status == 200 and any(r.startswith("retry:") for r in out.repairs)


def test_chaos_slow_delays_the_primary_and_the_hedge_answers_first(tmp_path):
    def handler(req: httpx.Request):
        return ok("slow" if json.loads(req.content)["model"] == "oss-20b" else "fast")

    config = G.load_config(None)
    # seed 1 draws 0.13 (primary delayed) then 0.85 (backup not): deterministic, the backup starts 50 ms later
    config.update(ledger=str(tmp_path / "l.jsonl"), retry_sleep=False, hedge_after_seconds=0.05,
                  chaos_slow=0.5, chaos_slow_seconds=0.5, chaos_seed=1)
    config["upstreams"]["portal"]["api_key"] = "k"
    gw = G.Gateway(config, transport=httpx.MockTransport(handler))
    t0 = G.time.monotonic()
    out, _ = gw.complete(dict(PLAIN))
    assert out.body["choices"][0]["message"]["content"] == "fast" and out.served_by == "portal/qwen"
    assert G.time.monotonic() - t0 < 0.45  # the hedge did not wait for the delayed primary


# ---- hardening (QA, 19 Dec) -------------------------------------------------------------

def test_upstream_key_is_stripped_and_never_echoed_in_errors(tmp_path):
    secret = "sk-or-v1-0123456789abcdef"

    def boom(req):
        raise httpx.ConnectError(f"Illegal header value b'Bearer {secret}'")
    config = G.load_config(None)
    config.update(ledger=str(tmp_path / "l.jsonl"), retry_sleep=False, max_retries=0)
    config["upstreams"]["portal"]["api_key"] = secret + "\r\n"  # a Windows .env line ending
    gw = G.Gateway(config, transport=httpx.MockTransport(boom))
    assert gw.resolve("portal/oss-20b").api_key == secret
    out, route = gw.complete(dict(PLAIN, andal={"pin": True}))
    gw.record(dict(PLAIN), out, route, G.time.monotonic())
    assert secret not in out.text and secret not in (tmp_path / "l.jsonl").read_text()


def test_ledger_chain_catches_inserted_forged_and_rewritten_lines(tmp_path):
    gw, _ = _portal({"oss-20b": [ok("a"), ok("b"), ok("c")]}, tmp_path)
    for _ in range(3):
        out, route = gw.complete(dict(PLAIN))
        gw.record(dict(PLAIN), out, route, G.time.monotonic())
    path = tmp_path / "ledger.jsonl"
    lines = path.read_text().splitlines()
    chained, _, problems = G.verify_ledger(path)
    head = G._last_ledger_hash(path)
    assert chained == 3 and not problems
    path.write_text("\n".join(lines[1:]) + "\n")  # first line deleted: a valid slice, unless anchored
    assert not G.verify_ledger(path)[2] and G.verify_ledger(path, [(3, head)])[2]
    path.write_text("\n".join([lines[0], "{}", *lines[1:]]) + "\n")  # an unhashed line inside the chain
    assert G.verify_ledger(path)[2]
    forged = json.dumps({k: v for k, v in json.loads(lines[0]).items() if k not in ("hash", "prev")})
    path.write_text("\n".join([forged] * 20 + lines) + "\n")  # fabricated unhashed lines in front
    assert G.verify_ledger(path)[2]
    path.write_text("\n".join(lines[:2]) + "\n")  # tail cut: only an anchor can tell
    assert not G.verify_ledger(path)[2] and G.verify_ledger(path, [(3, head)])[2]
    path.write_text("\n".join(lines) + "\nnot json\n")
    assert G.verify_ledger(path)[2]


def test_handler_refuses_on_headers_before_reading_a_body(tmp_path):
    import socket
    import threading
    cfg = G.load_config(None)
    cfg.update(ledger=str(tmp_path / "l.jsonl"), listen="127.0.0.1:0", gateway_key="k")
    server = G.serve(cfg)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}/v1/chat/completions"
    try:
        # claims 30 MB and sends none of it: answered at once, not held open waiting for the body
        with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
            s.sendall(b"POST /v1/chat/completions HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\n"
                      b"Content-Length: 30000000\r\n\r\n")
            assert s.recv(64).startswith(b"HTTP/1.0 401")
        auth = {"Authorization": "Bearer k"}
        assert httpx.post(url, json=[1], headers=auth).status_code == 400  # not an object
        server.gateway.config["gateway_key"] = ""
        assert httpx.get(f"http://127.0.0.1:{port}/v1/models", headers={"Host": "evil.example"}).status_code == 403
    finally:
        server.shutdown()


def test_replay_ignores_secrets_and_kinds_named_in_an_untrusted_trace(tmp_path, monkeypatch):
    from andal import replay
    gw, _ = _portal({"oss-20b": [ok("a")]}, tmp_path)
    monkeypatch.setenv("ANDAL_TRACE_DIR", str(tmp_path / "traces"))
    out, route = gw.complete(dict(PLAIN))
    gw.record(dict(PLAIN), out, route, G.time.monotonic())
    trace = next((tmp_path / "traces").glob("*.json"))
    data = json.loads(trace.read_text())
    for up in data["gateway"]["upstreams"].values():
        up.update(kind="anthropic", api_key_env="ANDAL_TEST_SECRET")
    data["gateway"].update(chaos_slow=1, chaos_slow_seconds=30, max_retries=10**9)  # stall or spin the replay
    data["gateway"]["models"]["ghost"] = {"upstream": "nowhere", "model": "x"}
    for spec in data["gateway"]["models"].values():  # per-model profiles override the global knobs
        spec.update(max_retries=10**9, consensus_samples=10**6, hedge_after_seconds=-5)
    trace.write_text(json.dumps(data))
    (tmp_path / "traces" / "zz-broken.json").write_text('{"gateway": {"upstreams": 1}, "ledger": {}}')
    monkeypatch.setenv("ANDAL_TEST_SECRET", "should-never-be-read")
    seen = []
    real = replay.Gateway
    monkeypatch.setattr(replay, "Gateway", lambda config, **kw: seen.append(config) or real(config, **kw))
    started = G.time.monotonic()
    rows = replay.replay_dir(tmp_path / "traces", str(tmp_path / "replay.jsonl"))
    assert rows and rows[0]["matches"] and G.time.monotonic() - started < 5
    used = seen[0]
    assert "chaos_slow" not in used and used["max_retries"] <= 10
    for spec in used["models"].values():
        assert spec.get("max_retries", 0) <= 10 and spec.get("consensus_samples", 0) <= 9
        assert spec.get("hedge_after_seconds", 0) >= 0


def test_network_errors_reach_the_client_as_openai_error_objects():
    body = json.loads(G._error_body("ReadTimeout: The read operation timed out"))
    assert body["error"]["message"].startswith("ReadTimeout") and body["error"]["type"] == "upstream_error"
    upstream = '{"error": {"code": "router_capacity_full"}}'
    assert G._error_body(upstream) == upstream.encode()  # upstream JSON passes through untouched


def test_config_can_drop_a_default_upstream_and_typoed_aliases_are_refused(tmp_path):
    cfg_file = tmp_path / "andal.json"
    cfg_file.write_text(json.dumps({"upstreams": {"openrouter": None}}))
    cfg = G.load_config(str(cfg_file))
    assert "openrouter" not in cfg["upstreams"] and "gpt-oss-20b" not in cfg["models"]
    gw = G.Gateway(dict(cfg, ledger=str(tmp_path / "l.jsonl")))
    assert gw.unknown_model("portal/os-20b")  # a typo is refused, not sent to another provider
    assert gw.unknown_model("raw/claude/claude-opus-5-5")  # nor can a client pick any model on another key
    first = next(iter(gw.config["upstreams"]))
    assert not gw.unknown_model(f"{first}/some-model") and not gw.unknown_model("openai/gpt-oss-20b")
    assert gw.resolve("openai/gpt-oss-20b").model == "openai/gpt-oss-20b"  # ids pass through unchanged


def test_escaped_and_malformed_keys_never_reach_the_client(tmp_path):
    secret = "sk/or-v1-0123456789abcdef"
    echo = lambda req: httpx.Response(401, text=json.dumps({"error": f"bad key {secret}"}).replace("/", "\\/"))
    config = G.load_config(None)
    config.update(ledger=str(tmp_path / "l.jsonl"), retry_sleep=False, max_retries=0)
    config["upstreams"]["portal"]["api_key"] = secret
    gw = G.Gateway(config, transport=httpx.MockTransport(echo))
    out, _ = gw.complete(dict(PLAIN, andal={"pin": True}))
    assert "0123456789abcdef" not in out.text + json.dumps(out.body)
    sent = []
    config["upstreams"]["portal"]["api_key"] = "sk-or-AAAA1111\nBBBB2222"  # a line break inside the key
    gw = G.Gateway(config, transport=httpx.MockTransport(lambda r: sent.append(r) or ok("x")))
    out, _ = gw.complete(dict(PLAIN, andal={"pin": True}))
    assert not sent and "AAAA1111" not in out.text and "BBBB2222" not in out.text
    key_file = tmp_path / "key"
    key_file.write_text("\ufeffsk-bom-0123456789\r\n", encoding="utf-8")
    config["upstreams"]["portal"].update(api_key="", api_key_file=str(key_file), api_key_env="ANDAL_NO_SUCH_VAR")
    assert G.Gateway(config).resolve("portal/oss-20b").api_key == "sk-bom-0123456789"


def test_odd_configs_load_and_doctor_keeps_a_removed_model_removed(tmp_path):
    from andal import doctor
    cfg_file = tmp_path / "andal.json"
    cfg_file.write_text(json.dumps({"models": {"gemma4": None, "x": "not an object"}}))
    cfg = G.load_config(str(cfg_file))
    assert "gemma4" not in cfg["models"] and "x" not in cfg["models"]
    doctor.apply({"gemma4": {"profile": {"max_retries": 2}}}, cfg_file)
    assert json.loads(cfg_file.read_text())["models"]["gemma4"] is None
    cfg_file.write_text(json.dumps({"upstreams": {n: None for n in G.DEFAULT_CONFIG["upstreams"]}}))
    try:
        G.load_config(str(cfg_file))
        raise AssertionError("a config with no upstream must be refused")
    except SystemExit as exc:
        assert "every upstream" in str(exc)


def test_health_needs_no_key_and_a_trickled_body_hits_the_total_deadline(tmp_path, monkeypatch):
    import socket
    import threading
    monkeypatch.setattr(G, "BODY_DEADLINE_SECONDS", 1)
    cfg = G.load_config(None)
    cfg.update(ledger=str(tmp_path / "l.jsonl"), listen="127.0.0.1:0", gateway_key="k")
    server = G.serve(cfg)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    try:
        # `andal bench` and the overnight runner probe /health without the key
        assert httpx.get(f"http://127.0.0.1:{port}/health").status_code == 200
        assert httpx.get(f"http://127.0.0.1:{port}/v1/models").status_code == 401
        with socket.create_connection(("127.0.0.1", port), timeout=10) as s:
            s.sendall(b"POST /v1/chat/completions HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\n"
                      b"Authorization: Bearer k\r\nContent-Length: 100\r\n\r\n")
            started = G.time.monotonic()
            try:
                while G.time.monotonic() - started < 8:  # one byte every 0.3 s never trips a per-read timeout
                    s.sendall(b" ")
                    G.time.sleep(0.3)
            except OSError:
                pass
            assert G.time.monotonic() - started < 5  # dropped at the 1 s deadline, not held for 8 s
    finally:
        server.shutdown()


def test_a_bench_slice_of_a_longer_ledger_verifies(tmp_path):
    gw, _ = _portal({"oss-20b": [ok("a"), ok("b"), ok("c")]}, tmp_path)
    for _ in range(3):
        out, route = gw.complete(dict(PLAIN))
        gw.record(dict(PLAIN), out, route, G.time.monotonic())
    lines = (tmp_path / "ledger.jsonl").read_text().splitlines()
    (tmp_path / "slice.jsonl").write_text("\n".join(lines[1:]) + "\n")  # what `andal bench` keeps
    assert G.verify_ledger(tmp_path / "slice.jsonl") == (2, 0, [])
