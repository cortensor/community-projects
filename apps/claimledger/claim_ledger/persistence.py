"""Same-directory atomic JSON persistence and JSONL ledger helpers."""

from __future__ import annotations

import fcntl
import json
import os
from pathlib import Path
import tempfile
from typing import Any

from .models import AuditArtifact, LedgerEntry, VerdictStatus, claim_hash, validate_audit


def atomic_write_text(path: str | Path, text: str) -> None:
    """Write UTF-8 text through a sibling temporary file and atomic replace."""

    destination = Path(path).expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, destination)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def atomic_write_json(path: str | Path, value: dict[str, Any]) -> None:
    atomic_write_text(path, json.dumps(value, indent=2, ensure_ascii=True) + "\n")


def load_audit(path: str | Path) -> AuditArtifact:
    artifact_path = Path(path).expanduser().resolve()
    try:
        raw = json.loads(artifact_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read audit {artifact_path}: {exc}") from exc
    try:
        return validate_audit(AuditArtifact.model_validate(raw))
    except Exception as exc:
        raise ValueError(f"invalid audit {artifact_path}: {exc}") from exc


def _ledger_rows(path: Path) -> list[LedgerEntry]:
    if not path.exists():
        return []
    rows = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            rows.append(LedgerEntry.model_validate_json(line))
        except Exception as exc:
            raise ValueError(f"invalid ledger row {line_number} in {path}: {exc}") from exc
    return rows


def append_audit_to_ledger(audit: AuditArtifact, ledger_path: str | Path) -> int:
    """Append verdicts not already present, deduplicated by normalized claim hash."""

    artifact = validate_audit(audit)
    path = Path(ledger_path).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    appended = 0
    with path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            handle.seek(0)
            seen = {row.claim_hash for row in _ledger_rows(path)}
            for verdict in artifact.verdicts:
                digest = claim_hash(verdict.claim)
                if digest in seen:
                    continue
                entry = LedgerEntry(
                    claim_hash=digest,
                    claim=verdict.claim,
                    audit_id=artifact.audit_id,
                    status=VerdictStatus(verdict.status),
                    confidence=verdict.confidence,
                    checked_at=verdict.checked_at,
                    evidence_mode=artifact.evidence_mode,
                )
                handle.write(entry.model_dump_json() + "\n")
                seen.add(digest)
                appended += 1
            handle.flush()
            os.fsync(handle.fileno())
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    return appended


def read_ledger(path: str | Path) -> list[dict[str, Any]]:
    return [row.model_dump(mode="json") for row in _ledger_rows(Path(path).expanduser())]
