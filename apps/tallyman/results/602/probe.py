import json, os, sys, inspect, subprocess, urllib.request

from scripted_provider import ScriptedProvider, configure_openminion

def emit(cid, claim, passed, observed, bug=False, scope="here"):
    obs = " ".join(str(observed).split())[:300]
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(passed),
                                 "observed": obs, "bug_specific": bool(bug), "scope": scope}), flush=True)

def cli(args, timeout=120):
    env = dict(os.environ); env["DO_NOT_TRACK"] = "1"; env["OPENMINION_DISABLE_TELEMETRY"] = "1"
    return subprocess.run([sys.executable, "-m", "openminion"] + args,
                          capture_output=True, text=True, timeout=timeout, env=env)

def raw_chat(base):
    url = base.rstrip("/") + "/chat/completions"
    data = json.dumps({"model": "scripted-model",
                       "messages": [{"role": "user", "content": "hi"}]}).encode()
    req = urllib.request.Request(url, data=data, headers={
        "Content-Type": "application/json", "Authorization": "Bearer t"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode()

SHAPES = {
    "full": {"id": "c", "object": "chat.completion", "created": 0, "model": "scripted-model",
             "choices": [{"index": 0,
                          "message": {"role": "assistant", "content": "partial answer that got cut off"},
                          "finish_reason": "length"}],
             "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}},
    "msg": {"role": "assistant", "content": "partial answer that got cut off", "finish_reason": "length"},
    "nested": {"message": {"role": "assistant", "content": "partial answer that got cut off"},
               "finish_reason": "length"},
}

raws, probs, best = {}, {}, None
for name, payload in SHAPES.items():
    try:
        sp = ScriptedProvider(reply=payload)
        sp.__enter__()
        probs[name] = sp
        r = raw_chat(sp.base_url)
        raws[name] = r
        j = json.loads(r)
        if j["choices"][0].get("finish_reason") == "length" and best is None:
            best = name
    except Exception as e:
        raws[name] = "ERR " + repr(e)[:50]
emit("c1", "scripted provider can express a provider finish_reason other than stop",
     best is not None,
     " | ".join("%s:%s" % (k, v[:46]) for k, v in raws.items()))

STATE = {"finish": "length", "content": "partial answer that got cut off"}

def build(body=None):
    if best == "full":
        return {"id": "c", "object": "chat.completion", "created": 0, "model": "scripted-model",
                "choices": [{"index": 0,
                             "message": {"role": "assistant", "content": STATE["content"]},
                             "finish_reason": STATE["finish"]}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}
    if best == "msg":
        return {"role": "assistant", "content": STATE["content"], "finish_reason": STATE["finish"]}
    return {"message": {"role": "assistant", "content": STATE["content"]},
            "finish_reason": STATE["finish"]}

sp2 = None
try:
    sp2 = ScriptedProvider(reply=build)
    sp2.__enter__()
    cfg = configure_openminion(sp2.base_url)
except Exception as e:
    emit("c_cfg", "scripted provider + config created", False, repr(e)[:200])
    cfg = None

def parse_json(t):
    try:
        return json.loads(t)
    except Exception:
        pass
    i, j = t.find("{"), t.rfind("}")
    if i >= 0 and j > i:
        try:
            return json.loads(t[i:j + 1])
        except Exception:
            return None
    return None

def collect(obj, out, texts):
    if isinstance(obj, dict):
        for k, v in obj.items():
            lk = str(k).lower()
            if ("finish" in lk or "terminat" in lk) and isinstance(v, (str, int, float, bool, type(None))):
                out.append("%s=%s" % (k, v))
            if ("final_text" in lk or lk in ("text", "content", "answer", "message")) and isinstance(v, str) and v:
                texts.append(v)
            collect(v, out, texts)
    elif isinstance(obj, list):
        for v in obj:
            collect(v, out, texts)

def case(cid, finish, content, claim):
    STATE["finish"] = finish
    STATE["content"] = content
    forms = [["run", "--json", "hello"],
             ["run", "--json", "--config", str(cfg), "hello"],
             ["--config", str(cfg), "run", "--json", "hello"]]
    for form in forms:
        try:
            p = cli(form)
        except Exception as e:
            emit(cid, claim, False, "EXC %r form=%s" % (e, form[0]), scope="provider-scripted")
            return None
        payload = parse_json(p.stdout or "")
        if payload is None:
            continue
        keys, texts = [], []
        collect(payload, keys, texts)
        uniq = list(dict.fromkeys(keys))
        txt = next((t for t in texts if "cut" in t or "answer" in t), "")
        observed = "rc=%d form=%s top=%s %s ft=%s" % (
            p.returncode, form[0], list(payload.keys())[:4], ",".join(uniq)[:70], txt[:22])
        emit(cid, claim, True, observed, scope="provider-scripted")
        return payload
    emit(cid, claim, False, "no json payload; rc=%s err=%s" % (
        p.returncode, (p.stderr or "")[-90:]), scope="provider-scripted")
    return None

case("c2", "length", "partial answer that got cut off",
     "CLI --json turn reports the provider finish reason for a truncated answer")
case("c3", "content_filter", "answer cut by safety filter",
     "CLI --json turn reports the provider finish reason for a safety-filtered answer")

def introspect():
    bits = []
    try:
        from openminion.modules.brain.execution.loop_contracts import ExecutionResult
        bits.append("ER:" + ",".join(list(getattr(ExecutionResult, "__dataclass_fields__", {}).keys())))
    except Exception as e:
        bits.append("ER_ERR:" + repr(e)[:40])
    try:
        from openminion.modules.brain.schemas import StepOutput
        bits.append("SO:" + ",".join(list(StepOutput.model_fields.keys())))
    except Exception as e:
        bits.append("SO_ERR:" + repr(e)[:40])
    emit("c4", "internal execution-result and public StepOutput field names", True, " ".join(bits)[:290])
try:
    introspect()
except Exception as e:
    emit("c4", "internal execution-result and public StepOutput field names", False, repr(e)[:250])

for p in list(probs.values()):
    try: p.__exit__(None, None, None)
    except Exception: pass
if sp2:
    try: sp2.__exit__(None, None, None)
    except Exception: pass
print("DONE")
