"""Run live $0 model verification across Cortensor Portal, Gemini, Gemma 4, and Groq using OpenMinion 0.1.27."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx
from openminion.base.config import (
    ActionPolicyMatchConfig,
    ActionPolicyRuleConfig,
    load_config,
    save_config,
)
from openminion.modules.llm.providers.cortensor.adapter import CortensorProvider
from openminion.modules.llm.schemas import LLMRequest, Message

from cortensor_bridge.ledger import CutoverLedger
from cortensor_bridge.workbench import (
    build_bridge_runtime,
    default_plugin_dir,
    scoped_plugin_paths,
    submit_cutover_turn,
)


def _load_plugin_module():
    plugin_py = default_plugin_dir() / "cortensor_bridge.py"
    spec = importlib.util.spec_from_file_location("cortensor_bridge_live", plugin_py)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load {plugin_py}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _setup_agent_config(
    *,
    home: Path,
    provider: str,
    model: str,
    timeout_seconds: int = 120,
    enable_plugin: bool = True,
    api_key_env_override: str | None = None,
) -> tuple[Path, Path]:
    data = home / ".openminion"
    home.mkdir(parents=True, exist_ok=True)
    om_exe = str(Path(sys.executable).with_name("openminion.exe"))
    env = dict(os.environ)
    env["OPENMINION_HOME"] = str(home)
    env["OPENMINION_DATA_ROOT"] = str(data)
    env["OPENMINION_PLUGIN_PATHS"] = str(default_plugin_dir())
    if provider == "cortensor-portal" and not env.get("CORTENSOR_API_KEY"):
        portal_key = env.get("CORTENSOR_PORTAL_API_KEY", "").strip()
        if portal_key:
            env["CORTENSOR_API_KEY"] = portal_key

    proc = subprocess.run(
        [
            om_exe,
            "--home-root",
            str(home),
            "--data-root",
            str(data),
            "setup",
            "--provider",
            provider,
            "--model",
            model,
            "--no-chat",
        ],
        env=env,
        cwd=str(home),
        capture_output=True,
        text=True,
        check=False,
    )
    cfg_path = data / "agents.json"
    if proc.returncode != 0 or not cfg_path.exists():
        raise RuntimeError(f"openminion setup failed rc={proc.returncode}: {proc.stderr[:300]}")

    cfg = load_config(str(cfg_path))
    if enable_plugin:
        cfg.enabled_plugins = ["cortensor_bridge"]
    cfg.action_policy.rules = [
        ActionPolicyRuleConfig(
            match=ActionPolicyMatchConfig(
                tool_name="plugin.cortensor_bridge.write_cutover_profile"
            ),
            mode="ask",
        )
    ]
    cfg.runtime.process_mode = "single-process"
    cfg.runtime.daemon_auto_start = False
    cfg.runtime.log_level = "ERROR"
    cfg.runtime.chat_turn_timeout_seconds = timeout_seconds
    for p_name in ("gemini", "groq", "openai", "cortensor"):
        p_obj = getattr(cfg.providers, p_name, None)
        if p_obj is not None and hasattr(p_obj, "timeout_seconds"):
            p_obj.timeout_seconds = timeout_seconds
    if api_key_env_override:
        cfg.providers.openai.api_key_env = api_key_env_override
        for agent_cfg in cfg.agents.values():
            for conn in (agent_cfg.model_connections or {}).values():
                if isinstance(conn, dict) and conn.get("provider") == "openai":
                    overrides = conn.get("provider_config_overrides")
                    if isinstance(overrides, dict):
                        overrides["api_key_env"] = api_key_env_override
                        overrides["timeout_seconds"] = timeout_seconds
    save_config(cfg, str(cfg_path))
    return cfg_path, data


def _run_doctor(
    home: Path,
    data: Path,
    cfg_path: Path,
    *,
    check_turn_timeout: int = 60,
) -> dict[str, Any]:
    om_exe = str(Path(sys.executable).with_name("openminion.exe"))
    env = dict(os.environ)
    env["OPENMINION_HOME"] = str(home)
    env["OPENMINION_DATA_ROOT"] = str(data)
    env["OPENMINION_PLUGIN_PATHS"] = str(default_plugin_dir())
    result: dict[str, Any] = {}
    for label, extra_args, tout in (
        ("doctor_static", ["doctor", "--json"], 45),
        ("doctor_check_turn", ["doctor", "--check-turn", "--json"], check_turn_timeout),
    ):
        try:
            proc = subprocess.run(
                [
                    om_exe,
                    "--home-root",
                    str(home),
                    "--data-root",
                    str(data),
                    "--config",
                    str(cfg_path),
                    *extra_args,
                ],
                env=env,
                cwd=str(home),
                capture_output=True,
                text=True,
                timeout=tout,
                check=False,
            )
            entry: dict[str, Any] = {"returncode": proc.returncode}
            try:
                data_json = json.loads(proc.stdout)
                entry["ok"] = data_json.get("ok")
                entry["summary"] = data_json.get("summary")
                checks = data_json.get("checks") or []
                entry["check_names"] = [
                    {"name": c.get("name"), "status": c.get("status")}
                    for c in checks
                    if isinstance(c, dict)
                ]
            except (json.JSONDecodeError, TypeError, ValueError):
                entry["raw_stdout_tail"] = proc.stdout[-300:]
                entry["raw_stderr_tail"] = proc.stderr[-300:]
            result[label] = entry
        except subprocess.TimeoutExpired:
            result[label] = {"timeout_seconds": tout, "error": "subprocess_timeout"}
    return result


def run_all() -> dict[str, Any]:
    mod = _load_plugin_module()
    report: dict[str, Any] = {
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "python_version": sys.version.split()[0],
        "openminion_version": __import__("openminion").__version__,
        "gemini": {},
        "gemma4": {},
        "groq": {},
    }

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        tmp = Path(td)

        # 1. Gemini 3.1 Flash Lite full end-to-end cutover workflow
        if os.environ.get("GEMINI_API_KEY"):
            try:
                gem_home = tmp / "gemini_home"
                cfg_path, data_dir = _setup_agent_config(
                    home=gem_home,
                    provider="gemini",
                    model="gemini-3.1-flash-lite-preview",
                    timeout_seconds=120,
                )
                print("[1/3] Running openminion doctor on gemini-3.1-flash-lite-preview...", flush=True)
                report["gemini"]["doctor"] = _run_doctor(gem_home, data_dir, cfg_path)

                ledger = CutoverLedger(tmp / "live_ledger.db")
                runtime = build_bridge_runtime(
                    cfg_path,
                    home_root=gem_home,
                    data_root=data_dir,
                )
                try:
                    session_id = "live-gemini-cutover-1"
                    print("[1/3] Gemini Turn 1: audit_posture (READ_ONLY)...", flush=True)
                    t1 = submit_cutover_turn(
                        runtime,
                        ledger,
                        request_id="live-gem-audit",
                        message=f"Audit the OpenMinion config at {cfg_path} using plugin.cortensor_bridge.audit_posture and summarize readiness.",
                        session_id=session_id,
                        allowed_tools=["plugin.cortensor_bridge.audit_posture"],
                        forced_tools=["plugin.cortensor_bridge.audit_posture"],
                        timeout_seconds=120.0,
                    )
                    report["gemini"]["turn_1_audit"] = {
                        "trace_id": t1.trace_id,
                        "errors": t1.errors,
                        "stats": t1.stats,
                        "chunk_count": len(t1.chunks),
                        "final_text": t1.final_text[:300],
                    }

                    deny_dir = tmp / "gem_deny_out"
                    print("[1/3] Gemini Turn 2: write_cutover_profile (streamed DENY)...", flush=True)
                    t2 = submit_cutover_turn(
                        runtime,
                        ledger,
                        request_id="live-gem-deny",
                        message=(
                            f"Call plugin.cortensor_bridge.write_cutover_profile with output_dir={str(deny_dir)!r}, "
                            "target_mode='cortensor-portal', base_url='https://api.cortensor.app/v1', model='oss-20b'."
                        ),
                        session_id="live-gemini-deny-1",
                        approval_decision="deny",
                        allowed_tools=["plugin.cortensor_bridge.write_cutover_profile"],
                        forced_tools=["plugin.cortensor_bridge.write_cutover_profile"],
                        timeout_seconds=120.0,
                    )
                    report["gemini"]["turn_2_deny"] = {
                        "trace_id": t2.trace_id,
                        "approval_events_count": len(t2.approval_events),
                        "files_written": (deny_dir / "agents.cortensor.json").exists(),
                        "errors": t2.errors,
                        "stats": t2.stats,
                        "final_text": t2.final_text[:300],
                    }

                    allow_dir = tmp / "gem_allow_out"
                    print("[1/3] Gemini Turn 3: write_cutover_profile (streamed ALLOW_ONCE)...", flush=True)
                    t3 = submit_cutover_turn(
                        runtime,
                        ledger,
                        request_id="live-gem-allow",
                        message=(
                            f"Call plugin.cortensor_bridge.write_cutover_profile with output_dir={str(allow_dir)!r}, "
                            "target_mode='cortensor-router', base_url='http://127.0.0.1:8080/api/v2/completions', "
                            "model='gpt-oss-20b', session_ids=[1, 2]."
                        ),
                        session_id="live-gemini-allow-1",
                        approval_decision="allow_once",
                        allowed_tools=["plugin.cortensor_bridge.write_cutover_profile"],
                        forced_tools=["plugin.cortensor_bridge.write_cutover_profile"],
                        timeout_seconds=120.0,
                    )
                    receipt_path = allow_dir / "cutover_receipt.json"
                    receipt_data = (
                        json.loads(receipt_path.read_text(encoding="utf-8"))
                        if receipt_path.exists()
                        else None
                    )
                    report["gemini"]["turn_3_allow"] = {
                        "trace_id": t3.trace_id,
                        "approval_events_count": len(t3.approval_events),
                        "config_written": (allow_dir / "agents.cortensor.json").exists(),
                        "env_example_written": (allow_dir / ".env.cortensor.example").exists(),
                        "receipt_written": receipt_path.exists(),
                        "config_sha256": receipt_data.get("config_sha256") if receipt_data else None,
                        "errors": t3.errors,
                        "stats": t3.stats,
                        "final_text": t3.final_text[:300],
                    }

                    print("[1/3] Gemini Turn 4: cross-turn session recall...", flush=True)
                    t4 = submit_cutover_turn(
                        runtime,
                        ledger,
                        request_id="live-gem-recall",
                        message="In one sentence, summarize the OpenMinion configuration readiness result from our earlier audit.",
                        session_id=session_id,
                        allowed_tools=[],
                        timeout_seconds=90.0,
                    )
                    report["gemini"]["turn_4_recall"] = {
                        "trace_id": t4.trace_id,
                        "errors": t4.errors,
                        "stats": t4.stats,
                        "final_text": t4.final_text[:300],
                    }
                    report["gemini"]["ledger_rows"] = len(ledger.list_requests())
                finally:
                    runtime.close()
            except Exception as exc:  # noqa: BLE001
                report["gemini"]["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"

            # 2. Gemma 4 (gemma-4-26b-a4b-it) PoI fidelity + live submit_turn
            try:
                print("[2/3] Running Gemma 4 PoI fidelity check (3 runs)...", flush=True)
                report["gemma4"]["fidelity"] = mod.check_tool_fidelity(
                    {
                        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
                        "model": "gemma-4-26b-a4b-it",
                        "api_key_env": "GEMINI_API_KEY",
                        "runs": 3,
                        "timeout_seconds": 30.0,
                    },
                    None,
                )
                gemma_home = tmp / "gemma_home"
                gcfg, gdata = _setup_agent_config(
                    home=gemma_home,
                    provider="gemini",
                    model="gemma-4-26b-a4b-it",
                    timeout_seconds=90,
                )
                gruntime = build_bridge_runtime(gcfg, home_root=gemma_home, data_root=gdata)
                try:
                    print("[2/3] Running Gemma 4 live submit_turn with audit_posture...", flush=True)
                    gt = submit_cutover_turn(
                        gruntime,
                        None,
                        request_id="live-gemma4-audit",
                        message=f"Audit {gcfg} using plugin.cortensor_bridge.audit_posture and state whether ready is true or false.",
                        session_id="live-gemma4-s1",
                        allowed_tools=["plugin.cortensor_bridge.audit_posture"],
                        forced_tools=["plugin.cortensor_bridge.audit_posture"],
                        timeout_seconds=90.0,
                    )
                    report["gemma4"]["submit_turn_audit"] = {
                        "trace_id": gt.trace_id,
                        "errors": gt.errors,
                        "stats": gt.stats,
                        "final_text": gt.final_text[:300],
                    }
                finally:
                    gruntime.close()
            except Exception as exc:  # noqa: BLE001
                report["gemma4"]["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"

        # 3. Groq (qwen/qwen3.8-27b) multi-provider check
        if os.environ.get("GROQ_API_KEY"):
            try:
                print("[3/3] Running Groq qwen/qwen3.8-27b fidelity check (3 runs)...", flush=True)
                report["groq"]["fidelity"] = mod.check_tool_fidelity(
                    {
                        "base_url": "https://api.groq.com/openai/v1",
                        "model": "qwen/qwen3.8-27b",
                        "api_key_env": "GROQ_API_KEY",
                        "runs": 3,
                        "timeout_seconds": 25.0,
                    },
                    None,
                )
                groq_home = tmp / "groq_home"
                qcfg, qdata = _setup_agent_config(
                    home=groq_home,
                    provider="groq",
                    model="qwen/qwen3.8-27b",
                    timeout_seconds=90,
                )
                qruntime = build_bridge_runtime(qcfg, home_root=groq_home, data_root=qdata)
                try:
                    print("[3/3] Running Groq qwen/qwen3.8-27b submit_turn with audit_posture...", flush=True)
                    qt = submit_cutover_turn(
                        qruntime,
                        None,
                        request_id="live-groq-audit",
                        message=f"Audit {qcfg} using plugin.cortensor_bridge.audit_posture and state whether ready is true or false.",
                        session_id="live-groq-s1",
                        allowed_tools=["plugin.cortensor_bridge.audit_posture"],
                        forced_tools=["plugin.cortensor_bridge.audit_posture"],
                        timeout_seconds=90.0,
                    )
                    report["groq"]["submit_turn_audit"] = {
                        "trace_id": qt.trace_id,
                        "errors": qt.errors,
                        "stats": qt.stats,
                        "final_text": qt.final_text[:300],
                    }
                finally:
                    qruntime.close()
            except Exception as exc:  # noqa: BLE001
                report["groq"]["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"

    return report


def run_cortensor_portal(mod: Any, *, model: str = "oss-20b") -> dict[str, Any]:
    portal_key = os.environ.get("CORTENSOR_PORTAL_API_KEY", "").strip()
    if not portal_key:
        raise RuntimeError("CORTENSOR_PORTAL_API_KEY is unset")

    portal_report: dict[str, Any] = {
        "base_url": "https://api.cortensor.app/v1",
        "primary_model": model,
        "probes": {},
    }

    print("[portal] Checking /v1/models, /v1/completions, /v1/messages, and CortensorProvider...", flush=True)
    headers = {
        "Authorization": f"Bearer {portal_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    with httpx.Client(timeout=45.0, trust_env=False) as client:
        t0 = time.perf_counter()
        r_models = client.get("https://api.cortensor.app/v1/models", headers=headers)
        models_ids: list[str] = []
        try:
            models_ids = [
                str(m.get("id"))
                for m in (r_models.json().get("data") or [])
                if isinstance(m, dict) and m.get("id")
            ]
        except (json.JSONDecodeError, TypeError, ValueError):
            models_ids = []
        portal_report["probes"]["v1_models"] = {
            "status_code": r_models.status_code,
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "model_ids": models_ids,
        }

        t0 = time.perf_counter()
        r_comp = client.post(
            "https://api.cortensor.app/v1/completions",
            headers=headers,
            json={"model": model, "prompt": "Return OK", "max_tokens": 32, "stream": False},
        )
        comp_envelope_keys: list[str] = []
        try:
            comp_json = r_comp.json()
            if isinstance(comp_json, dict):
                comp_envelope_keys = sorted(comp_json.keys())
        except (json.JSONDecodeError, TypeError, ValueError):
            comp_envelope_keys = []
        portal_report["probes"]["v1_completions"] = {
            "status_code": r_comp.status_code,
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "content_type": r_comp.headers.get("content-type", ""),
            "envelope_keys": comp_envelope_keys,
        }

        t0 = time.perf_counter()
        r_msg = client.post(
            "https://api.cortensor.app/v1/messages",
            headers={
                "x-api-key": portal_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "max_tokens": 32,
                "messages": [{"role": "user", "content": "Return OK"}],
            },
        )
        portal_report["probes"]["v1_messages"] = {
            "status_code": r_msg.status_code,
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "content_type": r_msg.headers.get("content-type", ""),
        }

    prov = CortensorProvider()
    t0 = time.perf_counter()
    try:
        resp = prov.complete(
            LLMRequest(
                provider="cortensor",
                model=model,
                messages=[Message(role="user", content="Reply with OK")],
                max_output_tokens=32,
            ),
            {
                "base_url": "https://api.cortensor.app/v1",
                "api_mode": "openai_chat",
                "api_key": portal_key,
                "timeout_seconds": 60,
            },
        )
        portal_report["probes"]["cortensor_provider_openai_chat"] = {
            "ok": True,
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "output_text": resp.output_text[:120],
            "total_tokens": resp.usage.total_tokens if resp.usage else None,
        }
    except Exception as exc:  # noqa: BLE001
        portal_report["probes"]["cortensor_provider_openai_chat"] = {
            "ok": False,
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "error": f"{type(exc).__name__}: {str(exc)[:200]}",
        }
    finally:
        prov.close()

    print(f"[portal] Running probe_endpoint + check_tool_fidelity on {model}...", flush=True)
    portal_report["probes"][model] = mod.probe_endpoint(
        {
            "base_url": "https://api.cortensor.app/v1",
            "mode": "openai_chat",
            "model": model,
            "api_key_env": "CORTENSOR_PORTAL_API_KEY",
            "timeout_seconds": 45.0,
        },
        None,
    )
    portal_report["probes"][f"{model}_fidelity"] = mod.check_tool_fidelity(
        {
            "base_url": "https://api.cortensor.app/v1",
            "model": model,
            "api_key_env": "CORTENSOR_PORTAL_API_KEY",
            "runs": 3,
            "timeout_seconds": 45.0,
        },
        None,
    )

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        tmp = Path(td)
        portal_home = tmp / "portal_home"
        cfg_path, data_dir = _setup_agent_config(
            home=portal_home,
            provider="cortensor-portal",
            model=model,
            timeout_seconds=180,
            api_key_env_override="CORTENSOR_PORTAL_API_KEY",
        )
        print(f"[portal] Running openminion doctor --check-turn --json on {model}...", flush=True)
        portal_report["doctor"] = _run_doctor(
            portal_home,
            data_dir,
            cfg_path,
            check_turn_timeout=90,
        )

        ledger = CutoverLedger(tmp / "portal_ledger.db")
        runtime = build_bridge_runtime(
            cfg_path,
            home_root=portal_home,
            data_root=data_dir,
        )
        try:
            print(f"[portal] Turn 1 ({model}): audit_posture (READ_ONLY)...", flush=True)
            t1 = submit_cutover_turn(
                runtime,
                ledger,
                request_id="live-portal-audit",
                message=(
                    f"Audit the OpenMinion config at {cfg_path} using "
                    "plugin.cortensor_bridge.audit_posture and summarize readiness."
                ),
                session_id="live-portal-audit-1",
                allowed_tools=["plugin.cortensor_bridge.audit_posture"],
                forced_tools=["plugin.cortensor_bridge.audit_posture"],
                timeout_seconds=180.0,
            )
            portal_report["turn_1_audit"] = {
                "trace_id": t1.trace_id,
                "errors": t1.errors,
                "stats": t1.stats,
                "chunk_count": len(t1.chunks),
                "final_text": t1.final_text[:300],
            }

            deny_dir = tmp / "portal_deny_out"
            print(f"[portal] Turn 2 ({model}): write_cutover_profile (streamed DENY)...", flush=True)
            t2 = submit_cutover_turn(
                runtime,
                ledger,
                request_id="live-portal-deny",
                message=(
                    f"Call plugin.cortensor_bridge.write_cutover_profile with output_dir={str(deny_dir)!r}, "
                    "target_mode='cortensor-portal', base_url='https://api.cortensor.app/v1', model='oss-20b'."
                ),
                session_id="live-portal-deny-1",
                approval_decision="deny",
                allowed_tools=["plugin.cortensor_bridge.write_cutover_profile"],
                forced_tools=["plugin.cortensor_bridge.write_cutover_profile"],
                timeout_seconds=180.0,
            )
            portal_report["turn_2_deny"] = {
                "trace_id": t2.trace_id,
                "approval_events_count": len(t2.approval_events),
                "files_written": (deny_dir / "agents.cortensor.json").exists(),
                "errors": t2.errors,
                "stats": t2.stats,
                "final_text": t2.final_text[:300],
            }

            allow_dir = tmp / "portal_allow_out"
            print(f"[portal] Turn 3 ({model}): write_cutover_profile (streamed ALLOW_ONCE)...", flush=True)
            t3 = submit_cutover_turn(
                runtime,
                ledger,
                request_id="live-portal-allow",
                message=(
                    f"Call plugin.cortensor_bridge.write_cutover_profile with output_dir={str(allow_dir)!r}, "
                    "target_mode='cortensor-portal', base_url='https://api.cortensor.app/v1', "
                    "model='oss-20b', api_key_env='CORTENSOR_PORTAL_API_KEY'."
                ),
                session_id="live-portal-allow-1",
                approval_decision="allow_once",
                allowed_tools=["plugin.cortensor_bridge.write_cutover_profile"],
                forced_tools=["plugin.cortensor_bridge.write_cutover_profile"],
                timeout_seconds=180.0,
            )
            receipt_path = allow_dir / "cutover_receipt.json"
            receipt_data = (
                json.loads(receipt_path.read_text(encoding="utf-8"))
                if receipt_path.exists()
                else None
            )
            portal_report["turn_3_allow"] = {
                "trace_id": t3.trace_id,
                "approval_events_count": len(t3.approval_events),
                "config_written": (allow_dir / "agents.cortensor.json").exists(),
                "env_example_written": (allow_dir / ".env.cortensor.example").exists(),
                "receipt_written": receipt_path.exists(),
                "config_sha256": receipt_data.get("config_sha256") if receipt_data else None,
                "errors": t3.errors,
                "stats": t3.stats,
                "final_text": t3.final_text[:300],
            }
            portal_report["ledger_rows"] = len(ledger.list_requests())
        finally:
            runtime.close()

    return portal_report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run live OpenMinion 0.1.27 model verification.")
    parser.add_argument(
        "--portal-only",
        action="store_true",
        help="Run only Cortensor Portal checks and merge into existing live_verification_report.json.",
    )
    parser.add_argument("--portal-model", default="oss-20b")
    args = parser.parse_args(argv)

    out_path = (
        Path(__file__).resolve().parent / "live_runs" / "live_verification_report.json"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    mod = _load_plugin_module()

    with scoped_plugin_paths(None):
        if args.portal_only and out_path.exists():
            report = json.loads(out_path.read_text(encoding="utf-8"))
            report["generated_at_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            report["python_version"] = sys.version.split()[0]
            report["openminion_version"] = __import__("openminion").__version__
        else:
            report = run_all()
        if os.environ.get("CORTENSOR_PORTAL_API_KEY"):
            report["cortensor_portal"] = run_cortensor_portal(mod, model=args.portal_model)

    serialized = json.dumps(report, indent=2) + "\n"
    for forbidden in ("ctp_", "gsk_", "sk-", "AIza", "ghp_", "github_pat_", "AQ.Ab8"):
        assert forbidden not in serialized, f"Potential secret prefix {forbidden} detected"
    out_path.write_text(serialized, encoding="utf-8")
    print("Wrote:", out_path, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
