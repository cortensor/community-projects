"""Release-acceptance probe for openminion issue #973 (R_PREV 0.1.25 -> R_FIX 0.1.26).

Verifies that a parent Agent and a same-thread Handoff target / subagent sharing the
same @openminion.tool declaration on one APIRuntime reuse the existing ToolSpec
instead of raising ToolRuntimeError("Tool already registered"), that distinct tools
colliding on one runtime name are still refused and rolled back, and that visibility /
risk-profile state / outer registrations survive ordinary return and failure-unwind.
"""
from __future__ import annotations

import inspect
import json
from contextlib import ExitStack


def emit(cid, claim, ok, observed, bug_specific, scope="here"):
    print(
        "CHECK "
        + json.dumps(
            {
                "id": cid,
                "claim": claim,
                "pass": bool(ok),
                "observed": str(observed)[:300],
                "bug_specific": bool(bug_specific),
                "scope": scope,
            }
        ),
        flush=True,
    )


def run_check(cid, claim, fn, bug_specific=True, scope="here"):
    try:
        ok, observed = fn()
    except BaseException as exc:  # noqa: BLE001
        ok = False
        observed = "{}({}: {})".format(
            type(exc).__name__,
            type(exc).__name__,
            str(exc).replace("ToolRuntimeError: Tool already registered: ", "already-registered "),
        )[:110]
    emit(cid, claim, ok, observed, bug_specific, scope)


def main():
    from scripted_provider import ScriptedProvider, configure_openminion
    from openminion import Agent, tool
    from openminion.api.handoff import Handoff, subagent
    from openminion.modules.tool.errors import ToolRuntimeError
    from openminion.modules.tool.registry import ToolRegistry

    exec_log = []

    @tool
    def lookup_price(symbol: str) -> str:
        """Look up token price."""
        exec_log.append(symbol)
        return "{}:100".format(symbol)

    @tool(name="collide")
    def collide_a(left: int, right: int) -> int:
        """First colliding tool."""
        return left

    @tool(name="collide")
    def collide_b(left: int, right: int) -> int:
        """Second colliding tool."""
        return right

    @tool
    def extra_only(left: int, right: int) -> int:
        """Tool unique to the failing run."""
        return left + right

    with ScriptedProvider(reply="pong") as sp:
        cfg = configure_openminion(sp.base_url)
        try:
            from openminion.api import APIRuntime
        except BaseException:  # noqa: BLE001
            APIRuntime = None

        def new_runtime():
            if APIRuntime is None:
                return None
            try:
                return APIRuntime.from_config_path(cfg)
            except BaseException:  # noqa: BLE001
                return None

        def make_agent(tools, handoffs=None, name=None, runtime=None):
            kwargs = {"tools": list(tools)}
            if name:
                kwargs["name"] = name
            if runtime is not None:
                kwargs["runtime"] = runtime
            if handoffs:
                kwargs["handoffs"] = list(handoffs)
            return Agent(**kwargs)

        def reg_all(reg):
            items = reg.list()
            if isinstance(items, dict):
                return list(items.values())
            return list(items)

        def reg_names(reg):
            return [str(getattr(s, "name", s)).strip() for s in reg_all(reg)]

        def spec_for(reg, name):
            items = reg.list()
            if isinstance(items, dict):
                found = items.get(name)
                if found is not None:
                    return found
            for s in reg_all(reg):
                if str(getattr(s, "name", "")).strip() == name:
                    return s
            return None

        def call_handler(spec):
            """Invoke the registered handler once; return observed side effects."""
            base = getattr(spec, "handler", None)
            cands = []
            for c in (base, inspect.unwrap(base) if base is not None else None):
                if c is None:
                    continue
                cands.append(c)
                for attr in ("handler", "func", "__wrapped__", "fn"):
                    nxt = getattr(c, attr, None)
                    if callable(nxt):
                        cands.append(nxt)
            before = len(exec_log)
            last = None
            for c in cands:
                try:
                    c("BTC")
                    return len(exec_log) - before
                except BaseException as exc:  # noqa: BLE001
                    last = exc
            raise RuntimeError("no callable handler: {}".format(last))

        # ------------------------------------------------------------------
        def c1():
            import importlib.metadata as md

            ver = md.version("openminion")
            src = inspect.getsource(Agent._register_tools_for_run)
            markers = [
                m
                for m in (
                    "restored_visibility",
                    "args_model is spec.args_model",
                    "inspect.unwrap(existing.handler)",
                )
                if m in src
            ]
            return bool(markers), "v={} fix_markers={}/3".format(ver, len(markers))

        run_check(
            "c1",
            "The installed openminion release contains the shared-runtime tool-reuse fix in Agent._register_tools_for_run and its version is recorded.",
            c1,
            bug_specific=True,
        )

        # ------------------------------------------------------------------
        def c2():
            reg = ToolRegistry()
            agent = make_agent([lookup_price])
            with ExitStack() as outer:
                n1, _ = agent._register_tools_for_run(reg, outer)
                with ExitStack() as inner:
                    n2, _ = agent._register_tools_for_run(reg, inner)
                    during = reg_names(reg)
                after = reg_names(reg)
            ok = (
                "lookup_price" in list(n1)
                and "lookup_price" not in list(n2)
                and "lookup_price" in during
                and "lookup_price" in after
            )
            return ok, "first={} reuse_new={} kept={}".format(
                list(n1), list(n2), "lookup_price" in after
            )

        run_check(
            "c2",
            "Re-entering Agent._register_tools_for_run with the same @tool declaration reuses the existing ToolSpec instead of raising ToolRuntimeError and does not report it as newly added.",
            c2,
            bug_specific=True,
        )

        # ------------------------------------------------------------------
        def c3():
            rt = new_runtime()
            reg = rt.tools if rt is not None else ToolRegistry()
            child = make_agent([lookup_price], name="child-agent", runtime=rt)
            parent = make_agent(
                [lookup_price], handoffs=[Handoff(target=child)], name="parent", runtime=rt
            )
            with ExitStack() as outer:
                parent._register_tools_for_run(reg, outer)
                with ExitStack() as inner:
                    child._register_tools_for_run(reg, inner)
                    during = reg_names(reg)
                after = reg_names(reg)
            n = during.count("lookup_price")
            ok = n == 1 and "lookup_price" in after
            return ok, "handoff shared runtime: copies={} survives={}".format(
                n, "lookup_price" in after
            )

        run_check(
            "c3",
            "A parent Agent and its same-thread Handoff target sharing the same @tool on one APIRuntime can both register it without ToolRuntimeError.",
            c3,
            bug_specific=True,
        )

        # ------------------------------------------------------------------
        def c4():
            rt = new_runtime()
            reg = rt.tools if rt is not None else ToolRegistry()
            parent = make_agent([lookup_price], name="parent", runtime=rt)
            child = subagent(parent, tools=[lookup_price], name="sub-agent")
            with ExitStack() as outer:
                parent._register_tools_for_run(reg, outer)
                with ExitStack() as inner:
                    child._register_tools_for_run(reg, inner)
                    during = reg_names(reg)
                after = reg_names(reg)
            n = during.count("lookup_price")
            ok = n == 1 and "lookup_price" in after
            return ok, "subagent shared runtime: copies={} survives={}".format(
                n, "lookup_price" in after
            )

        run_check(
            "c4",
            "A parent Agent and its same-thread subagent sharing the same @tool on one APIRuntime can both register it without ToolRuntimeError.",
            c4,
            bug_specific=True,
        )

        # ------------------------------------------------------------------
        def c5():
            reg = ToolRegistry()
            agent_a = make_agent([collide_a])
            agent_b = make_agent([extra_only, collide_b])
            err = None
            with ExitStack() as outer:
                agent_a._register_tools_for_run(reg, outer)
                before = sorted(reg_names(reg))
                try:
                    with ExitStack() as inner:
                        agent_b._register_tools_for_run(reg, inner)
                except ToolRuntimeError as exc:
                    err = str(exc)
                after = sorted(reg_names(reg))
            refused = err is not None and "already registered" in err.lower()
            rolled = after == before and "extra_only" not in after
            return refused and rolled, "refused={} rolled_back={}".format(refused, rolled)

        run_check(
            "c5",
            "Two distinct @tool declarations colliding on the same runtime name still raise ToolRuntimeError and roll back the registrations newly added by the failing run.",
            c5,
            bug_specific=False,
        )

        # ------------------------------------------------------------------
        def c6():
            reg = ToolRegistry()
            agent = make_agent([lookup_price])
            with ExitStack() as outer:
                agent._register_tools_for_run(reg, outer)
                spec = spec_for(reg, "lookup_price")
                if spec is None:
                    return False, "spec missing"
                spec.prompt_visible_runtime_name = False
                with ExitStack() as inner:
                    agent._register_tools_for_run(reg, inner)
                    during = bool(spec_for(reg, "lookup_price").prompt_visible_runtime_name)
                after = bool(spec_for(reg, "lookup_price").prompt_visible_runtime_name)
            return (during and not after), "visible_in_run={} restored_after={}".format(
                during, after
            )

        run_check(
            "c6",
            "A reused pre-registered tool is prompt-visible (prompt_visible_runtime_name) during the run and its previous visibility is restored when the run scope exits.",
            c6,
            bug_specific=True,
        )

        # ------------------------------------------------------------------
        def c7():
            reg = ToolRegistry()
            agent = make_agent([lookup_price])
            with ExitStack() as outer:
                agent._register_tools_for_run(reg, outer)
                with ExitStack() as inner:
                    agent._register_tools_for_run(reg, inner)
                ret = "lookup_price" in reg_names(reg)
            reg2 = ToolRegistry()
            with ExitStack() as outer2:
                agent._register_tools_for_run(reg2, outer2)
                try:
                    with ExitStack() as inner2:
                        agent._register_tools_for_run(reg2, inner2)
                        raise RuntimeError("boom")
                except RuntimeError:
                    pass
                unwind = "lookup_price" in reg_names(reg2)
            return ret and unwind, "outer_survives_return={} outer_survives_unwind={}".format(
                ret, unwind
            )

        run_check(
            "c7",
            "An outer registration of the shared @tool survives both the ordinary return and the failure/unwind of a nested run, and is not unregistered by the nested run.",
            c7,
            bug_specific=True,
        )

        # ------------------------------------------------------------------
        def c8():
            rt = new_runtime()
            reg = rt.tools if rt is not None else ToolRegistry()
            child = make_agent([lookup_price], name="child-agent", runtime=rt)
            parent = make_agent(
                [lookup_price], handoffs=[Handoff(target=child)], name="parent", runtime=rt
            )
            solo = ToolRegistry()
            solo_agent = make_agent([lookup_price], name="solo")
            with ExitStack() as s1:
                solo_agent._register_tools_for_run(solo, s1)
            solo_spec = spec_for(solo, "lookup_price")
            with ExitStack() as outer:
                parent._register_tools_for_run(reg, outer)
                with ExitStack() as inner:
                    child._register_tools_for_run(reg, inner)
                specs = [s for s in reg_all(reg) if str(getattr(s, "name", "")).strip() == "lookup_price"]
                shared_spec = specs[0] if specs else None
                same = False
                if solo_spec is not None and shared_spec is not None:
                    same = inspect.unwrap(getattr(solo_spec, "handler", None)) is inspect.unwrap(
                        getattr(shared_spec, "handler", None)
                    )
                effects = call_handler(shared_spec) if shared_spec is not None else -1
            ok = len(specs) == 1 and same and effects == 1
            return ok, "copies={} same_binding={} exec_per_call={}".format(
                len(specs), same, effects
            )

        run_check(
            "c8",
            "The shared @tool is registered exactly once on the shared runtime with a single handler binding, so it is neither duplicated nor executed twice.",
            c8,
            bug_specific=True,
        )

        # ------------------------------------------------------------------
        def c9():
            reg = ToolRegistry()
            agent = make_agent([lookup_price])
            service = getattr(reg, "exposure_service", None)
            with ExitStack() as outer:
                n1, p1 = agent._register_tools_for_run(reg, outer)
                with ExitStack() as inner:
                    n2, p2 = agent._register_tools_for_run(reg, inner)
                    during_alive = True
                    for pid in p1:
                        try:
                            service.profile(pid)
                        except BaseException:  # noqa: BLE001
                            during_alive = False
                alive = True
                for pid in p1:
                    try:
                        service.profile(pid)
                    except BaseException:  # noqa: BLE001
                        alive = False
                dup = sorted(set(p1) & set(p2))
            ok = (not dup) and during_alive and alive
            return ok, "profiles={} reuse_new={} alive_in_run={} alive_after={}".format(
                len(p1), len(p2), during_alive, alive
            )

        run_check(
            "c9",
            "The exposure/risk profile state of the shared @tool survives the nested run and identical pre-existing profiles are not re-added as new.",
            c9,
            bug_specific=True,
        )

        # ------------------------------------------------------------------
        def c10():
            rt = new_runtime()
            reg = rt.tools if rt is not None else ToolRegistry()
            agent_a = make_agent([lookup_price], name="pre-agent", runtime=rt)
            agent_b = make_agent([lookup_price], name="late-agent", runtime=rt)
            with ExitStack() as outer:
                n1, _ = agent_a._register_tools_for_run(reg, outer)
                with ExitStack() as inner:
                    n2, _ = agent_b._register_tools_for_run(reg, inner)
                    during = reg_names(reg)
                after = reg_names(reg)
            n = during.count("lookup_price")
            ok = (
                "lookup_price" in list(n1)
                and "lookup_price" not in list(n2)
                and n == 1
                and "lookup_price" in after
            )
            return ok, "pre_reg={} reuse_new={} copies={} survives={}".format(
                list(n1), list(n2), n, "lookup_price" in after
            )

        run_check(
            "c10",
            "A @tool already registered on APIRuntime.tools is reused by a later Agent instead of being re-registered or unregistered.",
            c10,
            bug_specific=True,
        )

        # ------------------------------------------------------------------
        def c11():
            from openminion.modules.tool import framework as fw
            from openminion.modules.tool.framework import build_registrar

            agent = make_agent([lookup_price])
            families = []
            for builder in getattr(agent, "_tool_family_builders", None) or []:
                try:
                    fam = builder()
                except BaseException:  # noqa: BLE001
                    fam = None
                if fam is not None:
                    families.append(fam)
            for attr in ("family_spec", "family", "tool_family"):
                fam = getattr(lookup_price, attr, None)
                if fam is None:
                    continue
                if callable(fam):
                    try:
                        fam = fam()
                    except BaseException:  # noqa: BLE001
                        fam = None
                if fam is not None:
                    families.append(fam)
            if not families:
                for nm in dir(fw):
                    if "family" in nm.lower() and "build" in nm.lower():
                        fn = getattr(fw, nm)
                        if callable(fn):
                            try:
                                cand = fn(lookup_price)
                            except BaseException:  # noqa: BLE001
                                cand = None
                            if cand is not None:
                                families.append(cand)
            if not families:
                return False, "no ToolFamilySpec discoverable"
            reg = ToolRegistry()
            applied = False
            errs = []
            for fam in families:
                try:
                    registrar = build_registrar(fam)
                except BaseException as exc:  # noqa: BLE001
                    errs.append("build:" + type(exc).__name__)
                    continue
                for meth in dir(registrar):
                    if meth.startswith("_"):
                        continue
                    fn = getattr(registrar, meth)
                    if not callable(fn):
                        continue
                    try:
                        fn(reg)
                    except BaseException as exc:  # noqa: BLE001
                        errs.append(meth + ":" + type(exc).__name__)
                        continue
                    if "lookup_price" in reg_names(reg):
                        applied = True
                        break
                if applied:
                    break
                try:
                    registrar(reg)
                except BaseException as exc:  # noqa: BLE001
                    errs.append("call:" + type(exc).__name__)
                if "lookup_price" in reg_names(reg):
                    applied = True
                    break
            if not applied:
                return False, "registrar unusable: " + ",".join(errs[:2])
            with ExitStack() as scope:
                try:
                    n2, _ = agent._register_tools_for_run(reg, scope)
                except BaseException as exc:  # noqa: BLE001
                    return False, "reuse raised " + type(exc).__name__
            ok = "lookup_price" not in list(n2) and "lookup_price" in reg_names(reg)
            return ok, "pre_registered_reused={} survives={}".format(
                "lookup_price" not in list(n2), "lookup_price" in reg_names(reg)
            )

        run_check(
            "c11",
            "A @tool pre-registered on a registry via build_registrar is reused by Agent._register_tools_for_run instead of raising ToolRuntimeError.",
            c11,
            bug_specific=True,
        )


if __name__ == "__main__":
    main()
    print("DONE", flush=True)
