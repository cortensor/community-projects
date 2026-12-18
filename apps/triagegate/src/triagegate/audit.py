from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from threading import Lock

from pydantic import ValidationError

from .models import AuditRecord, GateDecision

_INITIAL_HASH = "0" * 64


class AuditLog:
    def __init__(self, path, session_id: str):
        self.path = Path(path)
        self.session_id = session_id
        self._prev_hash = _INITIAL_HASH
        self._lock = Lock()
        self.path.write_bytes(b"")

    def append(
        self, tool_name, args, approval_id, decision: GateDecision, run_id=None,
    ) -> AuditRecord:
        with self._lock:
            record = AuditRecord(
                ts=datetime.now(UTC).isoformat(),
                run_id=run_id,
                session_id=self.session_id,
                tool_name=tool_name,
                args=args,
                approval_id=approval_id,
                decision=decision.decision,
                policy_rule=decision.policy_rule,
                reason=decision.reason,
                prev_hash=self._prev_hash,
            )
            line = record.model_dump_json().encode("utf-8")
            with self.path.open("ab") as stream:
                stream.write(line + b"\n")
            self._prev_hash = sha256(line).hexdigest()
            return record


def read_audit(path) -> list[AuditRecord]:
    with Path(path).open("rb") as stream:
        return [AuditRecord.model_validate_json(line) for line in stream]


def verify_chain(path) -> tuple[bool, int | None]:
    expected_hash = _INITIAL_HASH
    with Path(path).open("rb") as stream:
        for index, raw_line in enumerate(stream):
            line = raw_line.removesuffix(b"\n")
            try:
                record = AuditRecord.model_validate_json(line)
            except ValidationError:
                return False, index
            if record.prev_hash != expected_hash:
                return False, index
            expected_hash = sha256(line).hexdigest()
    return True, None
