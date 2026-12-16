import inspect, json, os, pathlib, sys

def emit(cid, claim, ok, observed, bug_specific=False, scope="here", limit=300):
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
          "observed": str(observed)[:limit], "bug_specific": bool(bug_specific),
          "scope": scope}), flush=True)

def run(cid, claim, fn, bug_specific=False, scope="here", limit=300):
    try:
        ok, obs = fn()
        emit(cid, claim, ok, obs, bug_specific, scope, limit)
    except Exception as e:
        emit(cid, claim, False, "EXC %s: %s" % (type(e).__name__, str(e)[:180]), bug_specific, scope, limit)

DATA_ROOT = pathlib.Path(os.environ.get("OPENMINION_DATA_ROOT") or os.getcwd())

def mk_tool(readonly):
    from openminion import tool
    if readonly:
        @tool(min_scope="READ_ONLY", idempotent=True)
        def lookup_order(order_id: str) -> str:
            """Look up the status of an order by id."""
            return "order %s: ready" % order_id
    else:
        @tool
        def lookup_order(order_id: str) -> str:
            """Look up the status of an order by id."""
            return "order %s: ready" % order_id
    return lookup_order

def get_cfg():
    from openminion.base.config import OpenMinionConfig
    strategies = []
    try:
        strategies.append(("ctor", lambda: OpenMinionConfig()))
    except Exception as e:
        strategies.append(("ctor_ERR", lambda: OpenMinionConfig()))
    return strategies

def build_policy(tool_fn):
    from openminion.base.config import OpenMinionConfig
    from openminion.modules.policy.runtime.action_policy import build_action_policy_service
    from openminion.modules.tool.framework import build_registrar
    from openminion.modules.tool.registry import ToolRegistry
    cfg = None
    err = ""
    for name, fn in (("ctor", lambda: OpenMinionConfig()),
                     ("from_path", lambda: OpenMinionConfig.from_path(os.environ["PROBE_CFG"])),
                     ("load", lambda: OpenMinionConfig.load(os.environ["PROBE_CFG"])),
                     ("from_dict", lambda: OpenMinionConfig.from_dict(json.load(open(os.environ["PROBE_CFG"]))))):
        try:
            cfg = fn()
            if cfg is not None:
                break
        except Exception as e:
            err = "%s:%s" % (name, type(e).__name__)
    if cfg is None:
        raise RuntimeError("no config: " + err)
    registry = ToolRegistry()
    build_registrar(tool_fn.tool_family_spec()).register(registry)
    policy = build_action_policy_service(config=cfg, tool_registry=registry, data_root=DATA_ROOT)
    return policy, registry

def c1():
    tool_fn = mk_tool(True)
    policy, registry = build_policy(tool_fn)
    return True, "%s.check%s" % (type(policy).__name__, str(inspect.signature(policy.check))[:110])

def c2():
    tool_fn = mk_tool(True)
    policy, registry = build_policy(tool_fn)
    src = inspect.getsource(type(policy).check)
    return True, " ".join(src.split())[:300]

def c3():
    tool_fn = mk_tool(True)
    fs = tool_fn.tool_family_spec()
    d = {k: v for k, v in vars(fs).items()} if hasattr(fs, "__dict__") else {}
    return True, "RO_spec=%s" % (repr(fs)[:260],)

def c4():
    tool_fn = mk_tool(False)
    fs = tool_fn.tool_family_spec()
    return True, "bare_spec=%s" % (repr(fs)[:260],)

def c5():
    tool_fn = mk_tool(True)
    policy, registry = build_policy(tool_fn)
    ids = [m for m in dir(registry) if not m.startswith("_")]
    return True, "reg=%s ids=%s" % (ids[:8], getattr(registry, "list_tool_ids", lambda: "n/a")())

def c6():
    from openminion.modules.policy.runtime.action_policy import derive_tool_risk_spec
    tool_fn = mk_tool(False)
    fs = tool_fn.tool_family_spec()
    try:
        a = repr(derive_tool_risk_spec(tool_name="lookup_order", tool=fs))[:120]
    except Exception as e:
        a = "ERR " + type(e).__name__
    try:
        b = repr(derive_tool_risk_spec(tool_name="lookup_order", tool=tool_fn))[:120]
    except Exception as e:
        b = "ERR " + type(e).__name__
    return True, "from_spec=%s | from_fn=%s" % (a, b)

def c7():
    import openminion
    site = os.path.dirname(os.path.dirname(openminion.__file__))
    found = []
    npy = 0
    for dp, dn, fns in os.walk(site, followlinks=True):
        dn[:] = [d for d in dn if d != "__pycache__"]
        for f in fns:
            if f.endswith(".py"):
                npy += 1
                if f == "tool_agent.py":
                    found.append(os.path.join(dp, f))
    return True, "site=%s py=%d example_files=%s" % (os.path.basename(site), npy, found[:2])

run("c1", "policy service class and check() signature", c1, limit=160)
run("c2", "policy check() implementation", c2, limit=300)
run("c3", "family spec of a READ_ONLY idempotent tool", c3, limit=270)
run("c4", "family spec of a bare tool", c4, limit=270)
run("c5", "tool registry ids after registering the family", c5, limit=160)
run("c6", "derive_tool_risk_spec on family spec vs function", c6, limit=260)
run("c7", "does the wheel ship the sdk tool_agent example", c7, limit=160)
print("DONE", flush=True)
