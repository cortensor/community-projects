"""Orchestrate copies, proofs, the approval gate, and receipts."""

from __future__ import annotations

import os
import re
import shutil
import threading
import uuid
from pathlib import Path
from typing import Any

from dryundo.catalog import get_case, list_cases, shop_db
from dryundo.engine import (
    SqlFailed,
    SqlRejected,
    apply_sql,
    checksum,
    copy_database,
    dry_run,
    file_sha256,
    reject_unsafe_sql,
    test_rollback,
)
from dryundo.providers import detect_mode
from dryundo.receipts import Ledger
from dryundo.replay import build_verdict
from dryundo.stamp import EchoStamp

_apply_grant = threading.local()


class DryUndoError(ValueError):
    pass


def _new_id(prefix: str) -> str:
    return prefix + uuid.uuid4().hex[:12]


class Service:
    max_projects_per_token = 40
    max_projects = 200
    max_migrations_per_project = 80
    max_workspace_bytes = 64 * 1024 * 1024

    def __init__(
        self,
        workspace: Path,
        *,
        echo: bool = False,
        mode: dict[str, Any] | None = None,
    ) -> None:
        self.workspace = Path(workspace)
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.ledger = Ledger(self.workspace / "ledger.db")
        self.mode = mode or detect_mode()
        self.echo_enabled = echo and self.mode.get("mode") != "live"
        self.stamp = EchoStamp(self.workspace / "omhome") if self.echo_enabled else None
        self._lock = threading.Lock()

    def health(self) -> dict[str, Any]:
        version = None
        try:
            import openminion

            version = openminion.__version__
        except Exception:
            version = None
        return {
            "name": "DryUndo",
            "version": "0.1.0",
            "mode": self.mode.get("mode"),
            "provider": self.mode.get("provider"),
            "model": self.mode.get("model"),
            "live_ready": bool(self.mode.get("live_ready")),
            "openminion": version,
            "echo_stamp": self.echo_enabled,
            "reason": self.mode.get("reason"),
        }

    def fixtures(self) -> dict[str, Any]:
        return {"cases": list_cases()}

    def create_project(self, rules: list[str] | None = None, *, demo_token: str = "local") -> dict[str, Any]:
        cleaned = _clean_rules(rules or [])
        token = _clean_token(demo_token)
        self._assert_project_quota(token)
        project_id = _new_id("p")
        provider = str(self.mode.get("provider") or "echo")
        session_id = f"dryundo-{provider}-{project_id}"
        project_dir = self.workspace / "projects" / project_id
        real = project_dir / "real.db"
        copy_database(shop_db(), real)
        file_hash = file_sha256(real)
        logical = checksum(real)["overall"]
        stamp_info = self._stamp(
            session_id,
            "DryUndo project opened. Rules: " + ("; ".join(cleaned) if cleaned else "(none)"),
        )
        if stamp_info.get("ok") and stamp_info.get("session_id"):
            session_id = str(stamp_info["session_id"])
        try:
            self._assert_project_quota(token)
        except DryUndoError:
            shutil.rmtree(project_dir, ignore_errors=True)
            raise
        self.ledger.create_project(
            project_id=project_id,
            demo_token=token,
            session_id=session_id,
            provider=provider,
            db_path=str(real),
            rules=cleaned,
            file_sha256=file_hash,
            logical_sha256=logical,
        )
        self.ledger.add_trace(
            project_id=project_id,
            migration_id=None,
            kind="project_opened",
            payload={
                "session_id": session_id,
                "rules": cleaned,
                "file_sha256": file_hash,
                "logical_sha256": logical,
                "echo": _public_stamp(stamp_info),
                "mode": self.mode.get("mode"),
            },
        )
        return self.project_view(project_id, demo_token=token)

    def add_rule(self, project_id: str, rule: str, *, demo_token: str = "local") -> dict[str, Any]:
        self._project(project_id, demo_token)
        cleaned = _clean_rules([rule])
        if not cleaned:
            raise DryUndoError("Rule is empty")
        try:
            rules = self.ledger.add_rule(project_id, cleaned[0])
        except KeyError as exc:
            raise DryUndoError("Unknown project") from exc
        self.ledger.add_trace(
            project_id=project_id,
            migration_id=None,
            kind="rule_remembered",
            payload={"rule": cleaned[0], "rules": rules},
        )
        return self.project_view(project_id, demo_token=demo_token)

    def project_view(self, project_id: str, *, demo_token: str = "local") -> dict[str, Any]:
        project = self._project(project_id, demo_token)
        return {
            "project_id": project["project_id"],
            "session_id": project["session_id"],
            "provider": project["provider"],
            "rules": project["rules"],
            "file_sha256": project["file_sha256"],
            "logical_sha256": project["logical_sha256"],
            "created_at": project["created_at"],
            "receipts": self.ledger.receipts_for(project_id),
            "mode": self.mode.get("mode"),
        }

    def run_dry(
        self,
        project_id: str,
        *,
        fixture_id: str | None,
        up_sql: str | None,
        down_sql: str | None,
        demo_token: str = "local",
    ) -> dict[str, Any]:
        project = self._project(project_id, demo_token)
        self._assert_migration_quota(project_id)
        if fixture_id:
            try:
                case = get_case(fixture_id)
            except KeyError as exc:
                raise DryUndoError("Unknown fixture") from exc
            up = case["up_sql"]
            down = case["down_sql"]
            label = case["id"]
        else:
            if not up_sql:
                raise DryUndoError("Provide a fixture_id or up_sql")
            try:
                up = reject_unsafe_sql(up_sql)
                down = reject_unsafe_sql(down_sql) if down_sql and down_sql.strip() else ""
            except SqlRejected as exc:
                raise DryUndoError(str(exc)) from exc
            label = None
        migration_id = _new_id("m")
        work = self.workspace / "projects" / project_id / "work" / migration_id
        real = Path(project["db_path"])
        try:
            probed = dry_run(real, up, work)
            if probed["ok"]:
                rollback = test_rollback(real, up, down, work)
                up_error = None
            else:
                rollback = {
                    "status": "UP_FAILED",
                    "match": False,
                    "error": probed["error"],
                    "checksum_original": probed["checksum_before"],
                    "checksum_restored": None,
                }
                up_error = probed["error"]
        finally:
            shutil.rmtree(work, ignore_errors=True)
        verdict = build_verdict(
            migration_id=migration_id,
            diff=probed["diff"],
            rollback=rollback,
            up_error=up_error,
            rules=list(project["rules"]),
        )
        report = {
            "project_id": project_id,
            "session_id": project["session_id"],
            "migration_id": migration_id,
            "fixture_id": label,
            "mode": self.mode.get("mode"),
            "up_sql": up,
            "down_sql": down,
            "down_author": "replay",
            "dry_run_ok": bool(probed["ok"]),
            "checksum_before": probed["checksum_before"],
            "checksum_after": probed["checksum_after"],
            "diff": probed["diff"],
            "rollback": _public_rollback(rollback),
            "verdict": verdict,
            "file_sha256": file_sha256(real),
        }
        self.ledger.save_migration(
            migration_id=migration_id,
            project_id=project_id,
            fixture_id=label,
            up_sql=up,
            down_sql=down,
            report=report,
        )
        self.ledger.add_trace(
            project_id=project_id,
            migration_id=migration_id,
            kind="dry_run",
            payload={
                "fixture_id": label,
                "verdict": verdict["verdict"],
                "rollback": rollback["status"],
                "rows_losing_data": verdict["rows_losing_data"],
                "cited_rules": verdict["cited_rules"],
                "down_author": "replay",
                "checksum_before": probed["checksum_before"]["overall"],
                "checksum_after": None
                if not probed["checksum_after"]
                else probed["checksum_after"]["overall"],
                "rollback_restored": None
                if not rollback.get("checksum_restored")
                else rollback["checksum_restored"]["overall"],
            },
        )
        return report

    def request_apply(self, project_id: str, migration_id: str, *, demo_token: str = "local") -> dict[str, Any]:
        project = self._project(project_id, demo_token)
        migration = self._migration(migration_id, project_id)
        if not migration["report"].get("dry_run_ok"):
            raise DryUndoError("The up-migration failed on the copy. There is nothing to apply.")
        approval_id = _new_id("a")
        self.ledger.create_approval(
            approval_id=approval_id,
            project_id=project_id,
            migration_id=migration_id,
            tool_name="apply_migration",
        )
        real = Path(project["db_path"])
        payload = {
            "approval_id": approval_id,
            "status": "pending",
            "tool_name": "apply_migration",
            "project_id": project_id,
            "migration_id": migration_id,
            "session_id": project["session_id"],
            "file_sha256": file_sha256(real),
            "mode": self.mode.get("mode"),
            "verdict": migration["report"]["verdict"]["verdict"],
        }
        self.ledger.add_trace(
            project_id=project_id,
            migration_id=migration_id,
            kind="approval_requested",
            payload=payload,
        )
        return payload

    def resolve(self, approval_id: str, decision: str, *, demo_token: str = "local") -> dict[str, Any]:
        if decision not in {"approve", "deny"}:
            raise DryUndoError("decision must be approve or deny")
        existing = self.ledger.get_approval(approval_id)
        if existing is None:
            raise DryUndoError("That approval is not pending")
        # Check the demo token before the claim, so a wrong caller cannot burn it.
        self._project(existing["project_id"], demo_token)
        if existing.get("result"):
            return existing["result"]
        claimed = self.ledger.claim_approval(approval_id, decision)
        if claimed is None:
            again = self.ledger.get_approval(approval_id)
            if again and again.get("result"):
                return again["result"]
            raise DryUndoError("That approval is not pending")
        project = self._project(claimed["project_id"], demo_token)
        migration = self._migration(claimed["migration_id"], claimed["project_id"])
        if claimed["tool_name"] != "apply_migration":
            decision = "deny"
        real = Path(project["db_path"])
        before_file = file_sha256(real)
        before_logical = checksum(real)["overall"]
        note = ""
        try:
            if decision == "deny":
                after_file = file_sha256(real)
                after_logical = checksum(real)["overall"]
            else:
                apply_sql(real, migration["up_sql"])
                after_file = file_sha256(real)
                after_logical = checksum(real)["overall"]
                self.ledger.update_project_hashes(
                    project["project_id"],
                    file_sha256=after_file,
                    logical_sha256=after_logical,
                )
        except (SqlFailed, SqlRejected) as exc:
            after_file = file_sha256(real)
            after_logical = checksum(real)["overall"]
            decision = "error"
            note = str(exc)
        stamp_info = self._stamp(
            project["session_id"],
            f"Decision {decision} for migration {migration['migration_id']}.",
        )
        openminion_ids = bool(stamp_info.get("ok") and stamp_info.get("run_id"))
        if openminion_ids:
            run_id = str(stamp_info["run_id"])
            thread_id = str(stamp_info.get("thread_id") or "")
            session_id = str(stamp_info.get("session_id") or project["session_id"])
            provider = str(stamp_info.get("provider") or "echo")
            model = stamp_info.get("model")
        else:
            run_id = "replay-" + uuid.uuid4().hex[:16]
            thread_id = "replay-" + project["session_id"]
            session_id = project["session_id"]
            provider = "replay"
            model = None
            if stamp_info.get("error"):
                note = (note + " " if note else "") + f"OpenMinion stamp failed: {stamp_info['error']}"
        receipt = self.ledger.add_receipt(
            {
                "project_id": project["project_id"],
                "migration_id": migration["migration_id"],
                "decision": decision,
                "mode": str(self.mode.get("mode")),
                "session_id": session_id,
                "run_id": run_id,
                "thread_id": thread_id,
                "approval_id": approval_id,
                "provider": provider,
                "model": model if isinstance(model, str) else None,
                "file_sha256_before": before_file,
                "file_sha256_after": after_file,
                "logical_sha256_before": before_logical,
                "logical_sha256_after": after_logical,
                "file_unchanged": before_file == after_file,
                "openminion_ids": openminion_ids,
                "note": note.strip(),
            }
        )
        # Deny must report byte equality explicitly, even if a later logical read differed.
        if decision == "deny":
            receipt["file_unchanged"] = before_file == after_file
        result = {
            "approval_id": approval_id,
            "decision": decision,
            "project_id": project["project_id"],
            "migration_id": migration["migration_id"],
            "session_id": session_id,
            "file_sha256_before": before_file,
            "file_sha256_after": after_file,
            "file_unchanged": before_file == after_file,
            "logical_sha256_before": before_logical,
            "logical_sha256_after": after_logical,
            "logical_unchanged": before_logical == after_logical,
            "receipt": receipt,
            "openminion": _public_stamp(stamp_info),
        }
        self.ledger.finish_approval(approval_id, result)
        self.ledger.add_trace(
            project_id=project["project_id"],
            migration_id=migration["migration_id"],
            kind="approval_decided",
            payload={
                "decision": decision,
                "file_unchanged": result["file_unchanged"],
                "file_sha256_before": before_file,
                "file_sha256_after": after_file,
                "openminion_ids": openminion_ids,
                "run_id": run_id,
                "thread_id": thread_id,
                "session_id": session_id,
            },
        )
        return result

    def traces(self, project_id: str, *, demo_token: str = "local") -> dict[str, Any]:
        self._project(project_id, demo_token)
        return {"project_id": project_id, "events": self.ledger.traces_for(project_id)}

    def tool_inspect_schema(self, project_id: str) -> dict[str, Any]:
        project = self._project_record(project_id)
        sums = checksum(Path(project["db_path"]))
        return {
            "project_id": project_id,
            "tables": sorted(sums["tables"]),
            "overall": sums["overall"],
        }

    def tool_dry_run(self, project_id: str, migration_id: str) -> dict[str, Any]:
        migration = self._migration(migration_id, project_id)
        verdict = migration["report"]["verdict"]
        return {
            "project_id": project_id,
            "migration_id": migration_id,
            "ok": migration["report"]["dry_run_ok"],
            "verdict": verdict["verdict"],
            "rows_losing_data": verdict["rows_losing_data"],
            "rollback_status": verdict["rollback_status"],
        }

    def tool_diff(self, project_id: str, migration_id: str) -> dict[str, Any]:
        migration = self._migration(migration_id, project_id)
        diff = migration["report"].get("diff") or {}
        return {
            "project_id": project_id,
            "migration_id": migration_id,
            "rows_losing_data": diff.get("rows_losing_data", 0),
            "rows_changed": diff.get("rows_changed", 0),
            "rows_deleted": diff.get("rows_deleted", 0),
            "columns_dropped": diff.get("columns_dropped", []),
            "fk_violations": diff.get("fk_violations", 0),
        }

    def tool_test_rollback(self, project_id: str, migration_id: str, down_sql: str) -> dict[str, Any]:
        project = self._project_record(project_id)
        migration = self._migration(migration_id, project_id)
        try:
            down = reject_unsafe_sql(down_sql)
        except SqlRejected as exc:
            return {"ok": False, "error": str(exc)}
        work = self.workspace / "projects" / project_id / "work" / (migration_id + "-tool")
        try:
            result = test_rollback(Path(project["db_path"]), migration["up_sql"], down, work)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        return {
            "ok": True,
            "status": result["status"],
            "match": result["match"],
            "error": result["error"],
        }

    def tool_apply(self, project_id: str, migration_id: str) -> dict[str, Any]:
        grant = getattr(_apply_grant, "ok", None)
        if grant != (project_id, migration_id):
            return {"ok": False, "error": "apply_migration was not approved for this call"}
        migration = self._migration(migration_id, project_id)
        real = Path(self._project_record(project_id)["db_path"])
        before = file_sha256(real)
        apply_sql(real, migration["up_sql"])
        after = file_sha256(real)
        _apply_grant.ok = None
        return {
            "ok": True,
            "project_id": project_id,
            "migration_id": migration_id,
            "file_changed": before != after,
        }

    def _stamp(self, session_id: str, message: str) -> dict[str, Any]:
        if self.stamp is None:
            return {"ok": False, "skipped": True}
        with self._lock:
            return self.stamp.turn(session_id, message)

    def _project_record(self, project_id: str) -> dict[str, Any]:
        project = self.ledger.get_project(project_id)
        if project is None:
            raise DryUndoError("Unknown project")
        return project

    def _assert_project_quota(self, demo_token: str) -> None:
        if self.ledger.count_projects(demo_token) >= self.max_projects_per_token:
            raise DryUndoError(
                "This session already has the maximum number of projects. "
                "Open a fresh page to start another session."
            )
        if self.ledger.count_projects() >= self.max_projects:
            raise DryUndoError("The workspace is full. Start again after a restart.")
        if _directory_bytes(self.workspace) >= self.max_workspace_bytes:
            raise DryUndoError("The workspace is full. Start again after a restart.")

    def _assert_migration_quota(self, project_id: str) -> None:
        if self.ledger.count_migrations(project_id) >= self.max_migrations_per_project:
            raise DryUndoError("This project already has the maximum number of migration proofs.")
        if _directory_bytes(self.workspace) >= self.max_workspace_bytes:
            raise DryUndoError("The workspace is full. Start again after a restart.")

    def _project(self, project_id: str, demo_token: str = "local") -> dict[str, Any]:
        project = self._project_record(project_id)
        if project.get("demo_token") != _clean_token(demo_token):
            raise DryUndoError("Unknown project")
        return project

    def _migration(self, migration_id: str, project_id: str) -> dict[str, Any]:
        migration = self.ledger.get_migration(migration_id)
        if migration is None or migration["project_id"] != project_id:
            raise DryUndoError("Unknown migration")
        return migration


def grant_apply(project_id: str, migration_id: str) -> None:
    """Called by a live approval callback immediately before it returns True."""

    _apply_grant.ok = (project_id, migration_id)


def _directory_bytes(root: Path) -> int:
    total = 0
    if not root.exists():
        return 0
    for dirpath, _dirnames, filenames in os.walk(root, followlinks=False):
        for name in filenames:
            path = Path(dirpath) / name
            if path.is_symlink():
                continue
            try:
                total += path.stat().st_size
            except OSError:
                continue
    return total


def _clean_token(token: str) -> str:
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{4,80}", token):
        raise DryUndoError("Missing demo session")
    return token


def _clean_rules(rules: list[str]) -> list[str]:
    cleaned = []
    for rule in rules:
        if not isinstance(rule, str):
            continue
        text = " ".join(rule.split())
        if not text:
            continue
        if len(text) > 400:
            raise DryUndoError("Rule is too long")
        cleaned.append(text)
        if len(cleaned) > 20:
            raise DryUndoError("Too many rules")
    return cleaned


def _public_rollback(rollback: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": rollback.get("status"),
        "match": bool(rollback.get("match")),
        "error": rollback.get("error"),
        "checksum_original": rollback.get("checksum_original"),
        "checksum_restored": rollback.get("checksum_restored"),
    }


def _public_stamp(stamp_info: dict[str, Any]) -> dict[str, Any]:
    if not stamp_info:
        return {"ok": False}
    return {
        "ok": bool(stamp_info.get("ok")),
        "skipped": bool(stamp_info.get("skipped")),
        "provider": stamp_info.get("provider"),
        "model": stamp_info.get("model"),
        "run_id": stamp_info.get("run_id"),
        "session_id": stamp_info.get("session_id"),
        "thread_id": stamp_info.get("thread_id"),
        "tool_calls_count": stamp_info.get("tool_calls_count"),
        "text": stamp_info.get("text"),
        "error": stamp_info.get("error"),
        "note": (
            "Echo provider stamp. It does not call tools and did not write the verdict."
            if stamp_info.get("ok")
            else None
        ),
    }
