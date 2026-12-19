import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location("relay", Path(__file__).parents[1] / "portal" / "relay.py")
relay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(relay)

OK = json.dumps({"id": "r1", "model": "m", "usage": {"total_tokens": 3}, "choices": [{"message": {"content": "hi"}}]}).encode()
BAD = json.dumps({"error": {"message": "Model tool arguments do not match the advertised schema."}}).encode()


def run(answers):
    log, answers = [], iter(answers)
    out = relay.forward("/v1/chat/completions", b'{"model": "m"}', "Bearer secret", log.append, lambda *a: next(answers), lambda s: None)
    return out, log


def test_a_502_is_sent_again_and_both_replies_are_logged():
    out, log = run([(502, BAD), (200, OK)])
    assert out == (200, OK) and [r["http"] for r in log] == [502, 200]
    assert log[0]["error"]["message"].startswith("Model tool arguments") and log[1]["id"] == "r1"
    assert "secret" not in json.dumps(log)


def test_a_refused_key_is_not_sent_again_and_tries_are_capped():
    assert run([(401, BAD)])[0][0] == 401
    out, log = run([(502, BAD)] * 20)
    assert out[0] == 502 and len(log) == relay.TRIES


def test_a_forced_tool_call_is_asked_as_plain_json():
    sent, log = [], []
    ask = {"model": "m", "tool_choice": {"type": "function", "function": {"name": "submit_output"}},
           "tools": [{"function": {"name": "submit_output", "parameters": {"required": ["ok"]}}}],
           "messages": [{"role": "system", "content": "Tool-calling contract:\n1. ..."}, {"role": "user", "content": "Is it done?"}]}
    replies = iter(["I think so.", 'Sure:\n```json\n{"ok": true}\n```'])

    def post(path, body, auth):
        sent.append(json.loads(body))
        return 200, json.dumps({"choices": [{"message": {"content": next(replies)}}]}).encode()
    code, out = relay.forward("/v1/chat/completions", json.dumps(ask).encode(), "k", log.append, post, lambda s: None)
    assert code == 200 and json.loads(out)["choices"][0]["message"]["content"] == '{"ok": true}'
    assert len(log) == 2  # the reply without JSON counted as refused
    assert "tools" not in sent[0] and len(sent[0]["messages"]) == 1 and '"required": ["ok"]' in sent[0]["messages"][0]["content"]
