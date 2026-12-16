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
import os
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
        ok, observed = False, "{}: {}".format(type(exc).__name__, exc)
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
        runtime_note = "runtime unavailable"
        try:
            from openminion.api import APIRuntime

            runtime_note = "APIRuntime.from_config_path ok"
        except BaseException as exc:  # noqa: BLE001
            APIRuntime = None
            runtime_note = "runtime unavailable: {}: {}".format(type(exc).__name__, exc)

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
            return bool(markers), "openminion=={} markers={} {}".format(
                ver, len(markers), runtime_note
            )

        run_check(
            "c1",
            "The installed openminion release contains the shared-runtime tool-reuse fix and its version is recorded.",
            c1,
            bug_specific=True,
        )

        # ------------------------------------------------------------------
        def c2():
            reg = ToolRegistry()
            agent = make_agent([lookup_price])
            with ExitStack() as outer:
                n1, p1 = agent._register_tools_for_run(reg, outer)
                with ExitStack() as inner:
                    n2, p2 = agent._register_tools_for_run(reg, inner)
                    during = reg_names(reg)
                after = reg_names(reg)
            ok = (
                "lookup_price" in list(n1)
                and "lookup_price" not in list(n2)
                and "lookup_price" in during
                and "lookup_price" in after
            )
            return ok, "first={} reuse_new={} during={} after={}".format(
                list(n1), list(n2), during, after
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
                [lookup_price],
                handoffs=[Handoff(target=child)],
                name="parent-agent",
                runtime=rt,
            )
            with ExitStack() as outer:
                parent._register_tools_for_run(reg, outer)
                with ExitStack() as inner:
                    child._register_tools_for_run(reg, inner)
                    during = reg_names(reg)
                after = reg_names(reg)
            n = [x for x in during if x == "lookup_price"]
            ok = n and len(n) == 1 and "lookup_price" in after
            return ok, "handoff child shared runtime; lookup_price_entries={} after={}".format(
                len(n), "lookup_price" in after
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
            parent = make_agent([lookup_price], name="parent-agent", runtime=rt)
            child = subagent(parent, tools=[lookup_price], name="sub-agent")
            with ExitStack() as outer:
                parent._register_tools_for_run(reg, outer)
                with ExitStack() as inner:
                    child._register_tools_for_run(reg, inner)
                    during = reg_names(reg)
                after = reg_names(reg)
            n = [x for x in during if x == "lookup_price"]
            ok = n and len(n) == 1 and "lookup_price" in after
            return ok, "subagent shared runtime; lookup_price_entries={} after={}".format(
                len(n), "lookup_price" in after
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
            rolled_back = after == before and "extra_only" not in after
            return refused and rolled_back, "raised={!r} rolled_back={}".format(
                err, rolled_back
            )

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
                    return False, "lookup_price spec not found"
                spec.prompt_visible_runtime_name = False
                with ExitStack() as inner:
                    agent._register_tools_for_run(reg, inner)
                    during = bool(spec_for(reg, "lookup_price").prompt_visible_runtime_name)
                after = bool(spec_for(reg, "lookup_price").prompt_visible_runtime_name)
            return during and not after, "visible_during_run={} restored_after_unwind={}".format(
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
                after_return = "lookup_price" in reg_names(reg)
            reg2 = ToolRegistry()
            with ExitStack() as outer2:
                agent._register_tools_for_run(reg2, outer2)
                try:
                    with ExitStack() as inner2:
                        agent._register_tools_for_run(reg2, inner2)
                        raise RuntimeError("boom")
                except RuntimeError:
                    pass
                after_unwind = "lookup_price" in reg_names(reg2)
            return after_return and after_unwind, "survives_return={} survives_unwind={}".format(
                after_return, after_unwind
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
                [lookup_price],
                handoffs=[Handoff(target=child)],
                name="parent-agent",
                runtime=rt,
            )
            with ExitStack() as outer:
                parent._register_tools_for_run(reg, outer)
                with ExitStack() as inner:
                    child._register_tools_for_run(reg, inner)
                specs = [
                    s
                    for s in reg_all(reg)
                    if str(getattr(s, "name", "")).strip() == "lookup_price"
                ]
                handler = inspect.unwrap(getattr(specs[0], "handler", None)) if specs else None
                before = len(exec_log)
                if handler is not None:
                    handler("BTC")
                delta = len(exec_log) - before
                same = handler is inspect.unwrap(lookup_price)
            ok = len(specs) == 1 and same and delta == 1
            return ok, "specs={} same_decl={} side_effects_for_one_call={}".format(
                len(specs), same, delta
            )

        run_check(
            "c8",
            "The shared @tool ends up registered exactly once on the shared runtime with a single handler binding, so it is not duplicated or executed twice.",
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
                alive = []
                for pid in p1:
                    try:
                        service.profile(pid)
                        alive.append("ok")
                    except BaseException as exc:  # noqa: BLE001
                        alive.append("missing:{}".format(type(exc).__name__))
                dup = sorted(set(p1) & set(p2))
                all_alive = bool(alive) and all(a == "ok" for a in alive)
            ok = (not dup) and (not p1 or all_alive)
            return ok, "profiles_first={} profiles_reuse={} alive={} dup={}".format(
                list(p1), list(p2), alive, dup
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
                n1, p1 = agent_a._register_tools_for_run(reg, outer)
                with ExitStack() as inner:
                    n2, p2 = agent_b._register_tools_for_run(reg, inner)
                    during = reg_names(reg)
                after = reg_names(reg)
            n = [x for x in during if x == "lookup_price"]
            ok = (
                "lookup_price" in list(n1)
                and "lookup_price" not in list(n2)
                and len(n) == 1
                and "lookup_price" in after
            )
            return ok, "pre_registered={} reused_new={} copies={} survives={}".format(
                list(n1), list(n2), len(n), "lookup_price" in after
            )

        run_check(
            "c10",
            "A @tool already registered on APIRuntime.tools is reused by a later Agent instead of being re-registered or unregistered.",
            c10,
            bug_specific=True,
        )

        # ------------------------------------------------------------------
        def c11():
            from openminion.modules.tool.framework import build_registrar

            reg = ToolRegistry()
            agent = make_agent([lookup_price])
            family = None
            for builder in getattr(agent, "_tool_family_builders", None) or []:
                try:
                    cand = builder()
                except BaseException:  # noqa: BLE001
                    cand = None
                if cand is not None and hasattr(cand, "exposure_profiles"):
                    family = cand
                    break
            if family is None:
                return False, "no ToolFamilySpec discoverable from Agent"
            registrar = build_registrar(family)
            applied = False
            errors = []
            for meth in (
                "register",
                "register_into",
                "register_tools",
                "apply",
                "install",
                "add_tools",
            ):
                fn = getattr(registrar, meth, None)
                if callable(fn):
                    try:
                        fn(reg)
                        applied = True
                        break
                    except BaseException as exc:  # noqa: BLE001
                        errors.append("{}:{}".format(meth, type(exc).__name__))
            if not applied:
                try:
                    registrar(reg)
                    applied = True
                except BaseException as exc:  # noqa: BLE001
                    errors.append("call:{}".format(type(exc).__name__))
            if not applied:
                return False, "build_registrar registrar unusable: {}".format(errors)
            names = reg_names(reg)
            with ExitStack() as scope:
                try:
                    n2, p2 = agent._register_tools_for_run(reg, scope)
                except BaseException as exc:  # noqa: BLE001
                    return False, "reuse raised {}: {}".format(type(exc).__name__, exc)
            after = reg_names(reg)
            ok = (
                "lookup_price" in names
                and "lookup_price" not in list(n2)
                and "lookup_price" in after
            )
            return ok, "pre_registered={} reused_new={} survives={}".format(
                names, list(n2), "lookup_price" in after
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
