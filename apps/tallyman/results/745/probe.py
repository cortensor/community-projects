#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #745.

README "Embed an isolated agent session from Python" snippet uses a bare
@tool lookup_order (the #464 pattern) so the first SDK snippet a reader
copies stops at a policy confirmation; the @tool risk options were also
undocumented.

Checks (installed published release only, scripted loopback provider):
  c1 shipped README/description declares lookup_order with the READ_ONLY risk options
  c2 the @tool docstring documents the risk options (min_scope / idempotent)
  c3 the README-declared tool runs under the default action policy and its return
     value reaches the next model request without a policy confirmation prompt
  c4 an undeclared bare @tool is still held: no successful tool result, confirmation
  c5 the installed policy runtime distinguishes the two:
     ALLOW / READ_ONLY_ALLOW  vs  REQUIRE_CONFIRM / UNKNOWN_REVERSIBILITY
"""
from __future__ import annotations

import ast
import inspect
import json
import re
import sys
from pathlib import Path

SENTINEL = "ORDER-A-104-SHIPPED"
PROMPT = "Check order A-104"
TOOL_NAME = "lookup_order"
CFG = None
SP = None
STATE = {"sent": False}


# --------------------------------------------------------------------------- utils
def emit(cid, claim, ok, observed, bug_specific, scope):
    payload = {
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": str(observed).replace("\n", " ")[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }
    print("CHECK " + json.dumps(payload, ensure_ascii=False), flush=True)


def run_check(cid, claim, fn, bug_specific, scope):
    try:
        ok, observed = fn()
    except Exception as exc:  # noqa: BLE001
        ok, observed = False, "EXC %s: %s" % (type(exc).__name__, exc)
    emit(cid, claim, ok, observed, bug_specific, scope)


def distribution_texts():
    """Every markdown-ish text shipped with the installed openminion distribution."""
    out = []
    try:
        import importlib.metadata as md

        dist = md.distribution("openminion")
    except Exception as exc:  # noqa: BLE001
        return [("distribution_error", repr(exc))]
    try:
        payload = dist.metadata.get_payload()
        if payload and payload.strip():
            out.append(("metadata_description", payload))
    except Exception:
        pass
    for f in dist.files or []:
        s = str(f)
        if s.lower().endswith((".md", ".rst", ".txt")):
            try:
                p = Path(dist.locate_file(f))
                if p.is_file():
                    out.append((s, p.read_text(encoding="utf-8", errors="replace")))
            except Exception:
                pass
    try:
        import openminion

        base = Path(openminion.__file__).resolve().parent
        for p in sorted(base.rglob("*.md")):
            try:
                out.append((str(p), p.read_text(encoding="utf-8", errors="replace")))
            except Exception:
                pass
        for p in sorted(base.parent.glob("*.md")):
            try:
                out.append((str(p), p.read_text(encoding="utf-8", errors="replace")))
            except Exception:
                pass
    except Exception:
        pass
    return out


def find_readme_snippet(texts):
    """Return (source, python block) of the README snippet declaring lookup_order."""
    for src, text in texts:
        if not text:
            continue
        for block in re.findall(r"```python\n(.*?)```", text, flags=re.DOTALL):
            if "def lookup_order" in block:
                return src, block
    return None, None


def snippet_decorator_kwargs(block):
    """Keyword arguments of the @tool(...) decorator of lookup_order in the snippet."""
    tree = ast.parse(block)
    fn = next(
        n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "lookup_order"
    )
    dec = fn.decorator_list[0]
    if not isinstance(dec, ast.Call):
        return {}, "decorator-not-a-call"
    kwargs = {}
    for kw in dec.keywords:
        try:
            kwargs[kw.arg] = ast.literal_eval(kw.value)
        except Exception:
            kwargs[kw.arg] = "<expr>"
    return kwargs, ast.unparse(dec)


def build_tool_from_snippet(block):
    """Exec exactly the README snippet's imports + lookup_order definition."""
    tree = ast.parse(block)
    kept = [
        n
        for n in tree.body
        if isinstance(n, (ast.Import, ast.ImportFrom))
        or (isinstance(n, ast.FunctionDef) and n.name == "lookup_order")
    ]
    ns = {}
    exec(compile(ast.Module(body=kept, type_ignores=[]), "<readme>", "exec"), ns)
    return ns["lookup_order"]


def build_bare_tool():
    """The #464 pattern: a bare @tool with no risk declaration."""
    from openminion import tool as tool_dec

    @tool_dec
    def lookup_order_bare(order_id: str) -> str:
        """Look up an order by id (undeclared risk)."""
        return "%s %s" % (SENTINEL, order_id)

    return lookup_order_bare


# --------------------------------------------------------------------------- agent
def build_agent(tool_obj, approval_callback=None):
    import openminion

    Agent = getattr(openminion, "Agent")
    try:
        names = [p for p in inspect.signature(Agent.__init__).parameters if p != "self"]
    except Exception:
        names = []
    base = {}
    if "config_path" in names:
        base["config_path"] = CFG
    if approval_callback is not None and "approval_callback" in names:
        base["approval_callback"] = approval_callback
    tool_param = next((p for p in names if "tool" in p.lower()), None)
    tries = []
    if tool_param:
        variants = [
            ("list", [tool_obj]),
            ("dict", {getattr(tool_obj, "name", None) or TOOL_NAME: tool_obj}),
            ("single", tool_obj),
        ]
        for label, value in variants:
            kw = dict(base)
            kw[tool_param] = value
            try:
                return Agent(**kw), "%s=%s" % (tool_param, label)
            except Exception as exc:  # noqa: BLE001
                tries.append("%s=%s:%s" % (tool_param, label, type(exc).__name__))
    try:
        agent = Agent(**base)
    except Exception as exc:  # noqa: BLE001
        return None, "construct failed %s: %s | tries=%s" % (type(exc).__name__, exc, tries)
    for meth in (
        "register_tool",
        "add_tool",
        "use_tool",
        "register_tools",
        "add_tools",
        "set_tools",
    ):
        fn = getattr(agent, meth, None)
        if callable(fn):
            for label, arg in (("list", [tool_obj]), ("single", tool_obj)):
                try:
                    fn(arg)
                    return agent, "%s(%s)" % (meth, label)
                except Exception:
                    continue
    return agent, "no tool registration | tries=%s" % ";".join(tries)


def run_agent(agent, prompt=PROMPT):
    try:
        return agent.run(prompt, timeout_seconds=90)
    except TypeError:
        return agent.run(prompt)


def result_text(result):
    if result is None:
        return ""
    if isinstance(result, str):
        return result
    for attr in ("text", "output", "content", "answer", "message", "final"):
        val = getattr(result, attr, None)
        if isinstance(val, str) and val:
            return val
    try:
        return json.dumps(result, default=str)
    except Exception:
        return str(result)


def bodies():
    return [json.dumps(r, default=str) for r in (SP.requests or [])]


def sentinel_reaches_next_request(start_idx):
    """True when the tool return value is present in a model request after the call."""
    bs = bodies()
    call_idx = None
    for i in range(start_idx, len(bs)):
        if "call_1" in bs[i] and "tool_calls" in bs[i]:
            call_idx = i
            break
    if call_idx is None:
        return False, "no tool-call request seen"
    for i in range(call_idx + 1, len(bs)):
        if SENTINEL in bs[i]:
            return True, "tool result in request #%d of %d" % (i, len(bs))
    return False, "no request after the tool call carries the tool result (%d requests)" % len(bs)


def reply_for(req):
    try:
        body = req if isinstance(req, dict) else {}
        tools = body.get("tools") or []
        msgs = body.get("messages") or []
        has_prompt = any(
            PROMPT in str(m.get("content") or "") for m in msgs if isinstance(m, dict)
        )
        if (tools or has_prompt) and not STATE["sent"]:
            STATE["sent"] = True
            name = TOOL_NAME
            argv = {"order_id": "A-104"}
            if tools:
                fn = tools[0].get("function") or {}
                name = fn.get("name") or name
                props = ((fn.get("parameters") or {}).get("properties") or {})
                if props:
                    argv = {}
                    for pname, ps in props.items():
                        ptype = str((ps or {}).get("type") or "string").lower()
                        if ptype == "string":
                            argv[pname] = "A-104"
                        elif ptype in ("integer", "number"):
                            argv[pname] = 1
                        elif ptype == "boolean":
                            argv[pname] = True
                        else:
                            argv[pname] = "A-104"
            return {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": name, "arguments": json.dumps(argv)},
                    }
                ],
            }
    except Exception:
        pass
    return {"role": "assistant", "content": "FINAL_ANSWER"}


# --------------------------------------------------------------------------- checks
def c1_readme_declaration():
    texts = distribution_texts()
    src, block = find_readme_snippet(texts)
    if not block:
        return False, "no lookup_order python snippet in shipped texts: %s" % (
            ", ".join(sorted({t[0] for t in texts}))[:200]
        )
    kwargs, dec_text = snippet_decorator_kwargs(block)
    ok = str(kwargs.get("min_scope")).upper() == "READ_ONLY" and kwargs.get("idempotent") is True
    return ok, "src=%s decorator=%s kwargs=%s" % (src, dec_text[:60], kwargs)


def c2_docstring():
    import openminion

    doc = getattr(getattr(openminion, "tool", None), "__doc__", "") or ""
    try:
        from openminion.tools import decorator as dec_mod

        doc2 = getattr(getattr(dec_mod, "tool", None), "__doc__", "") or ""
    except Exception:
        doc2 = ""
    blob = doc + "\n" + doc2
    low = blob.lower()
    ok = (
        "min_scope" in blob
        and "READ_ONLY" in blob
        and ("WRITE_SAFE" in blob or "unknown" in low)
        and "idempotent" in low
    )
    return ok, "doc_len=%d mentions min_scope=%s READ_ONLY=%s WRITE_SAFE=%s idempotent=%s" % (
        len(blob),
        "min_scope" in blob,
        "READ_ONLY" in blob,
        "WRITE_SAFE" in blob,
        "idempotent" in low,
    )


def c3_readme_tool_runs():
    texts = distribution_texts()
    src, block = find_readme_snippet(texts)
    if not block:
        return False, "README snippet unavailable in installed distribution"
    tool_obj = build_tool_from_snippet(block)
    agent, how = build_agent(tool_obj)
    if agent is None:
        return False, "agent build failed: %s" % how
    STATE["sent"] = False
    start = len(SP.requests or [])
    result = run_agent(agent)
    text = result_text(result)
    reached, detail = sentinel_reaches_next_request(start)
    ok = reached and "confirm" not in text.lower()
    return ok, "agent=%s reached=%s(%s) text=%r" % (how, reached, detail, text[:110])


def c4_bare_tool_held():
    tool_obj = build_bare_tool()
    agent, how = build_agent(tool_obj)
    if agent is None:
        return False, "agent build failed: %s" % how
    STATE["sent"] = False
    start = len(SP.requests or [])
    result = run_agent(agent)
    text = result_text(result)
    bs = bodies()[start:]
    leaked = any(SENTINEL in b for b in bs)
    low = text.lower()
    held = ("confirm" in low) or ("approval" in low) or ("policy" in low)
    ok = (not leaked) and held
    return ok, "agent=%s tool_ran=%s text=%r" % (how, leaked, text[:110])


def c5_policy_evidence():
    import openminion

    pkg = Path(openminion.__file__).resolve().parent
    blob = []
    for p in sorted(pkg.rglob("*.py")):
        try:
            blob.append(p.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            pass
    src = "\n".join(blob)
    codes = {
        c: (c in src)
        for c in ("REQUIRE_CONFIRM", "READ_ONLY_ALLOW", "UNKNOWN_REVERSIBILITY")
    }

    # Route A: approval callback capture on the undeclared tool.
    route_a = ""
    captured = []

    def cb(request):
        captured.append(request)
        return False

    try:
        tool_obj = build_bare_tool()
        agent, how = build_agent(tool_obj, approval_callback=cb)
        if agent is not None:
            STATE["sent"] = False
            start = len(SP.requests or [])
            run_agent(agent)
            blob_txt = " ".join(repr(c) for c in captured)
            if captured:
                route_a = "callback=%s req_confirm=%s unknown_reversibility=%s" % (
                    len(captured),
                    "REQUIRE_CONFIRM" in blob_txt or "confirm" in blob_txt.lower(),
                    "UNKNOWN_REVERSIBILITY" in blob_txt
                    or "reversib" in blob_txt.lower(),
                )
            else:
                route_a = "callback not invoked (%s)" % how
    except Exception as exc:  # noqa: BLE001
        route_a = "route A error %s: %s" % (type(exc).__name__, exc)

    # Route B: risk classification of declared vs undeclared tool.
    route_b = ""
    try:
        from openminion.modules.policy.runtime.action_policy import (
            derive_tool_risk_registry,
            derive_tool_risk_spec,
        )

        texts = distribution_texts()
        _src, block = find_readme_snippet(texts)
        declared = build_tool_from_snippet(block) if block else build_bare_tool()
        bare = build_bare_tool()
        specs = {}
        for label, obj in (("declared", declared), ("bare", bare)):
            mapping = {}
            agent2, _how = build_agent(obj)
            for attr in ("tools", "_tools", "tool_registry"):
                val = getattr(agent2, attr, None) if agent2 is not None else None
                if isinstance(val, dict) and val:
                    mapping = val
                    break
            spec = None
            if mapping:
                reg = derive_tool_risk_registry(mapping)
                spec = list(reg.values())[0] if reg else None
            if spec is None:
                spec = derive_tool_risk_spec(tool_name=TOOL_NAME, tool=obj)
            specs[label] = spec
        d = specs.get("declared")
        b = specs.get("bare")
        d_txt = "%s/%s/%s" % (
            getattr(d, "risk_class", "?"),
            getattr(d, "side_effects", "?"),
            getattr(d, "reversibility", "?"),
        )
        b_txt = "%s/%s/%s" % (
            getattr(b, "risk_class", "?"),
            getattr(b, "side_effects", "?"),
            getattr(b, "reversibility", "?"),
        )
        route_b = "declared=%s bare=%s" % (d_txt, b_txt)
        class_ok = (
            d_txt != b_txt
            and "read" in d_txt.lower().split("/")[0]
            and "write" in b_txt.lower().split("/")[0]
            and "unknown" in b_txt.lower()
        )
    except Exception as exc:  # noqa: BLE001
        route_b = "route B error %s: %s" % (type(exc).__name__, exc)
        class_ok = False

    ok = (all(codes.values()) and class_ok) or (
        "UNKNOWN_REVERSIBILITY" in route_a and "callback=" in route_a
    )
    return ok, "codes=%s | %s | %s" % (codes, route_a, route_b)


def main():
    global CFG, SP
    from scripted_provider import ScriptedProvider, configure_openminion

    SP = ScriptedProvider(reply=reply_for)
    SP.__enter__()
    try:
        CFG = configure_openminion(SP.base_url)
        run_check(
            "c1",
            "The installed distribution's README/description declares lookup_order with "
            "min_scope=READ_ONLY and idempotent=True (not a bare @tool).",
            c1_readme_declaration,
            True,
            "here",
        )
        run_check(
            "c2",
            "The installed @tool decorator documents its risk options (min_scope READ_ONLY / "
            "WRITE_SAFE classification and idempotent) so readers are not left at the "
            "unknown-risk default.",
            c2_docstring,
            True,
            "here",
        )
        run_check(
            "c3",
            "Under the default action policy the README-declared lookup_order runs and its "
            "return value reaches the next model request with no policy confirmation prompt.",
            c3_readme_tool_runs,
            True,
            "provider-scripted",
        )
        run_check(
            "c4",
            "An undeclared bare @tool is still held by the default action policy: no successful "
            "tool result and the turn stops at the policy confirmation.",
            c4_bare_tool_held,
            False,
            "provider-scripted",
        )
        run_check(
            "c5",
            "The installed policy runtime keeps the two decisions apart: the declared lookup is "
            "ALLOW/READ_ONLY_ALLOW while the undeclared one is REQUIRE_CONFIRM/"
            "UNKNOWN_REVERSIBILITY.",
            c5_policy_evidence,
            False,
            "provider-scripted",
        )
    finally:
        try:
            SP.__exit__(None, None, None)
        except Exception:
            pass
    print("DONE")


if __name__ == "__main__":
    main()
