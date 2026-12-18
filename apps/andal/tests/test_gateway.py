"""Gateway behaviour against a scripted upstream (no network).

The scripted failures are the ones recorded live through OpenRouter:
Groq rejecting a sampled tool call with HTTP 400, Bedrock returning an empty
message after stripping a hallucinated tool call, and the empty+length trap.
"""

import json

import httpx

from andal import gateway as G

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
    gw, _ = make([ok(content=None), ok(tool_calls=SUBMIT, finish="tool_calls")], tmp_path)
    out, _ = gw.complete(request())
    assert out.repairs == ["retry:empty"] and out.attempts == 2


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
