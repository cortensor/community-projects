"""Local, approval-gated issue-triage workflow."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

from pydantic import ValidationError

from .classifier import Classifier
from .memory import MemoryItem, TriageMemory, fingerprint
from .models import (
    ApprovalState,
    InvalidIssue,
    IssueRecord,
    OutboxRecord,
    QuarantineKind,
    QuarantineRecord,
    ScanSummary,
    TriageProposal,
)


class TriageWorkflow:
    """Scan an inbox, stage decisions, and finalize only approved work.

    Directory contract (all local files):
    - ``inbox``: synthetic ``*.json`` issue reports.
    - ``pending``: proposals waiting for a human decision.
    - ``outbox``: approved or explicitly rejected finalized records.
    - ``quarantine``: durable error records for issues that could not be
      processed (malformed input or classifier failure).  A quarantined
      issue never crashes the scan and never reaches the approval gate.
    - ``memory_path``: finalized issues used by later duplicate checks.

    Re-scan semantics: a re-scan processes only new or changed work.
    Unchanged finalized issues are skipped; a *changed* report under an
    already-finalized ID is flagged in the summary (``changed_finalized``)
    but the maintainer decision stands.  A changed report whose proposal
    is still pending is re-classified and the proposal re-staged
    (``restaged_changed``).
    """

    def __init__(
        self,
        *,
        inbox_dir: Path,
        pending_dir: Path,
        outbox_dir: Path,
        memory_path: Path,
        classifier: Classifier,
        quarantine_dir: Path | None = None,
    ) -> None:
        self.inbox_dir = inbox_dir
        self.pending_dir = pending_dir
        self.outbox_dir = outbox_dir
        self.quarantine_dir = quarantine_dir or (pending_dir.parent / "quarantine")
        self.memory = TriageMemory(memory_path)
        self.classifier = classifier
        for directory in (
            self.inbox_dir,
            self.pending_dir,
            self.outbox_dir,
            self.quarantine_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)
        self.memory.path.parent.mkdir(parents=True, exist_ok=True)

    # ---------- scanning ----------

    def load_inbox(self) -> tuple[list[tuple[Path, IssueRecord]], list[InvalidIssue]]:
        valid: list[tuple[Path, IssueRecord]] = []
        invalid: list[InvalidIssue] = []
        for path in sorted(self.inbox_dir.glob("*.json")):
            try:
                issue = IssueRecord.model_validate_json(
                    path.read_text(encoding="utf-8")
                )
            except (OSError, ValidationError, ValueError) as exc:
                invalid.append(
                    InvalidIssue(
                        source_file=str(path),
                        error=" | ".join(str(exc).splitlines()),
                    )
                )
            else:
                valid.append((path, issue))
        return valid, invalid

    def pending_proposals(self) -> list[TriageProposal]:
        proposals: list[TriageProposal] = []
        for path in sorted(self.pending_dir.glob("*.json")):
            proposals.append(
                TriageProposal.model_validate_json(path.read_text(encoding="utf-8"))
            )
        return proposals

    # ---------- main operations ----------

    def scan(
        self,
        *,
        approve_all: bool = False,
        approve_ids: Iterable[str] = (),
        reject_ids: Iterable[str] = (),
    ) -> ScanSummary:
        """Classify new/changed issues and apply the explicit approval gate."""

        approved = set(approve_ids)
        rejected = set(reject_ids)
        if approved & rejected:
            overlap = ", ".join(sorted(approved & rejected))
            raise ValueError(f"issues cannot be both approved and rejected: {overlap}")

        valid, invalid = self.load_inbox()
        summary = ScanSummary(
            scanned_files=len(valid) + len(invalid),
            valid_issues=len(valid),
            invalid_issues=invalid,
        )
        for bad in invalid:
            record = QuarantineRecord(
                source_file=bad.source_file,
                kind=QuarantineKind.INVALID_ISSUE,
                error=bad.error,
            )
            path = self._write_quarantine(record)
            summary.quarantined.append(path.name)

        pending_by_id = {
            proposal.issue.issue_id: proposal
            for proposal in self.pending_proposals()
        }
        memory_by_id = {item.issue_id: item for item in self.memory.items}
        run_items: list[MemoryItem] = []

        for source_path, issue in valid:
            issue_fingerprint = fingerprint(issue.title, issue.body)

            finalized_item = memory_by_id.get(issue.issue_id)
            if finalized_item is not None:
                if finalized_item.content_fingerprint == issue_fingerprint:
                    summary.skipped_finalized.append(issue.issue_id)
                else:
                    # Same ID, different content, already decided: flag it
                    # for a human; the finalized decision is not reopened.
                    summary.changed_finalized.append(issue.issue_id)
                continue

            proposal: TriageProposal | None = None
            restaged = False
            existing = pending_by_id.get(issue.issue_id)
            if existing is not None:
                existing_fingerprint = fingerprint(
                    existing.issue.title, existing.issue.body
                )
                if existing_fingerprint == issue_fingerprint:
                    proposal = existing
                else:
                    restaged = True

            if proposal is None:
                candidates = self.memory.find_candidates(
                    issue, extra_items=run_items
                )
                try:
                    decision = self.classifier.classify(issue, candidates)
                except Exception as exc:  # one bad issue must not kill the scan
                    error = f"{type(exc).__name__}: {exc}"
                    summary.classification_errors.append(
                        InvalidIssue(source_file=str(source_path), error=error)
                    )
                    record = QuarantineRecord(
                        source_file=str(source_path),
                        issue_id=issue.issue_id,
                        kind=QuarantineKind.CLASSIFICATION_FAILURE,
                        error=error,
                    )
                    path = self._write_quarantine(record)
                    summary.quarantined.append(path.name)
                    continue

                # The deterministic memory result is retained even if a
                # model omits duplicate_of.  This is a local consistency
                # rule, documented in the README.
                if candidates and decision.duplicate_of is None:
                    best = candidates[0]
                    decision = decision.model_copy(
                        update={
                            "duplicate_of": best.issue_id,
                            "duplicate_confidence": max(
                                decision.duplicate_confidence, best.similarity
                            ),
                        }
                    )

                proposal = TriageProposal(
                    issue=issue,
                    decision=decision,
                    duplicate_candidates=candidates,
                    source_file=str(source_path),
                )
                run_items.append(self.memory.as_memory_item(issue, decision))
                if restaged:
                    summary.restaged_changed.append(issue.issue_id)

            if approve_all or issue.issue_id in approved:
                self.finalize(proposal, ApprovalState.APPROVED)
                summary.approved_written.append(issue.issue_id)
            elif issue.issue_id in rejected:
                self.finalize(proposal, ApprovalState.REJECTED)
                summary.rejected_written.append(issue.issue_id)
            else:
                if proposal is not existing:
                    self._write_pending(proposal)
                    summary.proposals_written.append(issue.issue_id)
                # An unchanged, still-pending proposal is left exactly as
                # it was and is not reported as newly staged.

        return summary

    def rescan(self) -> ScanSummary:
        """Scheduled entry point: stage new work, never approve anything."""

        return self.scan()

    def finalize_from_pending(
        self, issue_id: str, *, approve: bool
    ) -> OutboxRecord:
        path = self.pending_dir / f"{issue_id}.json"
        if not path.exists():
            raise FileNotFoundError(f"no pending proposal for {issue_id}: {path}")
        proposal = TriageProposal.model_validate_json(
            path.read_text(encoding="utf-8")
        )
        return self.finalize(
            proposal,
            ApprovalState.APPROVED if approve else ApprovalState.REJECTED,
        )

    # ---------- persistence helpers ----------

    def _write_pending(self, proposal: TriageProposal) -> Path:
        path = self.pending_dir / f"{proposal.issue.issue_id}.json"
        path.write_text(
            proposal.model_dump_json(indent=2) + "\n", encoding="utf-8"
        )
        return path

    def _write_quarantine(self, record: QuarantineRecord) -> Path:
        stem = Path(record.source_file).stem or record.issue_id or "issue"
        path = self.quarantine_dir / f"{stem}.error.json"
        path.write_text(record.model_dump_json(indent=2) + "\n", encoding="utf-8")
        return path

    def finalize(
        self, proposal: TriageProposal, state: ApprovalState
    ) -> OutboxRecord:
        if state not in {ApprovalState.APPROVED, ApprovalState.REJECTED}:
            raise ValueError("final state must be approved or rejected")

        finalized = proposal.model_copy(update={"state": state})
        record = OutboxRecord(proposal=finalized, final_state=state)
        outbox_path = self.outbox_dir / f"{proposal.issue.issue_id}.json"
        outbox_path.write_text(record.model_dump_json(indent=2) + "\n", encoding="utf-8")

        pending_path = self.pending_dir / f"{proposal.issue.issue_id}.json"
        if pending_path.exists():
            pending_path.unlink()

        # Both approvals and explicit rejections are finalized maintainer
        # decisions, so both become memory for future duplicate checks.
        self.memory.remember(proposal.issue, proposal.decision)
        return record


def dump_summary(summary: ScanSummary) -> str:
    return json.dumps(summary.model_dump(mode="json"), ensure_ascii=False, indent=2)
