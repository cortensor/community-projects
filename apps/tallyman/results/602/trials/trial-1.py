import json, os, sys, inspect, subprocess, urllib.request, importlib.metadata

def emit(cid, claim, passed, observed, bug_specific=False, scope="here"):
    obs = " ".join(str(observed).split())[:300]
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(passed),
                                 "observed": obs, "bug_specific": bool(bug_specific),
                                 "scope": scope}), flush=True)

def guard(cid, claim, fn, scope="here"):
    try:
        fn()
    except Exception as exc:
        emit(cid, claim, False, "EXC " + repr(exc)[:270], scope=scope)

# ---------- version ----------
def d_version():
    v = importlib.metadata.version("openminion")
    emit("d_version", "installed openminion version", True, v)
guard("d_version", "installed openminion version", d_version)

# ---------- brain internals ----------
try:
    from openminion.modules.brain.execution import dispatch as _disp
    from openminion.modules.brain.execution import loop_contracts as _lc
    src = inspect.getsource(_disp._respond_execute)
    lines = src.splitlines()
    for i in range(0, len(lines), 11):
        emit("d_src_%d" % i, "source chunk of _respond_execute", True,
             "\n".join(lines[i:i+11]))
except Exception as exc:
    emit("d_src_err", "source of _respond_execute", False, repr(exc))

def d_ctx():
    from openminion.modules.brain.execution.loop_contracts import ExecutionContext, ExecutionResult
    emit("d_exec_ctx", "ExecutionContext signature", True, str(inspect.signature(ExecutionContext)))
    emit("d_exec_res", "ExecutionResult signature", True, str(inspect.signature(ExecutionResult)))
guard("d_ctx", "ExecutionContext signature", d_ctx)

def d_stepout():
    from openminion.modules.brain.schemas import StepOutput
    emit("d_stepout", "StepOutput public fields", True, str(list(StepOutput.model_fields.keys())))
guard("d_stepout", "StepOutput public fields", d_stepout)

def d_consts():
    import openminion.modules.brain.constants as c
    names = [n for n in dir(c) if n.isupper()]
    vals = []
    for n in names:
        v = getattr(c, n)
        if isinstance(v, (str, int, float, bool, tuple, list)):
            vals.append("%s=%r" % (n, v))
    emit("d_consts", "brain constants", True, "; ".join(vals))
guard("d_consts", "brain constants", d_consts)

def d_meta():
    import openminion.modules.brain.meta as m
    vals = []
    for n in dir(m):
        if n.isupper() or n[:1].isupper():
            o = getattr(m, n)
            vals.append("%s:%s" % (n, type(o).__name__))
    emit("d_meta", "brain.meta members", True, "; ".join(vals))
guard("d_meta", "brain.meta members", d_meta)

# ---------- public SDK surface ----------
def d_sdk():
    import openminion
    emit("d_sdk_dir", "openminion public names", True, ", ".join(n for n in dir(openminion) if not n.startswith("_"))[:900])
    try:
        emit("d_agent_init", "Agent.__init__ signature", True, str(inspect.signature(openminion.Agent.__init__)))
        emit("d_agent_run", "Agent.run signature", True, str(inspect.signature(openminion.Agent.run)))
        emit("d_agent_pub", "Agent public methods", True, ", ".join(m for m in dir(openminion.Agent) if not m.startswith("_")))
    except Exception as e:
        emit("d_agent_err", "Agent signature", False, repr(e))
    try:
        from openminion.api import APIRuntime
        emit("d_api_rt", "APIRuntime.from_config_path", True, str(inspect.signature(APIRuntime.from_config_path)))
        emit("d_api_methods", "APIRuntime methods", True, ", ".join(m for m in dir(APIRuntime) if not m.startswith("_")))
    except Exception as e:
        emit("d_api_err", "APIRuntime", False, repr(e))
guard("d_sdk", "sdk surface", d_sdk)

# ---------- scripted provider calibration ----------
CURRENT = {"payload": {"role": "assistant", "content": "hello"}}

def reply_fn(body):
    return CURRENT["payload"]

sp = ScriptedProvider(reply=reply_fn)
sp.__enter__()
try:
    emit("d_base_url", "scripted provider base url", True, str(sp.base_url))
    cfg = configure_openminion(sp.base_url)
    emit("d_cfg_path", "configure_openminion returned path", True, str(cfg))
    try:
        emit("d_cfg_text", "config file content", True, open(str(cfg)).read()[:300])
    except Exception as e:
        emit("d_cfg_text", "config file content", False, repr(e))

    VARIANTS = {
        "full": {"id": "chatcmpl-1", "object": "chat.completion", "created": 0, "model": "scripted-model",
                 "choices": [{"index": 0, "message": {"role": "assistant", "content": "hello"},
                              "finish_reason": "length"}],
                 "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}},
        "msg_reason": {"role": "assistant", "content": "hello", "finish_reason": "length"},
        "nested": {"message": {"role": "assistant", "content": "hello"}, "finish_reason": "length"},
        "content_reason": {"content": "hello", "finish_reason": "length"},
    }

    def raw_chat():
        base = str(sp.base_url).rstrip("/")
        last = ""
        for path in (base + "/chat/completions", base + "/v1/chat/completions"):
            data = json.dumps({"model": "scripted-model",
                               "messages": [{"role": "user", "content": "hi"}]}).encode()
            req = urllib.request.Request(path, data=data, headers={
                "Content-Type": "application/json", "Authorization": "Bearer test"})
            try:
                with urllib.request.urlopen(req, timeout=20) as resp:
                    return path, resp.read().decode()
            except Exception as e:
                last = "%s -> %r" % (path, e)
        return "", last

    best = None
    for name, payload in VARIANTS.items():
        CURRENT["payload"] = payload
        path, raw = raw_chat()
        emit("d_raw_" + name, "raw provider response for variant " + name, True,
             path + " :: " + raw[:240])
        try:
            j = json.loads(raw)
            fr = j["choices"][0].get("finish_reason")
            if fr == "length" and best is None:
                best = name
        except Exception:
            pass
    emit("d_raw_best", "variant that carries finish_reason=length", True, str(best))
    CURRENT["payload"] = VARIANTS[best or "full"]
finally:
    pass

# ---------- CLI discovery ----------
def run_cli(args, timeout=90):
    env = dict(os.environ)
    env["DO_NOT_TRACK"] = "1"
    env["OPENMINION_DISABLE_TELEMETRY"] = "1"
    p = subprocess.run([sys.executable, "-m", "openminion"] + args,
                       capture_output=True, text=True, timeout=timeout, env=env)
    return p

def d_cli_help():
    try:
        p = run_cli(["run", "--help"], timeout=60)
        emit("d_cli_help", "openminion run --help", True,
             "rc=%d " % p.returncode + (p.stdout or "")[:600])
    except Exception as e:
        emit("d_cli_help", "openminion run --help", False, repr(e))
guard("d_cli_help", "openminion run --help", d_cli_help)

def parse_json(text):
    try:
        return json.loads(text)
    except Exception:
        pass
    i, j = text.find("{"), text.rfind("}")
    if i >= 0 and j > i:
        try:
            return json.loads(text[i:j+1])
        except Exception:
            return None
    return None

def d_cli_run():
    global CLI_PAYLOAD
    attempts = [
        ["run", "--json", "hello"],
        ["run", "--json", "--config", str(cfg), "hello"],
        ["--config", str(cfg), "run", "--json", "hello"],
    ]
    for args in attempts:
        try:
            p = run_cli(args)
        except Exception as e:
            emit("d_cli_run", "cli run attempt " + " ".join(args), False, repr(e))
            continue
        out = (p.stdout or "")
        emit("d_cli_rc", "cli attempt %s rc" % " ".join(args), True,
             "args=%s rc=%d out=%s err=%s" % (" ".join(args), p.returncode, out[:200], (p.stderr or "")[:200]))
        payload = parse_json(out)
        if payload is not None:
            CLI_PAYLOAD = payload
            emit("d_cli_keys", "cli json payload top-level keys", True, str(list(payload.keys())))
            def find_turn(o, depth=0):
                if isinstance(o, dict):
                    if "final_text" in o or ("metadata" in o and isinstance(o.get("metadata"), dict)):
                        return o
                    for v in o.values():
                        r = find_turn(v, depth+1)
                        if r is not None:
                            return r
                elif isinstance(o, list):
                    for v in o:
                        r = find_turn(v, depth+1)
                        if r is not None:
                            return r
                return None
            turn = find_turn(payload)
            if turn is not None:
                emit("d_cli_turn", "turn subtree of cli json payload", True, json.dumps(turn)[:600])
            else:
                emit("d_cli_turn", "turn subtree of cli json payload", False, json.dumps(payload)[:600])
            return
    emit("d_cli_run", "cli run produced json", False, "no parseable json payload")
guard("d_cli_run", "cli run produced json", d_cli_run)

sp.__exit__(None, None, None)
print("DONE")
