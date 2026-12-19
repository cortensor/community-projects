"""Write committed traces from a real SQLite run and an OpenMinion echo stamp.

Echo is not a reasoning model. The file says so. No API key is read or stored.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dryundo.service import Service  # noqa: E402

REPLAY = {
    "mode": "replay",
    "provider": "echo",
    "runtime_provider": "echo",
    "model": None,
    "live_ready": False,
}
RULE = "never drop a column that still has data"


def _slim(report: dict) -> dict:
    diff = report.get("diff") or {}
    return {
        "fixture_id": report.get("fixture_id"),
        "migration_id": report.get("migration_id"),
        "session_id": report.get("session_id"),
        "mode": report.get("mode"),
        "down_author": report.get("down_author"),
        "dry_run_ok": report.get("dry_run_ok"),
        "verdict": report.get("verdict"),
        "rollback_status": (report.get("rollback") or {}).get("status"),
        "rollback_match": (report.get("rollback") or {}).get("match"),
        "checksum_before": (report.get("checksum_before") or {}).get("overall"),
        "checksum_after": (report.get("checksum_after") or {}).get("overall"),
        "checksum_restored": ((report.get("rollback") or {}).get("checksum_restored") or {}).get("overall"),
        "rows_losing_data": (diff or {}).get("rows_losing_data"),
        "columns_dropped": (diff or {}).get("columns_dropped"),
        "fk_violations": (diff or {}).get("fk_violations"),
        "samples": (diff or {}).get("samples"),
    }


def capture_sqlite(echo: bool) -> dict:
    workspace = Path(tempfile.mkdtemp(prefix="dryundo-trace-"))
    service = Service(workspace, echo=echo, mode=dict(REPLAY))
    project = service.create_project([RULE])
    drop = service.run_dry(project["project_id"], fixture_id="f02-drop-email", up_sql=None, down_sql=None)
    pending = service.request_apply(project["project_id"], drop["migration_id"])
    denied = service.resolve(pending["approval_id"], "deny")
    follow = service.run_dry(project["project_id"], fixture_id="f07-drop-note-body", up_sql=None, down_sql=None)
    other = service.create_project([RULE])
    split = service.run_dry(other["project_id"], fixture_id="f03-split-name", up_sql=None, down_sql=None)
    approved_pending = service.request_apply(other["project_id"], split["migration_id"])
    approved = service.resolve(approved_pending["approval_id"], "approve")
    broken = service.run_dry(project["project_id"], fixture_id="s16-broken-rollback", up_sql=None, down_sql=None)
    return {
        "label": "real SQLite execution with the deterministic replay author",
        "echo_stamp_enabled": echo,
        "openminion_note": (
            "When echo_stamp_enabled is true, session_id, run_id, and thread_id on the "
            "receipts come from openminion.Agent.run against the echo provider. Echo does "
            "not call tools and did not write the verdict. The checksums, diffs, and "
            "file hashes are from SQLite."
        ),
        "rule": RULE,
        "email_drop": _slim(drop),
        "deny": {
            "decision": denied["decision"],
            "file_unchanged": denied["file_unchanged"],
            "file_sha256_before": denied["file_sha256_before"],
            "file_sha256_after": denied["file_sha256_after"],
            "logical_unchanged": denied["logical_unchanged"],
            "receipt": denied["receipt"],
            "openminion": denied["openminion"],
        },
        "follow_up": _slim(follow),
        "same_session": drop["session_id"] == follow["session_id"],
        "split_name": _slim(split),
        "approve": {
            "decision": approved["decision"],
            "file_unchanged": approved["file_unchanged"],
            "logical_sha256_before": approved["logical_sha256_before"],
            "logical_sha256_after": approved["logical_sha256_after"],
            "receipt": approved["receipt"],
            "openminion": approved["openminion"],
        },
        "broken_rollback": _slim(broken),
    }


def capture_doctor() -> None:
    home = Path(tempfile.mkdtemp(prefix="dryundo-doctor-"))
    env = os.environ.copy()
    env["OPENMINION_HOME"] = str(home)
    subprocess.run(
        [sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"],
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    out = ROOT / "runs" / "doctor"
    out.mkdir(parents=True, exist_ok=True)
    completed = subprocess.run(
        [sys.executable, "-m", "openminion", "doctor", "--json"],
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        (out / "doctor-error.txt").write_text(completed.stderr or completed.stdout, encoding="utf-8")
        return
    payload = json.loads(completed.stdout)
    blob = completed.stdout
    for needle in ("sk-", "gsk_"):
        if needle in blob:
            raise SystemExit(f"refusing to write doctor output containing {needle}")
    compact = {
        "summary": payload.get("summary"),
        "checks": [
            {
                "id": check.get("id"),
                "status": check.get("status"),
                "severity": check.get("severity"),
                "message": check.get("message"),
            }
            for check in payload.get("checks", [])
        ],
        "note": "Compact doctor --json for the echo profile. No provider key was configured. --check-turn was run separately.",
    }
    (out / "doctor.json").write_text(json.dumps(compact, indent=2) + "\n", encoding="utf-8")
    turn = subprocess.run(
        [sys.executable, "-m", "openminion", "doctor", "--check-turn", "--message", "doctor ping", "--json"],
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    if turn.returncode == 0:
        turn_payload = json.loads(turn.stdout)
        smoke = next(
            (check for check in turn_payload.get("checks", []) if check.get("id") == "agent.turn_smoke"),
            None,
        )
        (out / "doctor-check-turn.json").write_text(
            json.dumps({"summary": turn_payload.get("summary"), "agent.turn_smoke": smoke}, indent=2) + "\n",
            encoding="utf-8",
        )


def main() -> None:
    trace = capture_sqlite(echo=True)
    dest = ROOT / "runs" / "e2e"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "replay-trace.json").write_text(json.dumps(trace, indent=2) + "\n", encoding="utf-8")
    print("echo deny ids", trace["deny"]["openminion"])
    print("same session", trace["same_session"])
    print("approve unchanged", trace["approve"]["file_unchanged"])
    capture_doctor()
    print("doctor written")


if __name__ == "__main__":
    main()
