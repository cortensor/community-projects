"""Repro 1: APIRuntime.submit_turn() rejects omitted session_id and drops target."""

from __future__ import annotations

import tempfile
from pathlib import Path

import openminion
from openminion.api import APIRuntime
from openminion.base.config import AgentProfileConfig, OpenMinionConfig, save_config


def make_echo_runtime(tmp: Path) -> APIRuntime:
    cfg = OpenMinionConfig()
    cfg.agents["default"] = AgentProfileConfig(
        name="default",
        provider="echo",
        default_channel="console",
    )
    cfg.default_agent = "default"
    cfg.storage.path = str(tmp / "state.db")
    cfg_path = tmp / "agents.json"
    save_config(cfg, str(cfg_path))
    return APIRuntime.from_config_path(
        str(cfg_path),
        home_root=tmp / "home",
        data_root=tmp / "data",
    )


def main() -> None:
    print(f"openminion={openminion.__version__}")
    with tempfile.TemporaryDirectory() as td:
        rt = make_echo_runtime(Path(td))
        try:
            # 1a: run_turn() accepts omitted session_id, submit_turn() raises ValueError
            run_res = rt.run_turn(payload={"message": "hello", "target": "custom-target"})
            print("1a run_turn omitted session_id -> OK, session_id=", bool(run_res.get("session_id")), "target=", run_res.get("target"))

            try:
                handle = rt.submit_turn(payload={"message": "hello"})
                resp = handle.result()
                print("1a submit_turn omitted session_id -> UNEXPECTED OK:", resp.session_id)
            except Exception as exc:
                print(f"1a submit_turn omitted session_id -> RAISED {type(exc).__name__}: {exc}")

            # 1b: submit_turn() drops payload['target'] to 'api-user'
            from openminion.services.runtime.ingress import (
                build_manager_turn_request,
                runtime_turn_request_from_manager_request,
            )

            mgr_req = build_manager_turn_request(
                {"message": "hello", "session_id": "s1", "target": "custom-target"},
                default_agent_id="default",
            )
            rt_req = runtime_turn_request_from_manager_request(runtime=rt, request=mgr_req)
            print("1b submit_turn mapped target ->", repr(rt_req.target), "(expected 'custom-target')")
        finally:
            rt.close()


if __name__ == "__main__":
    main()
