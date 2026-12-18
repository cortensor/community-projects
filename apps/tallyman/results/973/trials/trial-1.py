"""Release-acceptance probe for openminion issue #973.

Verifies that a parent Agent and a same-thread Handoff target / subagent that
share the same @openminion.tool declaration on one APIRuntime reuse the
existing ToolSpec instead of raising ToolRuntimeError("Tool already registered"),
while distinct tools colliding on one runtime name are still refused and rolled
back, and visibility / risk-profile / outer-registration state survives both
ordinary return and failure-unwind.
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

    def _lookup_price(symbol: str) -> str:
        """Look up token price."""
        exec_log.append(symbol)
        return "{}:100".format(symbol)

    lookup_price = tool(_lookup_price)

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

        runtime = None
        runtime_note = "no runtime"
        try:
            from openminion.api import APIRuntime

            runtime = APIRuntime.from_config_path(cfg)
            runtime_note = "APIRuntime.from_config_path ok"
        except BaseException as exc:  # noqa: BLE001
            runtime_note = "runtime unavailable: {}: {}".format(type(exc).__name__, exc)

        def make_agent(tools, handoffs=None, name=None):
            kwargs = {"tools": list(tools)}
            if name:
                kwargs["name"] = name
            if runtime is not None:
                kwargs["runtime"] = runtime
            if handoffs:
                kwargs["handoffs"] = list(handoffs)
            return Agent(**kwargs)

        def fresh_registry():
            return ToolRegistry()

        def shared_registry():
            if runtime is not None:
                candidate = getattr(runtime, "tools", None)
                if hasattr(candidate, "list") and hasattr(candidate, "add"):
                    return candidate
            return fresh_registry()

        def reg_all(reg):
            items = reg.list()
            if isinstance(items, dict):
                return list(items.values())
            return list(items)

        def reg_names(reg):
            return [str(getattr(s, "name", s)).strip() for s in reg_all(reg)]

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
            return bool(markers), "installed openminion=={} at {}; reuse markers={}; {}".format(
                ver,
                os.path.dirname(inspect.getfile(Agent)),
                markers,
                runtime_note,
            )

        run_check(
            "c1",
            "The installed openminion release contains the shared-runtime tool-reuse fix in Agent._register_tools_for_run, and its version is recorded.",
            c1,
            bug_specific=True,
        )

        # ------------------------------------------------------------------
        def c2():
            reg = fresh_registry()
            agent = make_agent([lookup_price])
            with ExitStack() as outer:
                n1, p1 = agent._register_tools_for_run(reg, outer)
                with ExitStack() as inner:
                    n2, p2 = agent._register_tools_for_run(reg, inner)
                    during = reg_names(reg)
                after = reg_names(reg)
            reused = "lookup_price" not in list(n2)
            ok = bool(n1) and reused and "lookup_price" in during and "lookup_price" in after
            return ok, "first_added={} reuse_added={} reuse_new_profiles={} during={} after={}".format(
                list(n1), list(n2), list(p2), during, after
            )

        run_check(
            "c2",
            "Re-entering Agent._register_tools_for_run with the same @tool declaration reuses the existing ToolSpec instead of raising ToolRuntimeError and does not report it as newly added.",
            c2,
            bug_specific=True,
        )

        # ------------------------------------------------------------------
        def c3():
            reg = shared_registry()
            child = make_agent([lookup_price], name="child-agent")
            parent = make_agent(
                [lookup_price], handoffs=[Handoff(target=child)], name="parent-agent"
            )
            with ExitStack() as outer:
                parent._register_tools_for_run(reg, outer)
                with ExitStack() as inner:
                    child._register_tools_for_run(reg, inner)
                    during = reg_names(reg)
                after = reg_names(reg)
            ok = "lookup_price" in during and "lookup_price" in after
            return ok, "parent+handoff child shared one runtime; during={} after={}".format(
                during, after
            )

        run_check(
            "c3",
            "A parent Agent and its same-thread Handoff target that share the same @tool on one APIRuntime can both register it without ToolRuntimeError.",
            c3,
            bug_specific=True,
        )

        # ------------------------------------------------------------------
        def c4():
            reg = shared_registry()
            parent = make_agent([lookup_price], name="parent-agent")
            child = subagent(parent, tools=[lookup_price], name="sub-agent")
            with ExitStack() as outer:
                parent._register_tools_for_run(reg, outer)
                with ExitStack() as inner:
                    child._register_tools_for_run(reg, inner)
                    during = reg_names(reg)
                after = reg_names(reg)
            ok = "lookup_price" in during and "lookup_price" in after
            return ok, "parent+subagent shared one runtime; during={} after={}".format(
                during, after
            )

        run_check(
            "c4",
            "A parent Agent and its same-thread subagent that share the same @tool on one APIRuntime can both register it without ToolRuntimeError.",
            c4,
            bug_specific=True,
        )

        # ------------------------------------------------------------------
        def c5():
            reg = fresh_registry()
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
            return refused and rolled_back, "raised={!r} before={} after={}".format(
                err, before, after
            )

        run_check(
            "c5",
            "Two distinct @tool declarations colliding on the same runtime name still raise ToolRuntimeError and roll back the registrations newly added by the failing run.",
            c5,
            bug_specific=False,
        )

        # ------------------------------------------------------------------
        def c6():
            reg = fresh_registry()
            agent = make_agent([lookup_price])
            with ExitStack() as outer:
                agent._register_tools_for_run(reg, outer)
                items = reg.list()
                spec = items.get("lookup_price") if isinstance(items, dict) else None
                if spec is None:
                    for s in reg_all(reg):
                        if str(getattr(s, "name", "")).strip() == "lookup_price":
                            spec = s
                if spec is None:
                    return False, "lookup_price spec not found in registry"
                spec.prompt_visible_runtime_name = False
                with ExitStack() as inner:
                    agent._register_tools_for_run(reg, inner)
                    during = bool(
                        reg.list()["lookup_price"].prompt_visible_runtime_name
                        if isinstance(reg.list(), dict)
                        else getattr(reg_all(reg)[0], "prompt_visible_runtime_name", False)
                    )
                after = bool(
                    reg.list()["lookup_price"].prompt_visible_runtime_name
                    if isinstance(reg.list(), dict)
                    else getattr(reg_all(reg)[0], "prompt_visible_runtime_name", False)
                )
            return during is True and after is False, "prompt_visible_runtime_name during_run={} after_unwind={}".format(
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
            reg = fresh_registry()
            agent = make_agent([lookup_price])
            with ExitStack() as outer:
                agent._register_tools_for_run(reg, outer)
                with ExitStack() as inner:
                    agent._register_tools_for_run(reg, inner)
                after_return = "lookup_price" in reg_names(reg)
            reg2 = fresh_registry()
            with ExitStack() as outer2:
                agent._register_tools_for_run(reg2, outer2)
                try:
                    with ExitStack() as inner2:
                        agent._register_tools_for_run(reg2, inner2)
                        raise RuntimeError("boom")
                except RuntimeError:
                    pass
                after_unwind = "lookup_price" in reg_names(reg2)
            return after_return and after_unwind, "survives_ordinary_return={} survives_failure_unwind={}".format(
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
            reg = fresh_registry()
            child = make_agent([lookup_price], name="child-agent")
            parent = make_agent(
                [lookup_price], handoffs=[Handoff(target=child)], name="parent-agent"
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
                handlers = {
                    id(inspect.unwrap(getattr(s, "handler", None))) for s in specs
                }
                same_binding = False
                if specs:
                    same_binding = inspect.unwrap(getattr(specs[0], "handler", None)) is _lookup_price
                before = len(exec_log)
                executed = None
                if specs:
                    handler = inspect.unwrap(getattr(specs[0], "handler", None))
                    try:
                        handler("BTC")
                        executed = 1
                    except TypeError:
                        handler(symbol="BTC")
                        executed = 1
                    except BaseException:  # noqa: BLE001
                        executed = None
                delta = len(exec_log) - before
            ok = len(specs) == 1 and len(handlers) == 1 and same_binding and delta == 1
            return ok, "specs_named_lookup_price={} distinct_handlers={} same_declaration={} executions_for_one_call={}".format(
                len(specs), len(handlers), same_binding, delta
            )

        run_check(
            "c8",
            "The shared @tool ends up registered exactly once on the shared runtime with a single handler binding, so it is not duplicated or executed twice.",
            c8,
            bug_specific=True,
        )

        # ------------------------------------------------------------------
        def c9():
            reg = fresh_registry()
            agent = make_agent([lookup_price])
            with ExitStack() as outer:
                n1, p1 = agent._register_tools_for_run(reg, outer)
                with ExitStack() as inner:
                    n2, p2 = agent._register_tools_for_run(reg, inner)
                service = getattr(reg, "exposure_service", None)
                alive = []
                for pid in p1:
                    try:
                        service.profile(pid)
                        alive.append(pid)
                    except BaseException as exc:  # noqa: BLE001
                        alive.append("missing:{}:{}".format(pid, exc))
                dup = sorted(set(p1) & set(p2))
            all_alive = bool(p1) and all(not a.startswith("missing") for a in alive)
            return all_alive and not dup, "profiles_first={} profiles_reuse={} still_resolvable={} duplicated={}".format(
                list(p1), list(p2), alive, dup
            )

        run_check(
            "c9",
            "The exposure/risk profile state of the shared @tool survives the nested run and identical pre-existing profiles are not re-added as new.",
            c9,
            bug_specific=True,
        )


if __name__ == "__main__":
    main()
    print("DONE", flush=True)
