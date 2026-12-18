import inspect, json, os

def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    payload = {"id": cid, "claim": claim, "pass": bool(ok),
               "observed": str(observed)[:300], "bug_specific": bool(bug_specific),
               "scope": scope}
    print("CHECK " + json.dumps(payload), flush=True)

def run(cid, claim, fn, bug_specific=False):
    try:
        ok, obs = fn()
        emit(cid, claim, ok, obs, bug_specific)
    except Exception as e:
        emit(cid, claim, False, "EXC " + type(e).__name__ + ": " + str(e)[:220], bug_specific)

def f_d1():
    import openminion
    ver = getattr(openminion, "__version__", "?")
    pkgdir = os.path.dirname(openminion.__file__)
    site = os.path.dirname(pkgdir)
    hits = []
    for base in (pkgdir, site):
        for dp, dn, fnames in os.walk(base):
            dn[:] = [d for d in dn if d != "__pycache__"]
            for f in fnames:
                if f in ("tool_agent.py", "test_examples.py"):
                    hits.append(os.path.join(dp, f))
            if len(hits) > 6:
                break
    return True, "ver=%s entries=%s hits=%s" % (ver, sorted(os.listdir(pkgdir))[:14], hits[:3])

def f_d2():
    from openminion import tool
    sig = inspect.signature(tool)
    doc = (inspect.getdoc(tool) or "")[:100].replace("\n", " ")
    return True, "sig=%s doc=%s" % (sig, doc)

def f_d3():
    import openminion.tools.decorator as D
    src = inspect.getsource(D)
    lines = src.splitlines()
    return True, " | ".join(lines[149:177])[:290]

def f_d4():
    import openminion.tools.decorator as D
    src = inspect.getsource(D)
    lines = src.splitlines()
    return True, " | ".join(lines[177:203])[:290]

def f_d5():
    import openminion.tools.decorator as D
    src = inspect.getsource(D)
    i = src.find("lookup_order")
    return True, "idx=%d ctx=%s" % (i, src[max(0, i - 260):i + 20].replace("\n", " | ")[:250])

def f_d6():
    from openminion.modules.policy.runtime.action_policy import derive_tool_risk_spec
    src = inspect.getsource(derive_tool_risk_spec)
    return True, "sig=%s src=%s" % (inspect.signature(derive_tool_risk_spec),
                                   " | ".join(src.splitlines()[:12])[:200])

def f_d7():
    from openminion import tool
    from openminion.modules.policy.runtime.action_policy import derive_tool_risk_spec

    @tool
    def lookup_order(order_id: str) -> str:
        """Look up an order by id."""
        return "ready"

    spec = derive_tool_risk_spec(tool_name="lookup_order", tool=lookup_order)
    fields = {}
    for a in ("risk", "side_effects", "reversibility", "risk_level", "scope"):
        if hasattr(spec, a):
            fields[a] = getattr(spec, a)
    return True, "spec=%s repr=%s" % (fields, repr(spec)[:120])

def f_d8():
    from openminion import tool
    from openminion.modules.policy.runtime.action_policy import derive_tool_risk_spec

    @tool(min_scope="READ_ONLY", idempotent=True)
    def lookup_order(order_id: str) -> str:
        """Look up an order by id."""
        return "ready"

    spec = derive_tool_risk_spec(tool_name="lookup_order", tool=lookup_order)
    fields = {}
    for a in ("risk", "side_effects", "reversibility", "risk_level", "scope"):
        if hasattr(spec, a):
            fields[a] = getattr(spec, a)
    return True, "spec=%s repr=%s" % (fields, repr(spec)[:120])

def f_d9():
    from openminion.modules.policy.runtime.action_policy import build_action_policy_service
    from openminion.modules.tool.framework import build_registrar
    from openminion.modules.tool.registry import ToolRegistry
    return True, "policy=%s registrar=%s reg=%s" % (
        inspect.signature(build_action_policy_service),
        inspect.signature(build_registrar),
        sorted(m for m in dir(ToolRegistry) if not m.startswith("_"))[:12])

def f_d10():
    import openminion.modules.policy.runtime.action_policy as AP
    import openminion.modules.policy.runtime.service as SV
    return True, "ap=%s sv=%s" % (
        sorted(n for n in dir(AP) if not n.startswith("_"))[:14],
        sorted(n for n in dir(SV) if not n.startswith("_"))[:14])

def f_d11():
    import openminion
    return True, "AgentInit=%s run=%s" % (inspect.signature(openminion.Agent.__init__),
                                          inspect.signature(openminion.Agent.run))

def f_d12():
    from openminion.api import APIRuntime
    names = sorted(n for n in dir(APIRuntime) if not n.startswith("_"))
    fcp = getattr(APIRuntime, "from_config_path", None)
    return True, "names=%s fcp=%s" % (names[:14], inspect.signature(fcp) if fcp else None)

def f_d13():
    from openminion.base.config import OpenMinionConfig
    return True, "cfg=%s fields=%s" % (inspect.signature(OpenMinionConfig),
                                       sorted(n for n in dir(OpenMinionConfig) if not n.startswith("_"))[:12])

def f_d14():
    from openminion import tool

    @tool(min_scope="READ_ONLY", idempotent=True)
    def lookup_order(order_id: str) -> str:
        """Look up an order by id."""
        return "ready"

    spec = lookup_order.tool_family_spec()
    return True, "type=%s repr=%s" % (type(spec).__name__, str(spec)[:220])

run("d1", "installed release identity and presence of a shipped sdk example", f_d1)
run("d2", "public @tool decorator signature", f_d2)
run("d3", "decorator module source region A", f_d3)
run("d4", "decorator module source region B", f_d4)
run("d5", "decorator docstring context around lookup_order", f_d5)
run("d6", "derive_tool_risk_spec signature and body", f_d6)
run("d7", "risk spec derived for a bare @tool declaration", f_d7)
run("d8", "risk spec derived for a READ_ONLY idempotent declaration", f_d8)
run("d9", "action policy service, registrar and registry APIs", f_d9)
run("d10", "policy runtime module public names", f_d10)
run("d11", "Agent SDK surface", f_d11)
run("d12", "APIRuntime surface", f_d12)
run("d13", "OpenMinionConfig surface", f_d13)
run("d14", "tool_family_spec of a READ_ONLY tool", f_d14)
print("DONE", flush=True)
