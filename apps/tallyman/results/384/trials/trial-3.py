import inspect
import json
import os
import sys
import tempfile
import threading
import time
import traceback


def _mockenv():
    """Pinned isolation helper: empty HOME / OPENMINION_HOME / OPENMINION_DATA_ROOT."""
    root = tempfile.mkdtemp(prefix="om384_")
    os.environ["HOME"] = root
    os.environ["OPENMINION_HOME"] = os.path.join(root, "home")
    os.environ["OPENMINION_DATA_ROOT"] = os.path.join(root, "data")
    for d in (os.environ["OPENMINION_HOME"], os.environ["OPENMINION_DATA_ROOT"]):
        os.makedirs(d, exist_ok=True)
    os.chdir(root)
    return root


def log(*a):
    print(" ".join(str(x) for x in a), file=sys.stderr, flush=True)


_mockenv()

import openminion
from openminion import tool
from scripted_provider import ScriptedProvider, configure_openminion
from openminion.api.queries import runs as rq, sessions as sq

RUN_PARAMS = set(inspect.signature(openminion.Agent.run).parameters)
INIT_PARAMS = set(inspect.signature(openminion.Agent.__init__).parameters)
log("VER", getattr(openminion, "__version__", "?"))
log("RUNPARAMS", sorted(RUN_PARAMS))
log("INITPARAMS", sorted(INIT_PARAMS))
for _mod, _name in ((rq, "list_runs"), (rq, "list_run_events"),
                     (sq, "list_session_events"), (sq, "list_session_messages")):
    _fn = getattr(_mod, _name, None)
    log("SIG", _name, str(inspect.signature(_fn))[:200] if _fn else "MISSING")


class NotJSON:
    pass


@tool(idempotent=True, min_scope="READ_ONLY")
def bad_return() -> str:
    """Return an object that cannot be JSON-serialized."""
    return NotJSON()


@tool(idempotent=True, min_scope="READ_ONLY")
def boom() -> str:
    """Raise a recoverable runtime error."""
    raise RuntimeError("kaboom")


@tool(idempotent=True, min_scope="READ_ONLY")
def ok_tool() -> str:
    """Return ok."""
    return "ok"


@tool(dangerous=True, min_scope="READ_ONLY")
def danger_tool() -> str:
    """Dangerous tool that should require approval."""
    return "danger-ok"


STATE = {"tool": "ok_tool", "mode": "normal", "calls": 0}
APPROVALS = []


def _reply(body):
    STATE["calls"] += 1
    msgs = body.get("messages") or []
    if STATE["mode"] == "block":
        time.sleep(10)
        return "late"
    if any(m.get("role") == "tool" for m in msgs):
        return "handled"
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [{"id": "call_1", "type": "function",
                        "function": {"name": STATE["tool"], "arguments": "{}"}}],
    }


def do_run(cfg, sid, tool_obj, timeout_seconds=90, approval=None, cancel=None):
    obs = {}
    kwargs = {}
    if approval is not None and "approval_callback" in RUN_PARAMS:
        kwargs["approval_callback"] = approval
    if cancel is not None and "cancel_event" in RUN_PARAMS:
        kwargs["cancel_event"] = cancel
    try:
        with openminion.Agent(config_path=cfg, tools=[tool_obj], session_id=sid) as agent:
            r = agent.run("please call the tool", timeout_seconds=timeout_seconds, **kwargs)
        obs["run_state"] = getattr(r, "run_state", None)
        obs["text"] = str(getattr(r, "text", ""))[:160]
        obs["run_id"] = getattr(r, "run_id", None)
        obs["session_id"] = getattr(r, "session_id", None)
        obs["fields"] = ",".join(n for n in dir(r) if not n.startswith("_"))
        obs["raw"] = json.dumps(getattr(r, "raw", None), default=str)[:1400]
        obs["output"] = repr(getattr(r, "output", None))[:200]
        obs["metadata"] = json.dumps(getattr(r, "metadata", None), default=str)[:400]
        obs["stats"] = json.dumps(getattr(r, "stats", None), default=str)[:400]
    except Exception as e:
        obs["raised"] = type(e).__module__ + "." + type(e).__name__ + ": " + str(e)[:200]
        obs["tb"] = traceback.format_exc()[-500:]
    return obs


def read_state(cfg, sid, rid):
    out = {}
    for label, fn in (("runs", getattr(rq, "list_runs", None)),
                      ("run_events", getattr(rq, "list_run_events", None)),
                      ("session_events", getattr(sq, "list_session_events", None)),
                      ("session_messages", getattr(sq, "list_session_messages", None))):
        if fn is None:
            out[label] = "MISSING"
            continue
        try:
            params = inspect.signature(fn).parameters
            kwargs = {}
            if "config_path" in params:
                kwargs["config_path"] = cfg
            if "session_id" in params:
                kwargs["session_id"] = sid
            if "run_id" in params and rid:
                kwargs["run_id"] = rid
            if "limit" in params:
                kwargs["limit"] = 100
            out[label] = json.dumps(fn(**kwargs), default=str)[:1600]
        except Exception as e:
            out[label] = "ERR " + repr(e)[:250]
    return out


with ScriptedProvider(reply=_reply) as sp:
    cfg = configure_openminion(sp.base_url)
    log("CFGPATH", str(cfg))

    # case 1: serialization failure
    STATE["tool"] = "bad_return"
    STATE["mode"] = "normal"
    o1 = do_run(cfg, "s_ser", bad_return)
    log("CASE1_SER", json.dumps(o1, default=str)[:2600])

    # case 2: recoverable tool error
    STATE["tool"] = "boom"
    o2 = do_run(cfg, "s_boom", boom)
    log("CASE2_BOOM", json.dumps(o2, default=str)[:2200])

    # case 3: normal success
    STATE["tool"] = "ok_tool"
    o3 = do_run(cfg, "s_ok", ok_tool)
    log("CASE3_OK", json.dumps(o3, default=str)[:2200])

    # case 4: timeout (provider blocks)
    STATE["mode"] = "block"
    o4 = do_run(cfg, "s_to", ok_tool, timeout_seconds=3)
    log("CASE4_TIMEOUT", json.dumps(o4, default=str)[:2200])
    STATE["mode"] = "normal"

    # case 5: cancellation (provider blocks, cancel_event fires)
    STATE["mode"] = "block"
    ev = threading.Event()
    threading.Timer(1.5, ev.set).start()
    o5 = do_run(cfg, "s_cancel", ok_tool, timeout_seconds=90, cancel=ev)
    log("CASE5_CANCEL", json.dumps(o5, default=str)[:2200])
    STATE["mode"] = "normal"

    # case 6: approval pause (dangerous tool, deny)
    def deny(name, args, approval_id):
        APPROVALS.append((name, approval_id))
        return False

    o6 = do_run(cfg, "s_appr", danger_tool, approval=deny)
    log("CASE6_APPROVAL", json.dumps(o6, default=str)[:2200])
    log("APPROVALS", APPROVALS)
    log("PROVIDER_CALLS", STATE["calls"])

    for tag, sid, rid in (("SER", "s_ser", o1.get("run_id")), ("OK", "s_ok", o3.get("run_id"))):
        log("READER_" + tag, json.dumps(read_state(cfg, sid, rid), default=str)[:3200])

print("DONE")
