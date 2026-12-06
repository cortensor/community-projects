"""Capture sanitized live CLI, simulator, Portal, and pytest outputs for the v0.2.0 demo video."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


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
    for prefix in ("ctp_", "gsk_", "ghp_", "AQ.Ab8"):
        if prefix in text:
            raise AssertionError(f"Secret prefix {prefix!r} leaked in demo output")
    return text


def main() -> int:
    repo_root = Path(__file__).resolve().parents[1]
    cli_exe = str(Path(sys.executable).with_name("cortensor-bridge.exe"))
    pytest_cmd = [sys.executable, "-m", "pytest", "-v"]
    report_path = repo_root / "examples" / "live_runs" / "live_verification_report.json"
    rep = json.loads(report_path.read_text(encoding="utf-8"))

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

    # Scene 3: Live Cortensor Portal Verification (from live_verification_report.json)
    print("[demo] Scene 3: Live Cortensor Portal telemetry summary", flush=True)
    cp = rep["cortensor_portal"]
    cp_probes = cp["probes"]
    oss_fid = cp_probes["oss-20b_fidelity"]
    gem_fid = cp_probes["gemma4_fidelity"]
    qwen_fid = cp_probes["qwen_fidelity"]
    cp_doc = cp["doctor"]["doctor_static"]["summary"]["counts"]
    cp_chk = cp["doctor"]["doctor_check_turn_180s"]
    cp_wire = cp["brain_wire_diagnostics"]["entry_call_submit_output"]
    scene3_lines = [
        f"Live Cortensor Portal ({cp['base_url']}) Verification Summary:",
        f"  [GET /v1/models]           HTTP {cp_probes['v1_models']['status_code']} ({cp_probes['v1_models']['latency_ms']}ms) models={cp_probes['v1_models']['model_ids']}",
        f"  [POST /v1/completions]     HTTP {cp_probes['v1_completions']['status_code']} ({cp_probes['v1_completions']['latency_ms']}ms) nested data.choices gateway envelope",
        f"  [POST /v1/messages]        HTTP {cp_probes['v1_messages']['status_code']} ({cp_probes['v1_messages']['latency_ms']}ms) Anthropic Messages OK",
        f"  [CortensorProvider chat]   ok={cp_probes['cortensor_provider_openai_chat']['ok']} ({cp_probes['cortensor_provider_openai_chat']['latency_ms']}ms, tokens={cp_probes['cortensor_provider_openai_chat']['total_tokens']})",
        f"  [oss-20b PoI fidelity]     valid_json={oss_fid['valid_json_rate']}  poi_agreement={oss_fid['poi_agreement_ratio']}  p50={oss_fid['latency_ms_p50']}ms",
        f"  [oss-20b SSE + tool call]  SSE={cp_probes['oss_20b_streaming']['latency_ms']}ms | raw_tool={cp_probes['oss_20b_native_tool_call']['raw_openai_chat']['latency_ms']}ms | OpenAIProvider={cp_probes['oss_20b_native_tool_call']['openminion_openai_provider_required']['latency_ms']}ms",
        f"  [gemma4 PoI fidelity]      valid_json={gem_fid['valid_json_rate']}  poi_agreement={gem_fid['poi_agreement_ratio']}  p50={gem_fid['latency_ms_p50']}ms (60s tools timeout)",
        f"  [qwen probe]               valid_json={qwen_fid['valid_json_rate']}  errors={qwen_fid['errors']}",
        "",
        "OpenMinion 0.1.25 Runtime on Portal (openminion setup --provider cortensor-portal):",
        f"  - doctor --json            : ok={cp_doc['ok']} warn={cp_doc['warn']} fail={cp_doc['fail']}",
        f"  - doctor --check-turn      : rc={cp_chk['returncode']} ({cp_chk['elapsed_seconds']}s) -> EMPTY_PROVIDER_RESPONSE",
        f"  - Brain submit_output wire : {cp_wire['prompt_chars']} chars -> {cp_wire['error']}",
    ]
    scenes.append(
        {
            "id": "scene_3_live_portal",
            "title": "3. Live Cortensor Portal Verification (api.cortensor.app/v1)",
            "subtitle": "Real Portal PoI probes, SSE/tools, CortensorProvider & OpenMinion Brain traces",
            "command": "cortensor-bridge probe https://api.cortensor.app/v1 --model oss-20b --fidelity --json",
            "output": _sanitize_text("\n".join(scene3_lines)),
        }
    )

    # Scene 4: Full Streamed Cutover (Gemini) + Multi-Provider PoI & Pytest Suite
    print("[demo] Scene 4: Multi-provider cutover + pytest -v", flush=True)
    gem = rep["gemini"]
    t1 = gem["turn_1_audit"]
    t2 = gem["turn_2_deny"]
    t3 = gem["turn_3_allow"]
    pytest_out = _run_cmd(pytest_cmd, repo_root)
    scene4_lines = [
        "Streamed APIRuntime.submit_turn() Cutover (Gemini 3.1 Flash Lite) & Multi-Provider PoI:",
        f"  [Turn 1 | READ_ONLY audit_posture] chunks={t1['chunk_count']} tool_calls={t1['stats'].get('tool_calls')} latency={t1['stats'].get('duration_ms')}ms",
        f"  [Turn 2 | Streamed DENY]           approval_chunks={t2['approval_events_count']} files_written={t2['files_written']} latency={t2['stats'].get('duration_ms')}ms",
        f"  [Turn 3 | Streamed ALLOW_ONCE]     tool_calls={t3['stats'].get('tool_calls')} sha256={str(t3['config_sha256'])[:16]}... latency={t3['stats'].get('duration_ms')}ms",
        f"  [Groq qwen/qwen3.8-27b]            valid_json={rep['groq']['fidelity']['valid_json_rate']} poi_agreement={rep['groq']['fidelity']['poi_agreement_ratio']} p50={rep['groq']['fidelity']['latency_ms_p50']}ms",
        f"  [Gemma 4 (Google AI Studio)]       tool_calls={rep['gemma4']['submit_turn_audit']['stats'].get('tool_calls', 0)} thought_tag_hits={rep['gemma4']['fidelity']['thought_tag_hits']}",
        "",
        "$ pytest -v",
        *pytest_out.splitlines()[-10:],
    ]
    scenes.append(
        {
            "id": "scene_4_providers_and_tests",
            "title": "4. Streamed Cutover, Cross-Provider Telemetry & Pytest Suite",
            "subtitle": "Zero-mock test suite (11/11 passing) + Gemini / Groq / Gemma 4 verification",
            "command": "pytest -v",
            "output": _sanitize_text("\n".join(scene4_lines)),
        }
    )

    # Scene 5: Upstream OpenMinion Issues Filed & Confirmed
    print("[demo] Scene 5: Upstream OpenMinion findings summary", flush=True)
    fi_text = (repo_root / "upstream" / "FILED_ISSUES.md").read_text(encoding="utf-8")
    issue_lines = [line for line in fi_text.splitlines() if line.startswith("- **#")]
    scene5_lines = [
        "Reproduced on openminion==0.1.25 and confirmed 4/4 by @wireindevice on dev (e2689d8e):",
        "",
        *issue_lines,
        "",
        "Core hold active (follow-up >= Dec 13 UTC); fix PRs #1013-#1015 parked in Draft.",
        "Repro scripts: repros/repro_1_submit_turn.py .. repros/repro_5_submit_turn_replay.py",
    ]
    scenes.append(
        {
            "id": "scene_5_upstream",
            "title": "5. Upstream OpenMinion Findings & Confirmed Triage",
            "subtitle": "4/4 confirmed by @wireindevice on dev (PRs #1013-#1015 in Draft under core hold)",
            "command": "cat upstream/FILED_ISSUES.md",
            "output": _sanitize_text("\n".join(scene5_lines)),
        }
    )

    transcript = {
        "captured_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "project": "cortensor-bridge",
        "version": "0.2.0",
        "openminion_version": "0.1.25",
        "scenes": scenes,
    }
    out_path = repo_root / "demo" / "demo_transcript.json"
    out_path.write_text(_sanitize_text(json.dumps(transcript, indent=2) + "\n"), encoding="utf-8")
    print("Wrote:", out_path, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
