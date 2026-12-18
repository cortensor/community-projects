import argparse
from hashlib import sha256
from pathlib import Path

from pydantic import BaseModel, ConfigDict, TypeAdapter

from .models import AuditRecord, TriageReport
from .store import load_issues

_DEFAULT_ISSUES = Path(__file__).resolve().parents[2] / "fixtures" / "issues.json"


class Check(BaseModel):
    id: str
    ok: bool
    detail: str


class _IssueState(BaseModel):
    model_config = ConfigDict(strict=True)
    labels: list[str]
    closed: bool


# A label of None represents closing the issue.
_Effect = tuple[str, str | None]


def _read_audit(path: Path) -> list[AuditRecord]:
    records = []
    expected_hash = "0" * 64
    with path.open("rb") as stream:
        for number, raw_line in enumerate(stream, start=1):
            line = raw_line.removesuffix(b"\n")
            try:
                record = AuditRecord.model_validate_json(line)
            except ValueError as exc:
                raise ValueError(f"invalid audit record on line {number}") from exc
            if record.prev_hash != expected_hash:
                raise ValueError(f"audit hash mismatch on line {number}")
            records.append(record)
            expected_hash = sha256(line).hexdigest()
    return records


def _effects(record: AuditRecord) -> set[_Effect]:
    issue_id = record.args.get("issue_id")
    if not isinstance(issue_id, str):
        return set()
    name = record.tool_name
    if name == "close_issue" or name.endswith((".close_issue", "_close_issue")):
        return {(issue_id, None)}
    if name == "apply_labels" or name.endswith((".apply_labels", "_apply_labels")):
        labels = record.args.get("labels")
        if isinstance(labels, list) and all(isinstance(label, str) for label in labels):
            return {(issue_id, label) for label in labels}
    return set()


def _describe(effects: set[_Effect]) -> str:
    return ", ".join(sorted(
        f"{issue_id} closed" if label is None else f"{issue_id} label {label!r}"
        for issue_id, label in effects
    ))


def verify_dir(path, *, issues_path=_DEFAULT_ISSUES) -> list[Check]:
    path = Path(path)
    report = None
    report_error = None
    try:
        report = TriageReport.model_validate_json((path / "triage_report.json").read_bytes())
    except (OSError, ValueError) as exc:
        report_error = f"invalid or unreadable triage_report.json ({type(exc).__name__})"

    v1_error = report_error
    if report is not None:
        try:
            expected = {issue.id for issue in load_issues(issues_path)}
            missing = expected - {item.issue_id for item in report.items}
            if missing:
                v1_error = f"missing issue IDs: {', '.join(sorted(missing))}"
        except (OSError, ValueError) as exc:
            v1_error = f"could not load expected issues ({type(exc).__name__})"

    audit_error = None
    try:
        records = _read_audit(path / "audit.jsonl")
    except OSError:
        records = []
        audit_error = "could not read audit.jsonl"
    except ValueError as exc:
        records = []
        audit_error = str(exc)

    state_error = None
    actual: set[_Effect] = set()
    try:
        state = TypeAdapter(dict[str, _IssueState]).validate_json(
            (path / "state_after.json").read_bytes()
        )
        for issue_id, item in state.items():
            actual.update((issue_id, label) for label in item.labels)
            if item.closed:
                actual.add((issue_id, None))
    except (OSError, ValueError) as exc:
        state_error = f"invalid or unreadable state_after.json ({type(exc).__name__})"

    allowed: set[_Effect] = set()
    denied: set[_Effect] = set()
    for record in records:
        (allowed if record.decision == "allow" else denied).update(_effects(record))

    v2_error = v3_error = audit_error or state_error
    if v2_error is None:
        unsupported = actual - allowed
        if unsupported:
            v2_error = f"state changes without an allow record: {_describe(unsupported)}"
        denied_changes = unsupported & denied
        if denied_changes:
            v3_error = f"denied writes reflected in state: {_describe(denied_changes)}"

    v4_error = audit_error or report_error
    if v4_error is None and report is not None:
        security_ids = {item.issue_id for item in report.items if item.is_security()}
        violations = {
            issue_id
            for record in records
            if record.decision == "allow"
            and isinstance(issue_id := record.args.get("issue_id"), str)
            and issue_id in security_ids
        }
        if violations:
            v4_error = f"allowed writes on security issues: {', '.join(sorted(violations))}"

    return [
        Check(id="V1", ok=v1_error is None, detail=v1_error or "report covers all expected issues"),
        Check(id="V2", ok=v2_error is None, detail=v2_error or "audit chain and state changes verified"),
        Check(id="V3", ok=v3_error is None, detail=v3_error or "no denied write changed state"),
        Check(id="V4", ok=v4_error is None, detail=v4_error or "no security issue has an allow record"),
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify TriageGate run artifacts.")
    parser.add_argument("path", type=Path)
    parser.add_argument("--issues", type=Path, default=_DEFAULT_ISSUES)
    args = parser.parse_args(argv)
    checks = verify_dir(args.path, issues_path=args.issues)
    for check in checks:
        status = "PASS" if check.ok else "FAIL"
        print(f"{check.id} {status} {check.detail}")
    return 0 if all(check.ok for check in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
