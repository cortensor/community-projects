"""The one-command, real-model demo: doctor, skill, scout, issues, publish gate."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Callable

from .agents import SKILL_SCOUT_INSTRUCTIONS
from .models import IssueRef, Verdict, utc_now_iso
from .runtime_info import describe_runtime, ensure_provider_key, model_summary
from .skills import install_skill, skill_store_summary
from .workflow import ReproWorkflow, run_publish_gate

DEFAULT_ISSUES = (1219, 1233)


def _log(message: str) -> None:
    print(f"[reprominion demo] {message}", flush=True)


def _copy_tree_files(src: Path, dst: Path) -> list[str]:
    """Copy the small per-issue artifacts (and attempts/) into demo/<issue>/."""

    copied: list[str] = []
    if not src.exists():
        return copied
    dst.mkdir(parents=True, exist_ok=True)
    for path in sorted(src.iterdir()):
        if path.is_file():
            shutil.copy2(path, dst / path.name)
            copied.append(path.name)
        elif path.is_dir() and path.name == "attempts":
            target = dst / "attempts"
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(path, target)
            copied.append("attempts/")
    return copied


def summarize_doctor(payload: dict[str, Any]) -> dict[str, Any]:
    checks = payload.get("checks") or []
    counts: dict[str, int] = {}
    for check in checks:
        severity = str(check.get("severity") or "UNKNOWN")
        counts[severity] = counts.get(severity, 0) + 1
    keep_ids = {
        "config.exists",
        "provider.supported",
        "provider.openai.key",
        "skill.module.available",
        "agent.turn_smoke",
        "storage.ready",
    }
    key_checks = []
    for check in checks:
        if check.get("id") in keep_ids:
            details = check.get("details") if isinstance(check.get("details"), dict) else {}
            key_checks.append(
                {
                    "id": check.get("id"),
                    "severity": check.get("severity"),
                    "status": check.get("status"),
                    "summary": str(check.get("summary") or check.get("message") or "")[:240],
                    "latency_ms": details.get("latency_ms"),
                    "provider": details.get("provider"),
                }
            )
    return {
        "check_count": len(checks),
        "severity_counts": counts,
        "key_checks": key_checks,
        "payload_summary": payload.get("summary") if isinstance(payload.get("summary"), dict) else str(payload.get("summary") or "")[:400],
    }


def run_doctor(workspace: Path, demo_dir: Path, timeout_s: float = 180.0) -> dict[str, Any]:
    """Run `openminion doctor --check-turn --json` and keep the output."""

    from .skills import _openminion_exe  # local helper reuse

    exe = _openminion_exe()
    t0 = time.monotonic()
    proc = subprocess.run(
        [exe, "doctor", "--check-turn", "--json"],
        capture_output=True,
        text=True,
        timeout=timeout_s,
    )
    latency = round(time.monotonic() - t0, 2)
    (demo_dir / "doctor.json").write_text(proc.stdout or "{}", encoding="utf-8")
    if proc.stderr:
        (demo_dir / "doctor.stderr.txt").write_text(proc.stderr, encoding="utf-8")
    summary: dict[str, Any] = {
        "exit_code": proc.returncode,
        "latency_s": latency,
        "raw_path": "doctor.json",
    }
    try:
        payload = json.loads(proc.stdout)
        summary.update(summarize_doctor(payload))
    except json.JSONDecodeError:
        summary["parse_error"] = True
    return summary


def run_skill_scout_demo(demo_dir: Path, turn_timeout_s: float = 150.0) -> dict[str, Any]:
    """Load the stored issue-reproduction skill through Agent + skill.get once."""

    from openminion import Agent

    t0 = time.monotonic()
    try:
        with Agent(
            instructions=SKILL_SCOUT_INSTRUCTIONS,
            tools=["skill.get"],
            forced_tools=["skill.get"],
            session_id="reprominion-skill-scout",
        ) as agent:
            result = agent.run_stream(
                "Load the skill with skill_id 'issue-reproduction' using skill.get "
                "(omit version_hash) and return its Hard rules and Procedure step titles.",
                timeout_seconds=turn_timeout_s,
            )
        latency = time.monotonic() - t0
        info = {
            "loaded": "SKILL_UNAVAILABLE" not in result.text,
            "tool_calls": result.stats.get("tool_calls"),
            "tool_errors": result.stats.get("tool_errors"),
            "llm_calls": result.stats.get("llm_calls"),
            "latency_s": round(latency, 2),
            "reply_excerpt": result.text[:1200],
        }
    except Exception as exc:  # noqa: BLE001 - demo records the failure
        info = {"loaded": False, "error": f"{type(exc).__name__}: {exc}"[:400], "latency_s": round(time.monotonic() - t0, 2)}
    (demo_dir / "skill_scout.json").write_text(
        json.dumps(info, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return info


def _manifest_issue_entry(
    number: int, report: Any, latency_s: float, artifacts: list[str]
) -> dict[str, Any]:
    return {
        "issue": f"{report.repo}#{report.issue_number}",
        "number": number,
        "title": report.issue_title,
        "verdict": report.verdict.value,
        "reason": report.reason,
        "attempts": report.attempts,
        "max_attempts": report.max_attempts,
        "package": f"{report.package}=={report.version}",
        "exit_code": report.exit_code,
        "timed_out": report.timed_out,
        "run_duration_s": report.run_duration_s,
        "total_latency_s": round(latency_s, 2),
        "script_sha256": report.script_sha256,
        "determinism": report.determinism.model_dump() if report.determinism else None,
        "model_calls": report.extras.get("model_calls", []),
        "criteria": [c.model_dump() for c in report.criteria],
        "criterion_results": [c.model_dump() for c in report.criterion_results],
        "degraded": report.degraded,
        "notes": report.notes,
        "artifacts": artifacts,
    }


def run_demo(
    *,
    workspace: str | Path = ".",
    issues: list[int] | None = None,
    version: str = "0.1.27",
    max_attempts: int = 2,
    timeout_s: float = 60.0,
    turn_timeout_s: float = 150.0,
    demo_dir: str | Path | None = None,
    out_root: str | Path | None = None,
    skip_doctor: bool = False,
    publish_gate: bool = True,
    memory: bool = True,
    verifier: bool = True,
    log: Callable[[str], None] = _log,
) -> dict[str, Any]:
    workspace = Path(workspace).resolve()
    if not os.environ.get("OPENMINION_HOME"):
        default_home = workspace / ".om-home"
        if (default_home / ".openminion" / "agents.json").exists():
            os.environ["OPENMINION_HOME"] = str(default_home)
            log(f"OPENMINION_HOME not set; using project-local {default_home}")
    runtime = describe_runtime()
    ensure_provider_key(runtime)

    demo_path = Path(demo_dir).resolve() if demo_dir else workspace / "demo"
    demo_path.mkdir(parents=True, exist_ok=True)
    root = Path(out_root).resolve() if out_root else workspace / "out"
    issue_numbers = list(issues or DEFAULT_ISSUES)

    manifest: dict[str, Any] = {
        "started_at": utc_now_iso(),
        "command": "python -m reprominion demo",
        "sdk_version": runtime.get("sdk_version"),
        "model": model_summary(),
        "issues_requested": issue_numbers,
        "demo_dir": str(demo_path),
    }
    demo_started = time.monotonic()
    log(
        f"start: sdk={runtime.get('sdk_version')} model={manifest['model'].get('primary_model')} "
        f"fallback={manifest['model'].get('fallback_model') or 'none'} issues={issue_numbers}"
    )

    # 1. Skill: ingest + admit, read back from the store.
    try:
        install_info = install_skill(workspace)
        store_info = skill_store_summary(workspace)
        manifest["skill"] = {
            "install": install_info,
            "store_row": store_info,
        }
        log(
            f"skill: {install_info.get('skill_id')} "
            f"already_admitted={install_info.get('already_admitted')} "
            f"store_status={store_info.get('status')}"
        )
    except Exception as exc:  # noqa: BLE001
        manifest["skill"] = {"error": f"{type(exc).__name__}: {exc}"[:500]}
        log(f"skill install failed: {type(exc).__name__}: {exc}")

    # 2. Diagnostics.
    if skip_doctor:
        manifest["doctor"] = {"skipped": True}
    else:
        try:
            manifest["doctor"] = run_doctor(workspace, demo_path)
            log(f"doctor: exit={manifest['doctor'].get('exit_code')} counts={manifest['doctor'].get('severity_counts')}")
        except Exception as exc:  # noqa: BLE001
            manifest["doctor"] = {"error": f"{type(exc).__name__}: {exc}"[:500]}
            log(f"doctor failed: {type(exc).__name__}: {exc}")

    # 3. Skill scout (skill.get) once for the demo.
    scout = run_skill_scout_demo(demo_path, turn_timeout_s=turn_timeout_s)
    manifest["skill_scout"] = scout
    log(f"skill scout: loaded={scout.get('loaded')} tool_calls={scout.get('tool_calls')} latency={scout.get('latency_s')}s")
    _append_memory_call(manifest, "skill_scout", scout)

    # 4. Per-issue reproduction.
    publish_issue: int | None = None
    for number in issue_numbers:
        ref = IssueRef(
            repo="openminion/openminion",
            number=number,
            url=f"https://github.com/openminion/openminion/issues/{number}",
        )
        log(f"issue #{number}: starting workflow (max_attempts={max_attempts})")
        issue_started = time.monotonic()
        try:
            workflow = ReproWorkflow(
                workspace,
                ref,
                version=version,
                max_attempts=max_attempts,
                timeout_s=timeout_s,
                turn_timeout_s=turn_timeout_s,
                out_root=root,
                enable_intake=True,
                enable_skill=False,
                enable_memory=memory,
                enable_verifier=verifier,
            )
            report = workflow.run()
            latency = time.monotonic() - issue_started
            copied = _copy_tree_files(root / str(number), demo_path / str(number))
            entry = _manifest_issue_entry(number, report, latency, copied)
            manifest["issues"].append(entry)
            log(
                f"issue #{number}: {report.verdict.value} in {report.attempts} attempt(s), "
                f"{latency:.1f}s — {report.reason[:160]}"
            )
            if report.verdict == Verdict.REPRODUCED and publish_issue is None:
                publish_issue = number
        except Exception as exc:  # noqa: BLE001 - one issue must not kill the demo
            entry = {
                "issue": f"openminion/openminion#{number}",
                "number": number,
                "verdict": "ERROR",
                "error": f"{type(exc).__name__}: {str(exc)[:500]}",
                "total_latency_s": round(time.monotonic() - issue_started, 2),
            }
            manifest["issues"].append(entry)
            log(f"issue #{number}: ERROR {type(exc).__name__}: {str(exc)[:300]}")

    # 5. Approval-gated publishing demo (deny + allow dry-run), once.
    if publish_gate:
        target = publish_issue or issue_numbers[0]
        ref = IssueRef(
            repo="openminion/openminion",
            number=target,
            url=f"https://github.com/openminion/openminion/issues/{target}",
        )
        gate_info: dict[str, Any] = {"issue": f"openminion/openminion#{target}"}
        for decision in ("deny", "allow"):
            log(f"publish gate: issue #{target} decision={decision}")
            try:
                info = run_publish_gate(
                    workspace,
                    ref,
                    decision=decision,
                    context="Demo of the approval-gated publish_comment tool. Dry-run only.",
                    out_dir=root / str(target),
                    turn_timeout_s=turn_timeout_s,
                )
                gate_info[decision] = info
                log(
                    f"publish gate {decision}: tool_calls={info.get('tool_calls')} "
                    f"draft={bool(info.get('draft_path'))} reply={info.get('reply', '')[:120]!r}"
                )
            except Exception as exc:  # noqa: BLE001
                gate_info[decision] = {"error": f"{type(exc).__name__}: {str(exc)[:400]}"}
                log(f"publish gate {decision} failed: {type(exc).__name__}: {exc}")
        manifest["publish_gate"] = gate_info
        _copy_tree_files(root / str(target), demo_path / str(target))
        _copy_publish_files(root / str(target), demo_path / str(target))

    manifest["finished_at"] = utc_now_iso()
    manifest["total_latency_s"] = round(time.monotonic() - demo_started, 2)
    manifest["verdicts"] = {
        issue["issue"]: issue["verdict"] for issue in manifest["issues"]
    }
    (demo_path / "RUN_MANIFEST.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    repro_count = sum(1 for issue in manifest["issues"] if issue.get("verdict") == "REPRODUCED")
    log(
        f"done: {repro_count}/{len(manifest['issues'])} REPRODUCED; "
        f"total={manifest['total_latency_s']}s; manifest=demo/RUN_MANIFEST.json"
    )
    return manifest


def _copy_publish_files(src: Path, dst: Path) -> None:
    if not src.exists():
        return
    for pattern in ("publish_gate_*.json", "approval_publish_*.jsonl", "comment.draft.md"):
        for path in src.glob(pattern):
            shutil.copy2(path, dst / path.name)


def _append_memory_call(manifest: dict[str, Any], phase: str, info: dict[str, Any]) -> None:
    calls = manifest.setdefault("top_level_model_calls", [])
    calls.append(
        {
            "phase": phase,
            "latency_s": info.get("latency_s"),
            "llm_calls": info.get("llm_calls"),
            "tool_calls": info.get("tool_calls"),
        }
    )
