"""Command-line interface for Cortensor Bridge."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from openminion.base.config import AgentProfileConfig, OpenMinionConfig, save_config
from openminion.modules.llm.errors import LLMCtlError
from openminion.modules.llm.providers.cortensor.adapter import CortensorProvider
from openminion.modules.llm.schemas import LLMRequest, Message
from openminion.modules.skill.runtime.parser import build_recipe, parse_markdown

from cortensor_bridge.ledger import CutoverLedger
from cortensor_bridge.simulator import CortensorFaultSimulator
from cortensor_bridge.workbench import (
    build_bridge_runtime,
    collect_diagnostics,
    default_plugin_dir,
    default_skill_path,
    run_delegated_review,
    scoped_plugin_paths,
    submit_cutover_turn,
)


def _load_plugin_module():
    plugin_py = default_plugin_dir() / "cortensor_bridge.py"
    import importlib.util

    spec = importlib.util.spec_from_file_location("cortensor_bridge_plugin", plugin_py)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load plugin module from {plugin_py}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _cmd_doctor(args: argparse.Namespace) -> dict[str, Any]:
    skill_path = default_skill_path()
    skill_text = skill_path.read_text(encoding="utf-8")
    fm, sections, summary, parse_warnings = parse_markdown(skill_text)

    if args.config:
        runtime = build_bridge_runtime(
            args.config,
            home_root=args.home_root,
            data_root=args.data_root,
        )
        try:
            diag = collect_diagnostics(runtime, agent_id=args.agent_id)
            known_tools = [item["name"] for item in runtime.tool_inventory_report(readiness=False)]
        finally:
            runtime.close()
    else:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            cfg = OpenMinionConfig()
            cfg.agents["default"] = AgentProfileConfig(
                name="default",
                provider="echo",
                default_channel="console",
            )
            cfg.default_agent = "default"
            cfg.enabled_plugins = ["cortensor_bridge"]
            cfg.storage.path = str(tmp / "state.db")
            cfg.runtime.process_mode = "single-process"
            cfg.runtime.daemon_auto_start = False
            cfg_path = tmp / "agents.json"
            save_config(cfg, str(cfg_path))
            runtime = build_bridge_runtime(
                cfg_path,
                home_root=tmp / "home",
                data_root=tmp / "data",
            )
            try:
                diag = collect_diagnostics(runtime, agent_id="default")
                known_tools = [
                    item["name"] for item in runtime.tool_inventory_report(readiness=False)
                ]
            finally:
                runtime.close()

    recipe, recipe_warnings = build_recipe(
        front_matter=fm,
        skill_name=str(fm.get("name") or "cortensor-cutover-runbook"),
        risk_class=str(fm.get("risk") or "medium"),
        known_tools=known_tools,
    )
    return {
        "ok": True,
        "plugin_dir": str(default_plugin_dir()),
        "skill_path": str(skill_path),
        "skill_parse_warnings": parse_warnings,
        "skill_recipe_warnings": recipe_warnings,
        "skill_steps": [step.step_id for step in recipe.steps] if recipe else [],
        "skill_summary": summary[:160],
        "skill_sections": sorted(sections.keys()),
        "diagnostics": diag,
    }


def _cmd_probe(args: argparse.Namespace) -> dict[str, Any]:
    mod = _load_plugin_module()
    res = mod.probe_endpoint(
        {
            "base_url": args.base_url,
            "mode": args.mode,
            "model": args.model,
            "api_key_env": args.api_key_env,
            "session_id": args.session_id,
            "timeout_seconds": args.timeout_seconds,
            "send_completion": not args.models_only,
        },
        None,
    )
    if args.fidelity:
        res["fidelity"] = mod.check_tool_fidelity(
            {
                "base_url": args.base_url,
                "model": args.model,
                "api_key_env": args.api_key_env,
                "runs": args.runs,
                "timeout_seconds": args.timeout_seconds,
            },
            None,
        )
    return res


def _cmd_audit(args: argparse.Namespace) -> dict[str, Any]:
    mod = _load_plugin_module()
    return mod.audit_posture({"config_path": args.config}, None)


def _cmd_cutover(args: argparse.Namespace) -> dict[str, Any]:
    ledger = CutoverLedger(args.ledger_db)
    runtime = build_bridge_runtime(
        args.config,
        home_root=args.home_root,
        data_root=args.data_root,
    )
    try:
        outcome = submit_cutover_turn(
            runtime,
            ledger,
            message=args.message,
            session_id=args.session_id,
            idempotency_key=args.idempotency_key,
            approval_decision=args.decision,
            cancel_on_approval=args.cancel_on_approval,
            forced_tools=args.forced_tool or None,
            timeout_seconds=args.timeout_seconds,
        )
        return asdict(outcome)
    finally:
        runtime.close()


def _cmd_delegate(args: argparse.Namespace) -> dict[str, Any]:
    return run_delegated_review(
        args.config,
        target_url=args.target_url,
        audit_config_path=args.audit_config or args.config,
        home_root=args.home_root,
        data_root=args.data_root,
        timeout_seconds=args.timeout_seconds,
        memory_bundle_path=args.memory_bundle,
        session_id=args.session_id,
    )


def _cmd_simulate(args: argparse.Namespace) -> dict[str, Any]:
    mod = _load_plugin_module()
    results: dict[str, Any] = {}

    with CortensorFaultSimulator("urn_pending_recovery") as sim:
        provider = CortensorProvider()
        try:
            req = LLMRequest(
                provider="cortensor",
                model="gpt-oss-20b",
                messages=[Message(role="user", content="health check")],
            )
            resp = provider.complete(
                req,
                {
                    "base_url": sim.router_base_url,
                    "api_mode": "cortensor_completion",
                    "session_id": 1,
                    "result_wait_attempts": 3,
                    "result_wait_interval_seconds": 0.01,
                },
            )
            results["urn_pending_recovery"] = {
                "ok": resp.output_text == "urn-recovered",
                "output_text": resp.output_text,
                "attempts": len(sim.requests),
            }
        finally:
            provider.close()

    with CortensorFaultSimulator("session_failover") as sim:
        provider = CortensorProvider()
        try:
            req = LLMRequest(
                provider="cortensor",
                model="gpt-oss-20b",
                messages=[Message(role="user", content="failover check")],
            )
            resp = provider.complete(
                req,
                {
                    "base_url": sim.router_base_url,
                    "api_mode": "cortensor_completion",
                    "session_ids": [101, 102],
                    "result_wait_attempts": 1,
                    "result_wait_interval_seconds": 0.01,
                },
            )
            results["session_failover"] = {
                "ok": resp.output_text == "served-by-session-102",
                "output_text": resp.output_text,
                "attempts": len(sim.requests),
            }
        finally:
            provider.close()

    with CortensorFaultSimulator("benign_message_envelope") as sim:
        probe = mod.probe_endpoint(
            {"base_url": sim.router_base_url, "mode": "cortensor_completion"},
            None,
        )
        provider = CortensorProvider()
        try:
            req = LLMRequest(
                provider="cortensor",
                model="gpt-oss-20b",
                messages=[Message(role="user", content="ping")],
            )
            try:
                provider.complete(
                    req,
                    {
                        "base_url": sim.router_base_url,
                        "api_mode": "cortensor_completion",
                        "session_id": 1,
                        "result_wait_attempts": 1,
                        "empty_result_max_attempts": 1,
                    },
                )
                caught = None
            except LLMCtlError as exc:
                caught = f"{exc.code}: {exc.message}"
            results["benign_message_envelope"] = {
                "probe_findings": probe["findings"],
                "upstream_bug_detected": caught is not None,
                "error": caught,
            }
        finally:
            provider.close()

    with CortensorFaultSimulator("sse_non_streaming") as sim:
        probe = mod.probe_endpoint(
            {"base_url": sim.openai_base_url, "mode": "openai_chat"},
            None,
        )
        results["sse_non_streaming"] = {
            "probe_findings": probe["findings"],
            "detected": "sse_envelope_on_non_streaming_response" in probe["findings"],
        }

    if args.serve_seconds > 0:
        with CortensorFaultSimulator("healthy_portal") as sim:
            results["live_demo_url"] = sim.openai_base_url
            time.sleep(args.serve_seconds)

    return {"ok": True, "scenarios": results}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cortensor-bridge",
        description="OpenMinion plugin and streamed cutover workbench for Cortensor.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_doc = sub.add_parser("doctor", help="Verify plugin discovery, readiness, and SKILL.md.")
    p_doc.add_argument("--config", default=None)
    p_doc.add_argument("--home-root", default=None)
    p_doc.add_argument("--data-root", default=None)
    p_doc.add_argument("--agent-id", default="default")
    p_doc.add_argument("--json", action="store_true")

    p_probe = sub.add_parser("probe", help="Probe a Portal, Router, or OpenAI-compatible URL.")
    p_probe.add_argument("base_url")
    p_probe.add_argument("--mode", choices=["auto", "openai_chat", "cortensor_completion"], default="auto")
    p_probe.add_argument("--model", default="gpt-oss-20b")
    p_probe.add_argument("--api-key-env", default=None)
    p_probe.add_argument("--session-id", type=int, default=1)
    p_probe.add_argument("--timeout-seconds", type=float, default=15.0)
    p_probe.add_argument("--models-only", action="store_true")
    p_probe.add_argument("--fidelity", action="store_true")
    p_probe.add_argument("--runs", type=int, default=3)
    p_probe.add_argument("--json", action="store_true")

    p_audit = sub.add_parser("audit", help="Audit an OpenMinion agents.json file.")
    p_audit.add_argument("--config", required=True)
    p_audit.add_argument("--json", action="store_true")

    p_cut = sub.add_parser("cutover", help="Run a streamed APIRuntime.submit_turn() cutover turn.")
    p_cut.add_argument("--config", required=True)
    p_cut.add_argument("--message", required=True)
    p_cut.add_argument("--session-id", required=True)
    p_cut.add_argument("--idempotency-key", default=None)
    p_cut.add_argument("--decision", choices=["allow_once", "deny"], default="allow_once")
    p_cut.add_argument("--cancel-on-approval", action="store_true")
    p_cut.add_argument("--forced-tool", action="append", default=[])
    p_cut.add_argument("--timeout-seconds", type=float, default=120.0)
    p_cut.add_argument("--ledger-db", default="cortensor_bridge_ledger.db")
    p_cut.add_argument("--home-root", default=None)
    p_cut.add_argument("--data-root", default=None)
    p_cut.add_argument("--json", action="store_true")

    p_del = sub.add_parser("delegate", help="Run Coordinator + Diagnostics Specialist subagent review.")
    p_del.add_argument("--config", required=True)
    p_del.add_argument("--target-url", required=True)
    p_del.add_argument("--audit-config", default=None)
    p_del.add_argument("--session-id", default=None)
    p_del.add_argument("--memory-bundle", default=None)
    p_del.add_argument("--timeout-seconds", type=int, default=90)
    p_del.add_argument("--home-root", default=None)
    p_del.add_argument("--data-root", default=None)
    p_del.add_argument("--json", action="store_true")

    p_sim = sub.add_parser("simulate", help="Run zero-key Cortensor Router/Portal fault simulations.")
    p_sim.add_argument("--serve-seconds", type=float, default=0.0)
    p_sim.add_argument("--json", action="store_true")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handlers = {
        "doctor": _cmd_doctor,
        "probe": _cmd_probe,
        "audit": _cmd_audit,
        "cutover": _cmd_cutover,
        "delegate": _cmd_delegate,
        "simulate": _cmd_simulate,
    }
    with scoped_plugin_paths(None):
        output = handlers[args.command](args)
    print(json.dumps(output, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
