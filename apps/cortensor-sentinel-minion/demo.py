"""One-command live model-backed demo runner for CortensorSentinel on OpenMinion 0.1.25."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Iterator

import httpx

ROOT = Path(__file__).resolve().parent
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from cortensor_sentinel.models import SentinelRunReceipt  # noqa: E402
from cortensor_sentinel.sentinel_agent import SentinelOrchestrator  # noqa: E402
from probes.run_probes import run_all_probes  # noqa: E402


@contextmanager
def managed_local_gguf_server(port: int = 8091) -> Iterator[bool]:
    """Start local llama-server with Qwen2.5-1.5B-Instruct GGUF if available and not already running."""
    health_url = f"http://127.0.0.1:{port}/health"
    try:
        r = httpx.get(health_url, timeout=1.5)
        if r.status_code == 200:
            yield True
            return
    except httpx.HTTPError:
        pass

    bin_candidates = list((ROOT / ".local-llm" / "bin").rglob("llama-server.exe"))
    gguf_path = ROOT / ".local-llm" / "qwen2.5-1.5b-instruct-q4_k_m.gguf"
    if not bin_candidates or not gguf_path.exists():
        yield False
        return

    server_exe = bin_candidates[0]
    log_path = ROOT / ".openminion" / "llama_server.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_fh = log_path.open("w", encoding="utf-8")
    proc = subprocess.Popen(
        [
            str(server_exe),
            "-m",
            str(gguf_path),
            "--alias",
            "qwen2.5-1.5b-instruct",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "-c",
            "16384",
            "-b",
            "1024",
            "-ub",
            "512",
            "-t",
            "8",
        ],
        stdout=log_fh,
        stderr=subprocess.STDOUT,
    )
    try:
        deadline = time.monotonic() + 35.0
        ready = False
        while time.monotonic() < deadline:
            try:
                resp = httpx.get(health_url, timeout=1.5)
                if resp.status_code == 200:
                    ready = True
                    break
            except httpx.HTTPError:
                time.sleep(0.6)
        if not ready:
            raise RuntimeError("Local llama-server did not become healthy within 35s")
        yield True
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        log_fh.close()


def render_markdown_report(receipt: SentinelRunReceipt, followup: dict[str, object]) -> str:
    lines = [
        f"# CortensorSentinel Incident Report (`{receipt.run_id}`)",
        "",
        f"- **OpenMinion Session**: `{receipt.session_id}`",
        f"- **Inference Provider / Model**: `{receipt.provider_label}` / `{receipt.model_name}`",
        f"- **Total Sweep Wall Time**: `{receipt.elapsed_ms:.1f} ms`",
        "",
        "## 1. Live Endpoint Telemetry & SHA-256 Evidence",
        "",
        "| Endpoint | Kind | HTTP | Latency (ms) | Telemetry | Severity | Evidence SHA-256 |",
        "|---|---|---:|---:|---|---|---|",
    ]
    for p in receipt.probes:
        info = p.block_or_version or p.error or "n/a"
        lines.append(
            f"| `{p.name}` | `{p.kind}` | `{p.http_status}` | `{p.latency_ms:.1f}` | {info} | **{p.severity}** | `{p.evidence_sha256[:16]}...` |"
        )
    lines.extend(
        [
            "",
            "## 2. Coordinator Agent Synthesis",
            "",
            receipt.agent_text.strip() or "_(Completed via structured tool execution)_",
            "",
            "## 3. Approval-Gated Failover Plan (`@tool(dangerous=True)`)",
            "",
        ]
    )
    if receipt.failover_plan is not None:
        fp = receipt.failover_plan
        lines.extend(
            [
                f"- **Incident ID**: `{fp.incident_id}`",
                f"- **Degraded Endpoint**: `{fp.degraded_endpoint}`",
                f"- **Backup Endpoint**: `{fp.backup_endpoint}`",
                f"- **Operator Approved (`approval_callback`)**: `{fp.operator_approved}`",
                f"- **Evidence Digest**: `{fp.evidence_sha256}`",
                f"- **Artifact**: `{fp.staged_path}`",
            ]
        )
    else:
        lines.append("- No CRITICAL endpoint required failover staging.")

    lines.extend(
        [
            "",
            "## 4. Bounded `subagent()` SRE Audit Review",
            "",
            receipt.subagent_review.strip(),
            "",
            "## 5. Multi-Turn Session Follow-Up Q&A",
            "",
            f"- **Session ID**: `{followup.get('session_id')}`",
            f"- **Answer**: {str(followup.get('answer') or '').strip()}",
            "",
        ]
    )
    return "\n".join(lines)


def run_doctor_check(config_path: Path, artifacts_dir: Path) -> dict[str, object]:
    env = os.environ.copy()
    env.setdefault("SENTINEL_LLM_API_KEY", "local-gguf-key-not-secret")
    env["OPENMINION_HOME"] = str((ROOT / ".openminion" / "home").resolve())
    env["OPENMINION_DATA_ROOT"] = str((ROOT / ".openminion" / "data").resolve())
    completed = subprocess.run(
        [sys.executable, "-m", "openminion", "--config", str(config_path), "doctor", "--json"],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError:
        payload = {"exit_code": completed.returncode, "raw_stdout": completed.stdout[:1000]}
    (artifacts_dir / "doctor_report.json").write_text(
        json.dumps(payload, indent=2), encoding="utf-8"
    )
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config",
        default=str(ROOT / "configs" / "agents.local-gguf.json"),
        help="OpenMinion config file path (defaults to configs/agents.local-gguf.json)",
    )
    parser.add_argument("--agent", default="sentinel", help="Agent profile id")
    parser.add_argument(
        "--deny-failover",
        action="store_true",
        help="Simulate operator denying the high-risk failover confirmation",
    )
    args = parser.parse_args()

    os.environ.setdefault("SENTINEL_LLM_API_KEY", "local-gguf-key-not-secret")
    os.environ["OPENMINION_HOME"] = str((ROOT / ".openminion" / "home").resolve())
    os.environ["OPENMINION_DATA_ROOT"] = str((ROOT / ".openminion" / "data").resolve())

    artifacts_dir = ROOT / "artifacts"
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    print("=== [1/4] Running OpenMinion 0.1.25 SDK Building-Block Probes ===", flush=True)
    probe_report = run_all_probes(artifacts_dir / "openminion_probes.json")
    print(f"Completed {probe_report['probe_count']} SDK probes (SDK v{probe_report['sdk_version']}).", flush=True)

    config_path = Path(args.config).resolve()
    print("=== [2/4] Running `openminion doctor --json` Diagnostics ===", flush=True)
    run_doctor_check(config_path, artifacts_dir)

    print("=== [3/4] Running Live Model-Backed CortensorSentinel Triage ===", flush=True)
    with managed_local_gguf_server(port=8091) as local_ready:
        provider_label = "local-llama-cpp-openai" if local_ready else "configured-openai-provider"
        orchestrator = SentinelOrchestrator(
            config_path=config_path,
            agent_id=args.agent,
            db_path=artifacts_dir / "sentinel.db",
            artifacts_dir=artifacts_dir,
            provider_label=provider_label,
            model_name="qwen2.5-1.5b-instruct",
        )
        receipt = orchestrator.run_triage(approve_failover=not args.deny_failover)
        print(f"Triage run {receipt.run_id} finished in {receipt.elapsed_ms:.1f} ms.", flush=True)

        print("=== [4/4] Running Multi-Turn Follow-Up on Persistent Session ===", flush=True)
        followup = orchestrator.ask_followup(
            "Which endpoint was CRITICAL in the latest sweep and what backup RPC was staged?"
        )

    receipt_json = receipt.model_dump_json(indent=2)
    (artifacts_dir / "latest_run_receipt.json").write_text(receipt_json, encoding="utf-8")
    (artifacts_dir / "latest_followup.json").write_text(
        json.dumps(followup, indent=2), encoding="utf-8"
    )
    report_md = render_markdown_report(receipt, followup)
    (artifacts_dir / "incident_report.md").write_text(report_md, encoding="utf-8")

    # Sync static bundle for zero-install web dashboard preview
    web_data_dir = ROOT / "web" / "data"
    web_data_dir.mkdir(parents=True, exist_ok=True)
    (web_data_dir / "latest_run_receipt.json").write_text(receipt_json, encoding="utf-8")
    (web_data_dir / "latest_followup.json").write_text(
        json.dumps(followup, indent=2), encoding="utf-8"
    )
    (web_data_dir / "openminion_probes.json").write_text(
        json.dumps(probe_report, indent=2), encoding="utf-8"
    )

    print("\n" + report_md, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
