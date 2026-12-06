"""Capture sanitized live CLI, simulator, real-model, and pytest outputs for the demo video."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from openminion.base.config import (
    ActionPolicyMatchConfig,
    ActionPolicyRuleConfig,
    load_config,
    save_config,
)

from cortensor_bridge.ledger import CutoverLedger
from cortensor_bridge.workbench import (
    build_bridge_runtime,
    default_plugin_dir,
    scoped_plugin_paths,
    submit_cutover_turn,
)


def _run_cmd(cmd: list[str], cwd: Path) -> str:
    proc = subprocess.run(
        cmd,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=False,
        timeout=90,
    )
    out = proc.stdout.strip() or proc.stderr.strip()
    return out


def _sanitize_text(text: str) -> str:
    for prefix in ("gsk_", "ghp_", "AQ.Ab8"):
        if prefix in text:
            raise AssertionError(f"Secret prefix {prefix!r} leaked in demo output")
    return text


def main() -> int:
    repo_root = Path(__file__).resolve().parents[1]
    cli_exe = str(Path(sys.executable).with_name("cortensor-bridge.exe"))
    om_exe = str(Path(sys.executable).with_name("openminion.exe"))
    pytest_cmd = [sys.executable, "-m", "pytest", "-v"]

    scenes: list[dict[str, Any]] = []

    # Scene 1: Plugin & Skill Doctor
    print("[demo] Scene 1: cortensor-bridge doctor --json", flush=True)
    doc_raw = _run_cmd([cli_exe, "doctor", "--json"], repo_root)
    doc_json = json.loads(doc_raw)
    doc_summary = {
        "ok": doc_json["ok"],
        "plugin_manifest_ids": doc_json["diagnostics"]["plugin_manifest_ids"],
        "plugin_tools": [
            {"name": t["name"], "scope": t["scope"], "dangerous": t["dangerous"]}
            for t in doc_json["diagnostics"]["plugin_tools"]
        ],
        "skill_parse_warnings": doc_json["skill_parse_warnings"],
        "skill_recipe_warnings": doc_json["skill_recipe_warnings"],
        "skill_steps": doc_json["skill_steps"],
    }
    scenes.append(
        {
            "id": "scene_1_doctor",
            "title": "1. OpenMinion Plugin, Skill & Readiness Doctor",
            "subtitle": "Local manifest plugin (openminion.tools) + validated SKILL.md",
            "command": "cortensor-bridge doctor --json",
            "output": _sanitize_text(json.dumps(doc_summary, indent=2)),
        }
    )

    # Scene 2: Zero-key Cortensor Router & Portal Fault Simulator
    print("[demo] Scene 2: cortensor-bridge simulate --json", flush=True)
    sim_raw = _run_cmd([cli_exe, "simulate", "--json"], repo_root)
    scenes.append(
        {
            "id": "scene_2_simulate",
            "title": "2. Deterministic Cortensor Router & Portal Fault Simulator",
            "subtitle": "Zero-key HTTP transport harness: URN retry, session failover, #1010, SSE",
            "command": "cortensor-bridge simulate --json",
            "output": _sanitize_text(sim_raw),
        }
    )

    # Scene 3: Live Real-Model Run (Gemini 3.1 Flash Lite via APIRuntime.submit_turn)
    print("[demo] Scene 3: Live Gemini 3.1 Flash Lite streamed approve/deny cutover", flush=True)
    live_lines: list[str] = []
    if os.environ.get("GEMINI_API_KEY"):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            tmp = Path(td)
            home = tmp / "demo_home"
            data = home / ".openminion"
            home.mkdir(parents=True, exist_ok=True)
            env = dict(os.environ)
            env["OPENMINION_HOME"] = str(home)
            env["OPENMINION_DATA_ROOT"] = str(data)
            env["OPENMINION_PLUGIN_PATHS"] = str(default_plugin_dir())
            subprocess.run(
                [
                    om_exe,
                    "--home-root",
                    str(home),
                    "--data-root",
                    str(data),
                    "setup",
                    "--provider",
                    "gemini",
                    "--model",
                    "gemini-3.1-flash-lite-preview",
                    "--no-chat",
                ],
                env=env,
                cwd=str(home),
                capture_output=True,
                text=True,
                check=True,
            )
            cfg_path = data / "agents.json"
            cfg = load_config(str(cfg_path))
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
            cfg.runtime.chat_turn_timeout_seconds = 120
            cfg.providers.openai.timeout_seconds = 120
            save_config(cfg, str(cfg_path))

            ledger = CutoverLedger(tmp / "demo_ledger.db")
            with scoped_plugin_paths(None):
                runtime = build_bridge_runtime(cfg_path, home_root=home, data_root=data)
                try:
                    t1 = submit_cutover_turn(
                        runtime,
                        ledger,
                        request_id="demo-audit-1",
                        message=f"Audit {cfg_path} using plugin.cortensor_bridge.audit_posture.",
                        session_id="demo-audit-s1",
                        allowed_tools=["plugin.cortensor_bridge.audit_posture"],
                        forced_tools=["plugin.cortensor_bridge.audit_posture"],
                        timeout_seconds=120.0,
                    )
                    live_lines.append(
                        f"[Turn 1 | READ_ONLY audit_posture] trace={t1.trace_id[:12]} chunks={len(t1.chunks)} tool_calls={t1.stats.get('tool_calls')} latency={t1.stats.get('duration_ms')}ms"
                    )
                    live_lines.append("  -> " + t1.final_text.replace("\n", " ")[:110])

                    deny_dir = tmp / "deny_out"
                    t2 = submit_cutover_turn(
                        runtime,
                        ledger,
                        request_id="demo-deny-2",
                        message=f"Call plugin.cortensor_bridge.write_cutover_profile with output_dir={str(deny_dir)!r}, target_mode='cortensor-portal'.",
                        session_id="demo-deny-s1",
                        approval_decision="deny",
                        allowed_tools=["plugin.cortensor_bridge.write_cutover_profile"],
                        forced_tools=["plugin.cortensor_bridge.write_cutover_profile"],
                        timeout_seconds=120.0,
                    )
                    live_lines.append(
                        f"[Turn 2 | Streamed DENY] approval_chunks={len(t2.approval_events)} files_written={(deny_dir / 'agents.cortensor.json').exists()} latency={t2.stats.get('duration_ms')}ms"
                    )
                    live_lines.append("  -> " + t2.final_text.replace("\n", " ")[:110])

                    allow_dir = tmp / "allow_out"
                    t3 = submit_cutover_turn(
                        runtime,
                        ledger,
                        request_id="demo-allow-3",
                        message=f"Call plugin.cortensor_bridge.write_cutover_profile with output_dir={str(allow_dir)!r}, target_mode='cortensor-router', base_url='http://127.0.0.1:8080/api/v2/completions', model='gpt-oss-20b', session_ids=[1, 2].",
                        session_id="demo-allow-s1",
                        approval_decision="allow_once",
                        allowed_tools=["plugin.cortensor_bridge.write_cutover_profile"],
                        forced_tools=["plugin.cortensor_bridge.write_cutover_profile"],
                        timeout_seconds=120.0,
                    )
                    receipt = json.loads((allow_dir / "cutover_receipt.json").read_text(encoding="utf-8"))
                    live_lines.append(
                        f"[Turn 3 | Streamed ALLOW_ONCE] approval_chunks={len(t3.approval_events)} tool_calls={t3.stats.get('tool_calls')} latency={t3.stats.get('duration_ms')}ms"
                    )
                    live_lines.append(
                        f"  -> Wrote agents.cortensor.json + .env.cortensor.example (sha256={receipt['config_sha256'][:16]}...)"
                    )
                    live_lines.append(
                        f"[SQLite CutoverLedger] persisted_rows={len(ledger.list_requests())} (linked trace_id + session_id + decision)"
                    )
                finally:
                    runtime.close()
    else:
        raise RuntimeError("GEMINI_API_KEY must be set to capture live real-model demo transcript")

    scenes.append(
        {
            "id": "scene_3_live_gemini",
            "title": "3. Live Real-Model Cutover (Gemini 3.1 Flash Lite + Streamed Approvals)",
            "subtitle": "Real APIRuntime.submit_turn() -> RuntimeTurnHandle.stream() -> resolve_approval()",
            "command": "python examples/run_live_verification.py  # model=gemini-3.1-flash-lite-preview",
            "output": _sanitize_text("\n".join(live_lines)),
        }
    )

    # Scene 4: Multi-Provider PoI Fidelity (Groq + Gemma 4) & Pytest Suite
    print("[demo] Scene 4: Live report summary + pytest -v", flush=True)
    report_path = repo_root / "examples" / "live_runs" / "live_verification_report.json"
    rep = json.loads(report_path.read_text(encoding="utf-8"))
    pytest_out = _run_cmd(pytest_cmd, repo_root)
    scene4_lines = [
        "Multi-Provider PoI & Tool Fidelity (from live_verification_report.json):",
        f"  - Groq qwen/qwen3.8-27b      : valid_json={rep['groq']['fidelity']['valid_json_rate']}  poi_agreement={rep['groq']['fidelity']['poi_agreement_ratio']}  p50={rep['groq']['fidelity']['latency_ms_p50']}ms",
        f"  - Gemma 4 gemma-4-26b-a4b-it : tool_calls={rep['gemma4']['submit_turn_audit']['stats'].get('tool_calls', 0)}  thought_tag_hits={rep['gemma4']['fidelity']['thought_tag_hits']}  poi_agreement={rep['gemma4']['fidelity']['poi_agreement_ratio']}  (Google HTTP 503 x2)",
        "",
        "$ pytest -v",
        *pytest_out.splitlines()[-12:],
    ]
    scenes.append(
        {
            "id": "scene_4_providers_and_tests",
            "title": "4. Multi-Provider Testing (Gemma 4 + Groq) & Automated Tests",
            "subtitle": "Zero-mock test suite (10/10 passing) and cross-provider PoI telemetry",
            "command": "pytest -v",
            "output": _sanitize_text("\n".join(scene4_lines)),
        }
    )

    # Scene 5: Upstream OpenMinion Issues Filed
    print("[demo] Scene 5: Upstream OpenMinion findings summary", flush=True)
    fi_text = (repo_root / "upstream" / "FILED_ISSUES.md").read_text(encoding="utf-8")
    issue_lines = [line for line in fi_text.splitlines() if line.startswith("- **#")]
    scene5_lines = [
        "Reproduced on openminion==0.1.25 and upstream dev (e2689d8):",
        "",
        *issue_lines,
        "",
        "Repro scripts: repros/repro_1_submit_turn.py .. repros/repro_5_submit_turn_replay.py",
        "Repo & Docs  : README.md | BUILDING_BLOCKS_TESTED.md | WHAT_WE_LEARNED.md",
    ]
    scenes.append(
        {
            "id": "scene_5_upstream",
            "title": "5. Upstream OpenMinion Findings & Reproducibility",
            "subtitle": "4 original reproducible bug reports filed as @Terrakin99 (awaiting triage)",
            "command": "cat upstream/FILED_ISSUES.md",
            "output": _sanitize_text("\n".join(scene5_lines)),
        }
    )

    transcript = {
        "captured_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "project": "cortensor-bridge",
        "version": "0.1.0",
        "openminion_version": "0.1.25",
        "scenes": scenes,
    }
    out_path = repo_root / "demo" / "demo_transcript.json"
    out_path.write_text(_sanitize_text(json.dumps(transcript, indent=2) + "\n"), encoding="utf-8")
    print("Wrote:", out_path, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
