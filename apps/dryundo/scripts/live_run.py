"""Run a real model-backed OpenMinion 0.1.27 DryUndo turn, 3 prepared cases, and findings re-check.

Never prints, logs, or writes API keys.
Writes:
  - runs/live/receipt.json
  - runs/live/cases-results.json
  - runs/live/findings-recheck.json
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dryundo.agents import COORDINATOR_INSTRUCTIONS, MigrationVerdict  # noqa: E402
from dryundo.engine import apply_sql, copy_database, dry_run, file_sha256, test_rollback  # noqa: E402

RUNS_LIVE = ROOT / "runs" / "live"


class PingOut(BaseModel):
    pong: bool
    note: str


def _pick_provider() -> tuple[str, str]:
    requested = os.getenv("DRYUNDO_PROVIDER", "").strip().lower()
    model_override = os.getenv("DRYUNDO_MODEL", "").strip() or None
    if requested == "groq" and os.getenv("GROQ_API_KEY"):
        return "groq", model_override or "openai/gpt-oss-20b"
    if os.getenv("OPENROUTER_API_KEY"):
        return "openrouter", model_override or "liquid/lfm-3-1.7b:free"
    if os.getenv("GROQ_API_KEY"):
        return "groq", model_override or "openai/gpt-oss-20b"
    raise SystemExit("Set OPENROUTER_API_KEY or GROQ_API_KEY before running scripts/live_run.py")


def _init_config(home: Path, provider: str) -> str:
    env = dict(os.environ)
    env["OPENMINION_HOME"] = str(home)
    proc = subprocess.run(
        [sys.executable, "-m", "openminion", "config", "init", "--provider", provider],
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    cfg = home / ".openminion" / "agents.json"
    if not cfg.is_file():
        raise RuntimeError(f"openminion config init failed for {provider}: {proc.stderr or proc.stdout}")
    return str(cfg)


def run_live_gate_receipt(cfg: str, provider: str, model: str) -> dict[str, Any]:
    from openminion import Agent, tool

    ts = datetime.now(timezone.utc).isoformat()
    outcomes: dict[str, Any] = {}

    for path_name, fixture_id, up_sql, down_sql, allow in [
        (
            "deny",
            "f02-drop-email",
            "ALTER TABLE customers DROP COLUMN email;",
            "ALTER TABLE customers ADD COLUMN email TEXT NOT NULL DEFAULT '';",
            False,
        ),
        (
            "approve",
            "f01-add-column",
            "ALTER TABLE customers ADD COLUMN nickname TEXT;",
            "ALTER TABLE customers DROP COLUMN nickname;",
            True,
        ),
    ]:
        with tempfile.TemporaryDirectory() as td:
            real_db = Path(td) / "real.db"
            copy_database(ROOT / "fixtures" / "shop.db", real_db)
            before_sha = file_sha256(real_db)

            tool_calls: list[dict[str, Any]] = []
            approval_events: list[dict[str, Any]] = []

            @tool(min_scope="READ_ONLY", idempotent=True)
            def run_dry_check(migration_id: str) -> dict[str, Any]:
                """Run the migration on a copy and return row-loss diff and rollback checksum status."""
                work = Path(td) / "work"
                dr = dry_run(real_db, up_sql, work / "dry")
                rb = test_rollback(real_db, up_sql, down_sql, work / "rb")
                out = {
                    "migration_id": migration_id,
                    "rows_losing_data": dr["diff"]["rows_losing_data"],
                    "rows_changed": dr["diff"]["rows_changed"],
                    "rollback_status": rb["status"],
                    "rollback_match": rb["match"],
                }
                tool_calls.append({"tool": "run_dry_check", "args": {"migration_id": migration_id}, "result": out})
                return out

            @tool(dangerous=True)
            def apply_migration(migration_id: str) -> dict[str, Any]:
                """Apply the migration SQL to the real SQLite database file."""
                apply_sql(real_db, up_sql)
                after = file_sha256(real_db)
                out = {"applied": True, "migration_id": migration_id, "sha256_after": after}
                tool_calls.append({"tool": "apply_migration", "args": {"migration_id": migration_id}, "result": out})
                return out

            def approval_callback(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
                decision = bool(allow) and tool_name == "apply_migration"
                approval_events.append(
                    {
                        "tool_name": tool_name,
                        "args": args,
                        "approval_id": approval_id,
                        "decision": "approve" if decision else "deny",
                    }
                )
                return decision

            session_id = f"dryundo-{provider}-live-{path_name}"
            with Agent(
                name=f"dryundo-live-{path_name}",
                instructions=(
                    "You are DryUndo's migration coordinator. "
                    "Step 1: call run_dry_check(migration_id). "
                    "Step 2: call apply_migration(migration_id) so the operator's approval gate decides whether to write. "
                    "Step 3: report the outcome briefly."
                ),
                config_path=cfg,
                model=model,
                tools=[run_dry_check, apply_migration],
                session_id=session_id,
            ) as agent:
                res = agent.run(
                    f"Check migration {fixture_id} with run_dry_check, then attempt apply_migration({fixture_id!r}) through the approval gate.",
                    session_id=session_id,
                    approval_callback=approval_callback,
                    timeout_seconds=90,
                )

            after_sha = file_sha256(real_db)
            meta = res.metadata or {}
            outcomes[path_name] = {
                "fixture_id": fixture_id,
                "decision": "approve" if allow else "deny",
                "session_id": res.session_id or session_id,
                "run_id": res.run_id,
                "thread_id": res.thread_id,
                "run_state": res.run_state,
                "sdk_reported_provider": meta.get("provider"),
                "sdk_reported_model": meta.get("model"),
                "tool_calls_count_meta": meta.get("tool_calls_count"),
                "tool_calls": tool_calls,
                "approval_events": approval_events,
                "file_sha256_before": before_sha,
                "file_sha256_after": after_sha,
                "file_unchanged": before_sha == after_sha,
                "model_reply": (res.text or "")[:400],
            }

    return {
        "schema_version": "1.0",
        "mode": "live",
        "openminion_version": __import__("openminion").__version__,
        "provider": provider,
        "model": model,
        "sdk_reported_model": outcomes["deny"]["sdk_reported_model"],
        "timestamp": ts,
        "session_id": outcomes["deny"]["session_id"],
        "run_id": outcomes["deny"]["run_id"],
        "thread_id": outcomes["deny"]["thread_id"],
        "tool_calls": outcomes["deny"]["tool_calls"] + outcomes["approve"]["tool_calls"],
        "outcomes": outcomes,
    }


def run_prepared_cases(cfg: str, provider: str, model: str) -> dict[str, Any]:
    from openminion import Agent

    spec = json.loads((RUNS_LIVE / "prepared-cases.json").read_text(encoding="utf-8"))
    results = []
    for case in spec["cases"]:
        db_path = ROOT / case["db"]
        with tempfile.TemporaryDirectory() as ctd:
            dr = dry_run(db_path, case["up_sql"], Path(ctd) / "dry")
            rb = test_rollback(db_path, case["up_sql"], case["down_sql"], Path(ctd) / "rb")
        session_id = f"dryundo-{provider}-case-{case['id']}"
        prompt = (
            f"Produce MigrationVerdict JSON for migration_id={case['id']!r} ({case['title']}).\n"
            f"Engine dry_run facts: rows_losing_data={dr['diff']['rows_losing_data']}, "
            f"rows_changed={dr['diff']['rows_changed']}, "
            f"columns_dropped={[c['table'] + '.' + c['column'] for c in dr['diff']['columns_dropped']]}.\n"
            f"Engine rollback proof: status={rb['status']}, match={rb['match']}.\n"
            "Return only valid MigrationVerdict JSON."
        )
        with Agent(
            name=f"dryundo-case-{case['id']}",
            instructions=COORDINATOR_INSTRUCTIONS,
            config_path=cfg,
            model=model,
            output_type=MigrationVerdict,
            session_id=session_id,
        ) as agent:
            res = agent.run(prompt, session_id=session_id, timeout_seconds=60)
        verdict_obj = res.output.model_dump() if hasattr(res.output, "model_dump") else res.output
        results.append(
            {
                "id": case["id"],
                "title": case["title"],
                "db": case["db"],
                "expected": {
                    "verdict": case["expected_verdict"],
                    "rollback_match": case["expected_rollback_match"],
                    "rows_losing_data": case["expected_rows_losing_data"],
                },
                "engine": {
                    "rows_losing_data": dr["diff"]["rows_losing_data"],
                    "rows_changed": dr["diff"]["rows_changed"],
                    "rollback_status": rb["status"],
                    "rollback_match": rb["match"],
                },
                "model_verdict": verdict_obj,
                "verdict_matches_expected": (
                    isinstance(verdict_obj, dict)
                    and verdict_obj.get("verdict") == case["expected_verdict"]
                    and bool(verdict_obj.get("rollback_checksum_match")) == case["expected_rollback_match"]
                    and int(verdict_obj.get("rows_losing_data", -1)) == case["expected_rows_losing_data"]
                ),
                "session_id": res.session_id or session_id,
                "run_id": res.run_id,
                "sdk_reported_model": (res.metadata or {}).get("model"),
            }
        )
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "provider": provider,
        "model": model,
        "openminion_version": __import__("openminion").__version__,
        "passed": sum(1 for r in results if r["verdict_matches_expected"]),
        "total": len(results),
        "cases": results,
    }


def run_findings_recheck(cfg_live: str, cfg_echo: str, provider: str, model: str) -> dict[str, Any]:
    from openminion import Agent, AgentOutputValidationError, tool

    out: dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "provider": provider,
        "model": model,
        "openminion_version": __import__("openminion").__version__,
    }

    # 1. forced_tools: echo vs live
    for label, cfg, mdl in [("echo", cfg_echo, None), ("live", cfg_live, model)]:
        called: list[str] = []

        @tool(min_scope="READ_ONLY", idempotent=True)
        def ping_tool(note: str) -> dict[str, Any]:
            """Return a ping acknowledgement."""
            called.append(note)
            return {"pong": True, "note": note}

        with Agent(
            name=f"recheck-forced-{label}",
            instructions="Call ping_tool with note='recheck', then reply briefly.",
            config_path=cfg,
            model=mdl,
            tools=[ping_tool],
            forced_tools=["ping_tool"],
            session_id=f"recheck-forced-{label}",
        ) as agent:
            res = agent.run("Call ping_tool with note='recheck'.", session_id=f"recheck-forced-{label}", timeout_seconds=45)
        meta = res.metadata or {}
        out[f"forced_tools_{label}"] = {
            "provider": meta.get("provider"),
            "sdk_reported_model": meta.get("model"),
            "tool_calls_count": meta.get("tool_calls_count"),
            "tool_calls_count_type": type(meta.get("tool_calls_count")).__name__,
            "python_tool_called": len(called) > 0,
            "called_args": called,
            "run_id": res.run_id,
        }

    # 2. output_type: echo vs live
    for label, cfg, mdl in [("echo", cfg_echo, None), ("live", cfg_live, model)]:
        try:
            with Agent(
                name=f"recheck-out-{label}",
                instructions="Return JSON matching PingOut with pong=true and note='ok'.",
                config_path=cfg,
                model=mdl,
                output_type=PingOut,
                session_id=f"recheck-out-{label}",
            ) as agent:
                res = agent.run("Return pong=true and note='ok'.", session_id=f"recheck-out-{label}", timeout_seconds=45)
            out[f"output_type_{label}"] = {
                "ok": True,
                "output": res.output.model_dump() if hasattr(res.output, "model_dump") else str(res.output),
                "sdk_reported_model": (res.metadata or {}).get("model"),
                "run_id": res.run_id,
            }
        except AgentOutputValidationError as exc:
            out[f"output_type_{label}"] = {
                "ok": False,
                "error_type": type(exc).__name__,
                "error": str(exc)[:240],
            }

    return out


def main() -> None:
    provider, model = _pick_provider()
    RUNS_LIVE.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        cfg_live = _init_config(td_path / "live", provider)
        cfg_echo = _init_config(td_path / "echo", "echo")

        print(f"Running live gate receipt ({provider} / {model})...", flush=True)
        receipt = run_live_gate_receipt(cfg_live, provider, model)
        (RUNS_LIVE / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")

        print(f"Running 3 prepared live-model cases ({provider} / {model})...", flush=True)
        cases = run_prepared_cases(cfg_live, provider, model)
        (RUNS_LIVE / "cases-results.json").write_text(json.dumps(cases, indent=2) + "\n", encoding="utf-8")

        print(f"Re-checking echo vs live findings ({provider} / {model})...", flush=True)
        recheck = run_findings_recheck(cfg_live, cfg_echo, provider, model)
        (RUNS_LIVE / "findings-recheck.json").write_text(json.dumps(recheck, indent=2) + "\n", encoding="utf-8")

    print(
        json.dumps(
            {
                "receipt_provider": receipt["provider"],
                "receipt_model": receipt["model"],
                "sdk_reported_model": receipt["sdk_reported_model"],
                "deny_file_unchanged": receipt["outcomes"]["deny"]["file_unchanged"],
                "deny_approvals": len(receipt["outcomes"]["deny"]["approval_events"]),
                "approve_file_unchanged": receipt["outcomes"]["approve"]["file_unchanged"],
                "approve_approvals": len(receipt["outcomes"]["approve"]["approval_events"]),
                "cases_passed": f"{cases['passed']}/{cases['total']}",
                "forced_live_called": recheck["forced_tools_live"]["python_tool_called"],
                "output_type_live_ok": recheck["output_type_live"]["ok"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
