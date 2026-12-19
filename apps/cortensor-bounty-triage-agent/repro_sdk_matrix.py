"""Offline SDK comparisons. No provider, network, or persistent config required."""
import json
import platform
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from openminion import Agent, Handoff, OpenMinionConfig
from openminion.api.handoff import build_delegate_tool
from openminion.base.config import build_runtime_config
from openminion.base.config.io import load_config, save_config
from openminion.modules.context.knowledge.config import resolve_knowledge_graphs_config
from openminion.modules.context.knowledge.errors import UnsupportedCapabilityError
from openminion.modules.tool.base import ToolExecutionContext
from openminion.modules.tool.runtime.registry_toolspec import execute_tool_spec_call
from openminion.services.cron import compute_next_due

import repro_output_shape
import repro_tool_registry


def compare(number, expected, observed):
    status = "MATCH" if observed == expected else "DIFF"
    print(f"#{number} {status} expected={expected} observed={observed}")


def handoff():
    class Reply:
        def __init__(self, state):
            self.state = state

        def run_turn(self, **kwargs):
            return {"body": "result", "run_id": "r1", "run_state": self.state}

    for state in ("completed", "failed"):
        target = Agent(name="reviewer", runtime=Reply(state))
        result = execute_tool_spec_call(
            tool=build_delegate_tool(Handoff(target=target)),
            arguments={"message": "Review issue 541"},
            context=ToolExecutionContext(channel="console", target="local"),
        )
        flags = (result.ok, result.verified)
        if state == "completed":
            assert flags == (True, True)
        print(state, "delegate (ok, verified)")
        compare(1235, (state == "completed",) * 2, flags)


def config(**fields):
    return {"runtime": {}, "agents": {"default": {"name": "Reviewer"}}, **fields}


def vector():
    def values(cfg):
        assert cfg.agents["default"].name == "Reviewer"
        v = cfg.vector
        return v.enabled, v.search_k, v.sync_batch_size

    cfg = OpenMinionConfig.from_dict(config(vector=dict(enabled=True, search_k=17, sync_batch_size=8)))
    expected = values(cfg)
    assert expected == (True, 17, 8)
    for mode in (False, True):
        print("vector (enabled, search_k, sync_batch_size), persistence =", mode)
        compare(1236, expected, values(OpenMinionConfig.from_dict(cfg.to_dict(persistence=mode))))
    with TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "config.json")
        save_config(cfg, config_path=path)
        print("vector save/load")
        compare(1236, expected, values(load_config(config_path=path)))


def source(**options):
    return config(knowledge_graphs={"second_brain": {"providers": {"issues": options}}})


def provider(cfg):
    return resolve_knowledge_graphs_config(cfg).second_brain.providers["issues"]


def runtime_edit():
    key = "tool_schema_shortlisting_enabled"
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "agents.json"
        for before, remove_duplicate in ((True, False), (True, True), (False, False)):
            data = config()
            data["runtime"] = {key: before, "session_context_token_budget": 3000}
            cfg = OpenMinionConfig.from_dict(data)
            save_config(cfg, config_path=str(path))
            saved = json.loads(path.read_text(encoding="utf-8"))
            assert saved["runtime"][key] is before
            saved["runtime"][key] = not before
            saved["runtime"]["session_context_token_budget"] = 4000
            mirror = saved.get("system", {}).get("runtime", {})
            if remove_duplicate:
                mirror.pop(key, None)
            path.write_text(json.dumps(saved), encoding="utf-8")
            loaded = load_config(config_path=str(path))
            effective = build_runtime_config(loaded, agent_id="default")
            assert loaded.runtime.session_context_token_budget == 4000
            observed = effective.runtime.tool_schema_shortlisting_enabled
            assert loaded.runtime.tool_schema_shortlisting_enabled is observed
            if remove_duplicate or not before:
                assert observed is not before
            print("shortlisting initial", before, "system.runtime copy", mirror.get(key))
            compare(1260, not before, observed)


def isolation():
    original = source(retrieval={"max_results": 5})
    a, b = (OpenMinionConfig.from_dict(original) for _ in range(2))

    def limits():
        return tuple(provider(c).retrieval.max_results for c in (a, b))

    assert limits() == (5, 5)
    snapshot = a.to_dict()
    snapshot["agents"]["default"]["name"] = "Other"
    assert a.agents["default"].name == "Reviewer"
    for payload, limit in ((snapshot, 17), (original, 21)):
        payload["knowledge_graphs"]["second_brain"]["providers"]["issues"]["retrieval"]["max_results"] = limit
        print("max_results after external edit to", limit)
        compare(1237, (5, 5), limits())


def booleans():
    def read(value):
        cfg = source(enabled=value, retrieval=dict(include_paths=value, include_explanations=value))
        p = provider(OpenMinionConfig.from_dict(cfg))
        return p.enabled, p.retrieval.include_paths, p.retrieval.include_explanations

    for flag in (True, False):
        assert read(flag) == (flag,) * 3
    for value in ("false", "0"):
        print("enabled, include_paths, include_explanations for", repr(value))
        compare(1238, (False,) * 3, read(value))

    provider(OpenMinionConfig.from_dict(source(refresh={"watch": False})))
    try:
        provider(OpenMinionConfig.from_dict(source(refresh={"watch": "false"})))
    except UnsupportedCapabilityError:
        print("#1238 DIFF watch='false' triggered unsupported refresh")
    else:
        print("#1238 watch='false' accepted")


HOUR = datetime(2026, 12, 17, 10, tzinfo=timezone.utc)


def due(after, expr, **options):
    return compute_next_due(schedule=dict(kind="cron", expr=expr, **options),
                            after=after, job_id="triage")


def stagger():
    start = HOUR - timedelta(seconds=1)
    hourly = "0 * * * *"
    assert due(start, hourly, tz="UTC", stagger_ms=0) == HOUR
    first = due(start, hourly, tz="UTC")
    print("hourly due recalculated one second before the pending run")
    compare(1239, first, due(first - timedelta(seconds=1), hourly, tz="UTC"))
    for ms in (0, 180000):
        t = HOUR
        gaps = []
        for _ in range(3):
            nxt = due(t, "* * * * *", tz="UTC", stagger_ms=ms)
            gaps.append((nxt - t).total_seconds())
            t = nxt
        if not ms:
            assert gaps == [60] * 3
        else:
            print("steady minute schedule gaps in seconds")
            compare(1239, [60, 60], gaps[1:])


def local_time():
    if sys.platform == "win32":
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SYSTEM\CurrentControlSet\Control\TimeZoneInformation") as key:
            zone = winreg.QueryValueEx(key, "TimeZoneKeyName")[0]
        if zone == "China Standard Time":
            start = HOUR.replace(hour=0)
            expr = "30 9 * * *"
            expected = due(start, expr, tz="Asia/Shanghai")
            assert expected == start.replace(hour=1, minute=30)
            assert due(start, expr, tz="UTC") == start.replace(hour=9, minute=30)
            print("09:30 China Standard Time, UTC instants")
            compare(1240, expected, due(start, expr))
            return
    print("#1240 SKIP requires Windows with China Standard Time")


if __name__ == "__main__":
    from contextlib import chdir

    # Keep SDK artifact databases and session paths out of the checkout.
    with TemporaryDirectory() as workspace, chdir(workspace):
        if not __debug__:
            sys.exit("Run without -O so control assertions are enabled.")
        print(platform.system(), platform.python_version())
        print("#1218 single report")
        repro_output_shape.main()
        repro_tool_registry.check_app()
        repro_tool_registry.check_page()
        repro_tool_registry.check_records()
        handoff()
        vector()
        isolation()
        booleans()
        stagger()
        local_time()
        runtime_edit()
