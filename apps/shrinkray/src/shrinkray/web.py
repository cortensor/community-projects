"""Local web workbench for shrinkray (127.0.0.1 stdlib server).

Thin HTTP layer over the deterministic Python core (trace, compiler, replay,
report, PublishGate) plus a background runner for live model-backed CLI stages.
Never returns secrets or bypasses PublishGate.
"""

from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from shrinkray.agents import PublishGate
from shrinkray.cli import demo_inventory
from shrinkray.compiler import ToolRiskInfo, compile_policy
from shrinkray.config_io import load_json_config, render_json as render_config_json
from shrinkray.config_io import unified_diff, validate_with_openminion, write_config_atomic
from shrinkray.replay import (
    build_risk_registry,
    check_monotonic,
    evaluate_verdicts,
    load_candidate_action_policy,
    run_replay,
)
from shrinkray.report import build_scorecard, render_json as render_scorecard_json
from shrinkray.report import render_markdown
from shrinkray.trace import aggregate_observations, build_invocations, read_policy_db, read_trace_jsonl

STATIC_DIR = Path(__file__).resolve().parent / "static"


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _bundled_fixture_dir() -> Path:
    return Path(__file__).resolve().parent / "fixtures" / "live_run"


def _default_fixture_dir() -> Path:
    repo_fixture = _repo_root() / "tests" / "fixtures" / "live_run"
    if (repo_fixture / "policy.db").exists() and (repo_fixture / "agents.json").exists():
        return repo_fixture
    return _bundled_fixture_dir()


def _default_evidence_dir() -> Path:
    repo_evidence = _repo_root() / "docs" / "demo-evidence"
    if (repo_evidence / "analysis.json").exists():
        return repo_evidence
    return _bundled_fixture_dir()


def _raw_session_prefix(stored_session: str) -> str:
    return stored_session.split("::conv:", 1)[0]


def build_static_snapshot() -> dict[str, Any]:
    """Build the read-only GitHub Pages snapshot through the real state path."""
    fixture = _default_fixture_dir()
    evidence = _default_evidence_dir()
    context = WorkbenchContext(
        config_path=fixture / "agents.json",
        policy_db=fixture / "policy.db",
        trace_path=fixture / "trace.jsonl",
        candidate_path=fixture / "candidate.json",
        report_md=fixture / "report.md",
        report_json=fixture / "report.json",
        analysis_out=evidence / "analysis.json",
        workspace=_repo_root() / "fixtures" / "sample_repo",
        allow_live_runs=False,
    )
    state = context.build_state()
    state["source"] = "static-preview"
    state["writable"] = False
    state["api_key_ready"] = False
    state["paths"] = {
        "config": "agents.json",
        "policy_db": "policy.db",
        "trace": "trace.jsonl",
        "candidate": "candidate.json",
    }
    state["active_job"] = None
    state["recent_jobs"] = [
        {
            "job_id": "static-evidence",
            "action": "hardened re-run evidence",
            "status": "completed",
            "started_at": 0.0,
            "finished_at": 0.0,
            "return_code": 0,
            "lines": [
                "[list] run_state=completed tools=1",
                "[check] run_state=completed tools=3",
                "[write] run_state=completed tools=1",
                "audit written: True (<workspace>/AUDIT.md)",
            ],
        }
    ]
    return state


def write_static_snapshot(path: Path | None = None) -> Path:
    target = path or (STATIC_DIR / "snapshot.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(build_static_snapshot(), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return target


def list_recorder_sessions(db_path: Path) -> list[dict[str, Any]]:
    """Return distinct sessions in policy.db, newest first, preferring recorder runs."""
    if not db_path.exists():
        return []
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        exists = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='policy_decisions'"
        ).fetchone()
        if not exists:
            return []
        rows = conn.execute(
            """
            SELECT session_id, COUNT(DISTINCT invocation_id) AS invocations,
                   COUNT(*) AS rows, MAX(created_at) AS latest
            FROM policy_decisions
            WHERE session_id IS NOT NULL AND session_id != ''
            GROUP BY session_id
            ORDER BY latest DESC
            """
        ).fetchall()
    finally:
        conn.close()

    by_prefix: dict[str, dict[str, Any]] = {}
    for stored_id, inv_count, row_count, latest in rows:
        prefix = _raw_session_prefix(str(stored_id))
        if prefix in by_prefix:
            by_prefix[prefix]["invocations"] += int(inv_count or 0)
            by_prefix[prefix]["rows"] += int(row_count or 0)
            if str(latest or "") > by_prefix[prefix]["latest"]:
                by_prefix[prefix]["latest"] = str(latest or "")
        else:
            by_prefix[prefix] = {
                "session_id": prefix,
                "invocations": int(inv_count or 0),
                "rows": int(row_count or 0),
                "latest": str(latest or ""),
                "kind": "publisher" if "-pub-" in prefix else "recorder",
            }
    sessions = list(by_prefix.values())
    sessions.sort(key=lambda item: (item["kind"] != "recorder", item["latest"]), reverse=False)
    recorders = [s for s in sessions if s["kind"] == "recorder"]
    others = [s for s in sessions if s["kind"] != "recorder"]
    recorders.sort(key=lambda item: item["latest"], reverse=True)
    others.sort(key=lambda item: item["latest"], reverse=True)
    return recorders + others


@dataclass
class JobState:
    job_id: str
    action: str
    status: str = "running"
    started_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    return_code: int | None = None
    lines: list[str] = field(default_factory=list)


@dataclass
class WorkbenchContext:
    config_path: Path
    policy_db: Path
    trace_path: Path
    candidate_path: Path
    report_md: Path
    report_json: Path
    analysis_out: Path
    workspace: Path
    session_id: str | None = None
    agent_id: str | None = None
    inventory_path: Path | None = None
    strict_reads: bool = False
    allow_live_runs: bool = True
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _jobs: dict[str, JobState] = field(default_factory=dict)
    _active_job_id: str | None = None
    _last_apply: dict[str, Any] | None = None

    def _effective_paths(self) -> tuple[str, Path, Path, Path, Path, Path]:
        """Use configured demo paths when present, else fall back to checked-in fixture."""
        if self.policy_db.exists() and self.config_path.exists():
            return (
                "demo",
                self.config_path,
                self.policy_db,
                self.trace_path,
                self.candidate_path,
                self.analysis_out,
            )
        fixture = _default_fixture_dir()
        evidence = _default_evidence_dir()
        if (fixture / "policy.db").exists() and (fixture / "agents.json").exists():
            return (
                "fixture",
                fixture / "agents.json",
                fixture / "policy.db",
                fixture / "trace.jsonl",
                fixture / "candidate.json",
                evidence / "analysis.json",
            )
        return (
            "demo",
            self.config_path,
            self.policy_db,
            self.trace_path,
            self.candidate_path,
            self.analysis_out,
        )

    def _load_inventory(self) -> list[ToolRiskInfo]:
        if self.inventory_path and self.inventory_path.exists():
            payload = json.loads(self.inventory_path.read_text(encoding="utf-8"))
            return [ToolRiskInfo(str(name), str(risk)) for name, risk in payload.items()]
        return demo_inventory()

    def _resolve_session(self, db_path: Path, requested: str | None) -> tuple[str | None, list[dict[str, Any]]]:
        sessions = list_recorder_sessions(db_path)
        chosen = requested or self.session_id
        if not chosen and sessions:
            chosen = sessions[0]["session_id"]
        return chosen, sessions

    def _api_key_ready(self) -> bool:
        if os.environ.get("NEAR_API_KEY", "").strip():
            return True
        key_file = Path.home() / ".near_api_key"
        return key_file.exists() and bool(key_file.read_text(encoding="utf-8").strip())

    def _resolve_key_for_subprocess(self) -> str:
        env_key = os.environ.get("NEAR_API_KEY", "").strip()
        if env_key:
            return env_key
        key_file = Path.home() / ".near_api_key"
        if key_file.exists():
            return key_file.read_text(encoding="utf-8").strip()
        return ""

    def build_state(self, *, requested_session: str | None = None) -> dict[str, Any]:
        source, config_path, db_path, trace_path, candidate_path, analysis_path = self._effective_paths()
        inventory = self._load_inventory()
        session_id, sessions = self._resolve_session(db_path, requested_session)

        records = read_policy_db(db_path, session_id=session_id)
        trace_rows = read_trace_jsonl(trace_path) if trace_path.exists() else []
        invocations = build_invocations(records, trace_rows, session_id=session_id)
        observed = aggregate_observations(invocations)

        base = load_json_config(config_path) if config_path.exists() else {}
        candidate: dict[str, Any] = {}
        candidate_sha256 = ""
        if candidate_path.exists():
            raw_bytes = candidate_path.read_bytes()
            candidate_sha256 = hashlib.sha256(raw_bytes).hexdigest()
            candidate = json.loads(raw_bytes.decode("utf-8"))

        scorecard_payload: dict[str, Any] | None = None
        monotonic_violations: list[str] = []
        if candidate and invocations:
            report = run_replay(candidate, inventory, invocations, agent_id=self.agent_id)
            registry = build_risk_registry(inventory, invocations)
            base_verdicts = evaluate_verdicts(base, inventory, registry, agent_id=self.agent_id)
            candidate_verdicts = evaluate_verdicts(candidate, inventory, registry, agent_id=self.agent_id)
            monotonic_violations = check_monotonic(base, candidate, registry, inventory, self.agent_id)
            base_policy = load_candidate_action_policy(base, agent_id=self.agent_id)
            cand_policy = load_candidate_action_policy(candidate, agent_id=self.agent_id)
            cand_rules = [
                {
                    "match": {
                        "tool_name": rule.match.tool_name,
                        "min_risk_class": rule.match.min_risk_class,
                    },
                    "mode": rule.mode,
                }
                for rule in cand_policy.rules
            ]
            warnings = []
            if report.args_unmatched:
                warnings.append(f"{report.args_unmatched} invocation(s) lacked correlated arguments")
            warnings.extend(f"monotonicity violation: {item}" for item in monotonic_violations)
            scorecard = build_scorecard(
                base_verdicts,
                candidate_verdicts,
                report,
                cand_rules,
                warnings,
                base_rule_count=len(base_policy.rules),
                candidate_rule_count=len(cand_policy.rules),
            )
            scorecard_payload = json.loads(render_scorecard_json(scorecard))

        diff_text = unified_diff(base, candidate) if (base and candidate) else ""
        already_applied = bool(base and candidate and base == candidate)

        analysis_payload: dict[str, Any] | None = None
        if analysis_path.exists():
            try:
                analysis_payload = json.loads(analysis_path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                analysis_payload = None

        active_job = self._jobs.get(self._active_job_id) if self._active_job_id else None
        recent_jobs = sorted(self._jobs.values(), key=lambda j: j.started_at, reverse=True)[:5]

        def _budget(cfg: dict[str, Any]) -> dict[str, Any]:
            tp = cfg.get("security", {}).get("tool_policy", {}) if isinstance(cfg.get("security"), dict) else {}
            return {
                "max_calls_per_run": tp.get("max_calls_per_run"),
                "max_calls_per_tool": tp.get("max_calls_per_tool"),
            }

        return {
            "source": source,
            "writable": source == "demo",
            "session_id": session_id,
            "sessions": sessions,
            "paths": {
                "config": str(config_path),
                "policy_db": str(db_path),
                "trace": str(trace_path),
                "candidate": str(candidate_path),
            },
            "inventory": [
                {"name": item.name, "risk_class": item.risk_class}
                for item in inventory
            ],
            "invocations": [
                {
                    "tool": inv.tool,
                    "method": inv.method,
                    "key": inv.key,
                    "invocation_id": inv.invocation_id,
                    "invocation_hash": inv.invocation_hash,
                    "decisions": inv.decisions,
                    "final_decision": inv.final_decision,
                    "reason_codes": inv.reason_codes,
                    "risk_class": str(inv.risk_spec.get("risk_class") or ""),
                    "args": inv.args,
                    "args_matched": inv.args_matched,
                }
                for inv in invocations
            ],
            "observed_count": len(observed),
            "scorecard": scorecard_payload,
            "monotonic_violations": monotonic_violations,
            "budgets": {"before": _budget(base), "after": _budget(candidate)},
            "diff": {
                "text": diff_text,
                "candidate_sha256": candidate_sha256,
                "already_applied": already_applied,
                "config_mode": base.get("action_policy", {}).get("mode", ""),
                "candidate_mode": candidate.get("action_policy", {}).get("mode", ""),
            },
            "analysis": analysis_payload,
            "last_apply": self._last_apply,
            "api_key_ready": self._api_key_ready(),
            "active_job": self._serialize_job(active_job) if active_job else None,
            "recent_jobs": [self._serialize_job(j) for j in recent_jobs],
        }

    @staticmethod
    def _serialize_job(job: JobState) -> dict[str, Any]:
        return {
            "job_id": job.job_id,
            "action": job.action,
            "status": job.status,
            "started_at": job.started_at,
            "finished_at": job.finished_at,
            "return_code": job.return_code,
            "lines": job.lines[-120:],
        }

    def compile_now(self, *, session_id: str | None = None, strict_reads: bool | None = None) -> dict[str, Any]:
        source, config_path, db_path, trace_path, candidate_path, _ = self._effective_paths()
        if source != "demo":
            raise PermissionError("read-only fixture mode; run `python scripts/setup_demo_config.py demo` first")
        inventory = self._load_inventory()
        chosen_session, _ = self._resolve_session(db_path, session_id)
        records = read_policy_db(db_path, session_id=chosen_session)
        trace_rows = read_trace_jsonl(trace_path) if trace_path.exists() else []
        invocations = build_invocations(records, trace_rows, session_id=chosen_session)
        observed = aggregate_observations(invocations)
        if not observed:
            raise ValueError("no policy decisions found for the selected session")
        base = load_json_config(config_path)
        result = compile_policy(
            base_config=base,
            inventory=inventory,
            observed=observed,
            agent_id=self.agent_id,
            strict_reads=self.strict_reads if strict_reads is None else bool(strict_reads),
        )
        validate_with_openminion(result.candidate)
        candidate_path.parent.mkdir(parents=True, exist_ok=True)
        candidate_path.write_text(render_config_json(result.candidate), encoding="utf-8")
        return {
            "compiled": True,
            "rules": len(result.rules),
            "rationale": result.rationale,
            "warnings": result.warnings,
            "state": self.build_state(requested_session=chosen_session),
        }

    def verify_now(self, *, session_id: str | None = None) -> dict[str, Any]:
        source, config_path, db_path, trace_path, candidate_path, _ = self._effective_paths()
        inventory = self._load_inventory()
        chosen_session, _ = self._resolve_session(db_path, session_id)
        records = read_policy_db(db_path, session_id=chosen_session)
        trace_rows = read_trace_jsonl(trace_path) if trace_path.exists() else []
        invocations = build_invocations(records, trace_rows, session_id=chosen_session)
        candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
        validate_with_openminion(candidate)
        base = load_json_config(config_path)
        report = run_replay(candidate, inventory, invocations, agent_id=self.agent_id)
        registry = build_risk_registry(inventory, invocations)
        base_verdicts = evaluate_verdicts(base, inventory, registry, agent_id=self.agent_id)
        candidate_verdicts = evaluate_verdicts(candidate, inventory, registry, agent_id=self.agent_id)
        monotonic_violations = check_monotonic(base, candidate, registry, inventory, self.agent_id)
        base_policy = load_candidate_action_policy(base, agent_id=self.agent_id)
        cand_policy = load_candidate_action_policy(candidate, agent_id=self.agent_id)
        cand_rules = [
            {
                "match": {"tool_name": rule.match.tool_name, "min_risk_class": rule.match.min_risk_class},
                "mode": rule.mode,
            }
            for rule in cand_policy.rules
        ]
        warnings = []
        if report.args_unmatched:
            warnings.append(f"{report.args_unmatched} invocation(s) lacked correlated arguments")
        warnings.extend(f"monotonicity violation: {item}" for item in monotonic_violations)
        scorecard = build_scorecard(
            base_verdicts,
            candidate_verdicts,
            report,
            cand_rules,
            warnings,
            base_rule_count=len(base_policy.rules),
            candidate_rule_count=len(cand_policy.rules),
        )
        if source == "demo":
            self.report_md.parent.mkdir(parents=True, exist_ok=True)
            self.report_json.parent.mkdir(parents=True, exist_ok=True)
            self.report_md.write_text(render_markdown(scorecard), encoding="utf-8")
            self.report_json.write_text(render_scorecard_json(scorecard), encoding="utf-8")
        passed = (
            not report.failures
            and bool(report.compat_rows)
            and not monotonic_violations
            and report.args_unmatched == 0
        )
        return {
            "verified": passed,
            "state": self.build_state(requested_session=chosen_session),
        }

    def apply_now(self, *, decision: str, candidate_sha256: str, session_id: str | None = None) -> dict[str, Any]:
        """Execute deny or approve through the real PublishGate binding."""
        if decision not in {"deny", "approve"}:
            raise ValueError("decision must be 'deny' or 'approve'")
        source, config_path, _, _, candidate_path, _ = self._effective_paths()
        if source != "demo":
            raise PermissionError("cannot mutate read-only fixture config")

        before_bytes = config_path.read_bytes() if config_path.exists() else b""
        gate = PublishGate(
            config_path=config_path,
            candidate_path=candidate_path,
            approve=(decision == "approve"),
        )
        if candidate_sha256 and candidate_sha256 != gate.candidate_sha256:
            raise PermissionError(
                f"candidate sha256 mismatch: UI showed {candidate_sha256[:12]} but disk has {gate.candidate_sha256[:12]}"
            )

        approval_id = f"ui-{uuid.uuid4().hex[:8]}"
        args = {"config_path": str(gate.config_path), "candidate_path": str(gate.candidate_path)}
        callback_result = gate.approval_callback("apply_hardened_config", args, approval_id)
        apply_tool = gate.make_tool()

        error_text = ""
        tool_message = ""
        if callback_result:
            tool_message = apply_tool(
                config_path=str(gate.config_path),
                candidate_path=str(gate.candidate_path),
            )
        else:
            try:
                apply_tool(
                    config_path=str(gate.config_path),
                    candidate_path=str(gate.candidate_path),
                )
            except PermissionError as exc:
                error_text = str(exc)

        after_bytes = config_path.read_bytes() if config_path.exists() else b""
        written = False
        try:
            written = (
                after_bytes != before_bytes
                and json.loads(after_bytes.decode("utf-8")) == gate.candidate
            )
        except Exception:  # noqa: BLE001
            written = False

        outcome = {
            "decision": decision,
            "approval_id": approval_id,
            "callback_fired": bool(gate.decision_log),
            "approved": any(entry["approved"] for entry in gate.decision_log),
            "denied": bool(gate.decision_log) and not any(entry["approved"] for entry in gate.decision_log),
            "written": written,
            "target_unchanged": after_bytes == before_bytes,
            "candidate_sha256": gate.candidate_sha256,
            "message": tool_message or error_text,
            "timestamp": time.time(),
        }
        self._last_apply = outcome
        return {"outcome": outcome, "state": self.build_state(requested_session=session_id)}

    def reset_base_config(self, *, session_id: str | None = None) -> dict[str, Any]:
        """Restore the unhardened key-free demo agents.json so deny/approve can be re-tested."""
        source, config_path, db_path, _, _, _ = self._effective_paths()
        if source != "demo":
            raise PermissionError("cannot reset read-only fixture config")
        data_root = db_path.parent.parent if db_path.parent.name == "policy" else config_path.parent / "data"
        current = load_json_config(config_path)
        reset_cfg = dict(current)
        reset_cfg["action_policy"] = {
            "mode": "auto",
            "default_action": "require_confirm",
            "allow_read_only_without_prompt": True,
            "rules": [],
        }
        security = dict(reset_cfg.get("security") or {})
        tp = dict(security.get("tool_policy") or {})
        tp["max_calls_per_run"] = 160
        tp["max_calls_per_tool"] = 80
        security["tool_policy"] = tp
        reset_cfg["security"] = security
        reset_cfg.setdefault(
            "storage",
            {"backend": "sqlite", "path": str(data_root / "state" / "openminion.db")},
        )
        validate_with_openminion(reset_cfg)
        write_config_atomic(config_path, reset_cfg, backup=False)
        self._last_apply = None
        return {"reset": True, "state": self.build_state(requested_session=session_id)}

    def start_live_job(self, *, action: str, session_id: str | None = None) -> dict[str, Any]:
        if not self.allow_live_runs:
            raise PermissionError("live runs are disabled on this server")
        if action not in {"demo", "record", "analyze", "rerun"}:
            raise ValueError(f"unsupported action: {action}")
        source, config_path, db_path, trace_path, candidate_path, analysis_path = self._effective_paths()
        if source != "demo":
            raise PermissionError("initialize demo/agents.json with setup_demo_config.py before running live jobs")
        key = self._resolve_key_for_subprocess()
        if not key:
            raise RuntimeError("NEAR_API_KEY not found in environment or ~/.near_api_key")

        with self._lock:
            if self._active_job_id:
                current = self._jobs.get(self._active_job_id)
                if current and current.status == "running":
                    raise RuntimeError(f"job {current.job_id} ({current.action}) is already running")

            job_id = f"job-{uuid.uuid4().hex[:8]}"
            job = JobState(job_id=job_id, action=action)
            self._jobs[job_id] = job
            self._active_job_id = job_id

        chosen_session, _ = self._resolve_session(db_path, session_id)
        base_cmd = [
            sys.executable,
            "-m",
            "shrinkray.cli",
        ]
        if action == "demo":
            cmd = base_cmd + [
                "demo",
                "--config", str(config_path),
                "--policy-db", str(db_path),
                "--trace", str(trace_path),
                "--out", str(candidate_path),
                "--candidate", str(candidate_path),
                "--report-md", str(self.report_md),
                "--report-json", str(self.report_json),
                "--analysis-out", str(analysis_path),
                "--workspace", str(self.workspace),
            ]
        elif action == "record":
            cmd = base_cmd + [
                "record",
                "--config", str(config_path),
                "--policy-db", str(db_path),
                "--trace", str(trace_path),
                "--workspace", str(self.workspace),
            ]
        elif action == "rerun":
            cmd = base_cmd + [
                "record",
                "--config", str(config_path),
                "--policy-db", str(db_path),
                "--trace", str(trace_path.with_name("trace-hardened.jsonl")),
                "--workspace", str(self.workspace),
            ]
        else:
            cmd = base_cmd + [
                "analyze",
                "--config", str(config_path),
                "--policy-db", str(db_path),
                "--trace", str(trace_path),
                "--candidate", str(candidate_path),
                "--analysis-out", str(analysis_path),
            ]
            if chosen_session:
                cmd += ["--session", chosen_session]

        env = dict(os.environ)
        env["NEAR_API_KEY"] = key
        env["SHRINKRAY_SAMPLE_ROOT"] = str(self.workspace.resolve())
        env["PYTHONUNBUFFERED"] = "1"

        def _runner() -> None:
            try:
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    env=env,
                    cwd=str(_repo_root()),
                )
                assert proc.stdout is not None
                for raw_line in proc.stdout:
                    line = raw_line.rstrip("\n")
                    if key:
                        line = line.replace(key, "[REDACTED]")
                    job.lines.append(line)
                    if line.startswith("session: "):
                        self.session_id = line.split("session: ", 1)[1].strip()
                proc.wait()
                job.return_code = proc.returncode
                job.status = "completed" if proc.returncode == 0 else "failed"
            except Exception as exc:  # noqa: BLE001
                job.lines.append(f"runner error: {exc}")
                job.return_code = 1
                job.status = "failed"
            finally:
                job.finished_at = time.time()

        thread = threading.Thread(target=_runner, daemon=True)
        thread.start()
        return {"job": self._serialize_job(job)}


def create_server(context: WorkbenchContext, host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    """Create a loopback HTTP server wired to ``context``."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_json(self, payload: dict[str, Any], status: int = HTTPStatus.OK) -> None:
            body = json.dumps(payload, indent=2, sort_keys=True).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _read_json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0:
                return {}
            raw = self.rfile.read(min(length, 1_000_000))
            if not raw:
                return {}
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("JSON body must be an object")
            return data

        def _serve_static(self, raw_path: str) -> None:
            rel = raw_path.lstrip("/") or "index.html"
            if rel.endswith("/"):
                rel += "index.html"
            target = (STATIC_DIR / rel).resolve()
            try:
                target.relative_to(STATIC_DIR.resolve())
            except ValueError:
                self.send_error(HTTPStatus.FORBIDDEN)
                return
            if not target.exists() or not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            content_type, _ = mimetypes.guess_type(str(target))
            data = target.read_bytes()
            if target.name == "index.html":
                data = data.replace(
                    b"</head>",
                    b'<meta name="shrinkray-live" content="1">\n</head>',
                    1,
                )
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path == "/api/state":
                qs = parse_qs(parsed.query)
                req_session = (qs.get("session") or [None])[0]
                try:
                    self._send_json(context.build_state(requested_session=req_session))
                except Exception as exc:  # noqa: BLE001
                    self._send_json({"error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)
                return
            if parsed.path.startswith("/api/jobs/"):
                job_id = parsed.path.rsplit("/", 1)[-1]
                job = context._jobs.get(job_id)
                if not job:
                    self._send_json({"error": "job not found"}, status=HTTPStatus.NOT_FOUND)
                    return
                self._send_json({"job": context._serialize_job(job)})
                return
            self._serve_static(parsed.path)

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            try:
                body = self._read_json_body()
                if parsed.path == "/api/compile":
                    res = context.compile_now(
                        session_id=body.get("session_id"),
                        strict_reads=body.get("strict_reads"),
                    )
                    self._send_json(res)
                elif parsed.path == "/api/verify":
                    res = context.verify_now(session_id=body.get("session_id"))
                    self._send_json(res)
                elif parsed.path == "/api/apply":
                    res = context.apply_now(
                        decision=str(body.get("decision") or ""),
                        candidate_sha256=str(body.get("candidate_sha256") or ""),
                        session_id=body.get("session_id"),
                    )
                    self._send_json(res)
                elif parsed.path == "/api/reset-base":
                    res = context.reset_base_config(session_id=body.get("session_id"))
                    self._send_json(res)
                elif parsed.path == "/api/run":
                    res = context.start_live_job(
                        action=str(body.get("action") or ""),
                        session_id=body.get("session_id"),
                    )
                    self._send_json(res, status=HTTPStatus.ACCEPTED)
                else:
                    self._send_json({"error": "not found"}, status=HTTPStatus.NOT_FOUND)
            except PermissionError as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.FORBIDDEN)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            except RuntimeError as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.CONFLICT)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

    ThreadingHTTPServer.allow_reuse_address = True
    return ThreadingHTTPServer((host, port), Handler)
