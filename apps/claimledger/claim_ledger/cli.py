"""Command-line interface for offline demo, live audit, review, and ledger use."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from openminion import AgentOutputValidationError, ProviderError, TurnTimeoutError

from . import __version__
from .demo import write_demo_fixtures
from .deterministic import split_atomic_claims
from .models import AtomicClaim, AuditArtifact, EvidenceMode
from .persistence import append_audit_to_ledger, load_audit
from .pipeline import AuditPaths, AuditResult, run_audit
from .replay import load_capture, validate_capture


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Local-first adversarial claim verification")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)

    audit = commands.add_parser("audit", help="Audit one claim against cited local sources")
    audit.add_argument("--claim", required=True)
    audit.add_argument("--source", action="append", required=True)
    audit.add_argument("--output", required=True)
    audit.add_argument("--approve", action="store_true", help="Allow the atomic audit write")
    audit.add_argument("--replay", help="Use captured model extraction instead of a live model")
    audit.add_argument("--config", help="OpenMinion agents.json (live mode only)")
    audit.add_argument("--agent", help="Configured OpenMinion agent ID")
    audit.add_argument("--model", help="OpenMinion model override")
    audit.add_argument("--session", help="Durable OpenMinion session ID")
    audit.add_argument("--ledger", help="Optional JSONL ledger path")

    demo = commands.add_parser("demo", help="Run the seeded offline three-claim demo")
    demo.add_argument("--approve", action="store_true")
    demo.add_argument("--output-dir", default="runs/demo")

    ledger = commands.add_parser("ledger", help="Append an audit's verdicts to a JSONL ledger")
    ledger.add_argument("--audit", required=True)
    ledger.add_argument("--output", required=True)

    review = commands.add_parser("review", help="Re-check an audit with additional local evidence")
    review.add_argument("--audit", required=True)
    review.add_argument("--source", action="append", required=True)
    review.add_argument("--output", required=True)
    review.add_argument("--approve", action="store_true")
    review.add_argument("--replay", help="Captured extraction for the follow-up claim")
    review.add_argument("--config")
    review.add_argument("--agent")
    review.add_argument("--model")
    review.add_argument("--ledger")
    return parser


def _extract_live(args: argparse.Namespace, session_id: str):
    from .agent import extract_claim_live

    def extract(sources: list[dict[str, object]], _local: list[AtomicClaim]) -> AtomicClaim:
        claim, _session = extract_claim_live(
            args.claim,
            sources,
            session_id,
            config_path=args.config,
            agent_id=args.agent,
            model=args.model,
        )
        return claim

    return extract


def _persist_live(args: argparse.Namespace, session_id: str):
    from .agent import persist_audit_live

    def persist(audit: AuditArtifact, output_path: str, audit_session: str | None) -> dict[str, object]:
        return persist_audit_live(
            audit,
            output_path,
            audit_session or session_id,
            config_path=args.config,
            agent_id=args.agent,
            model=args.model,
        )

    return persist


def _extract_replay(path: str):
    capture = load_capture(path)

    def extract(_sources: list[dict[str, object]], _local: list[AtomicClaim]) -> AtomicClaim:
        return capture["C001"]

    return extract


def _print_result(result: AuditResult, ledger_path: str | None = None) -> None:
    verdict = result.audit.verdicts[0]
    print(f"audit_id: {result.audit.audit_id}")
    print(f"evidence_mode: {result.audit.evidence_mode.value}")
    print(f"model_run: {str(result.audit.model_run).lower()}")
    print(f"status: {verdict.status.value}")
    print(f"confidence: {verdict.confidence:.4f}")
    print(f"evidence_ids: {', '.join(verdict.evidence_ids) or '(none)'}")
    print(f"rationale: {verdict.rationale}")
    if result.output_path:
        print(f"output: {result.output_path}")
    else:
        print("output: not written (operator approval was not granted)")
    if ledger_path:
        print(f"ledger_appended: {result.ledger_appended}")


def _audit_command(args: argparse.Namespace) -> int:
    persistence = None
    if args.replay:
        extraction = _extract_replay(args.replay)
        mode = EvidenceMode.REPLAY
        model_run = False
    else:
        session_id = args.session or f"claim-ledger-{args.claim[:24]}"
        extraction = _extract_live(args, session_id)
        persistence = _persist_live(args, session_id)
        mode = EvidenceMode.LIVE
        model_run = True
    result = run_audit(
        args.claim,
        args.source,
        extraction=extraction,
        evidence_mode=mode,
        model_run=model_run,
        output_path=args.output,
        approved=args.approve,
        ledger_path=args.ledger,
        session_id=session_id if not args.replay else None,
        persist=persistence,
    )
    _print_result(result, args.ledger)
    return 0


def _demo_command(args: argparse.Namespace) -> int:
    target = Path(args.output_dir)
    claim_path, source_path = write_demo_fixtures(target)
    claim_text = Path(claim_path).read_text(encoding="utf-8").strip()
    demo_claims = [
        AtomicClaim(
            claim_id=claim.claim_id.replace("C003", "C001"),
            text=claim.text,
        )
        if "every diagnosed patient" in claim.text
        else claim
        for claim in split_atomic_claims(claim_text)
    ]
    demo_capture = {
        "schema_version": 1,
        "model_run": True,
        "capture_note": "Seeded demonstration of previously captured model output shape; not a live run.",
        "claims": [
            {"claim_id": "C001", "text": demo_claims[0].text, "source_hint": None}
        ],
    }
    validate_capture(demo_capture)

    def extract(_sources: list[dict[str, object]], _local: list[AtomicClaim]) -> AtomicClaim:
        return AtomicClaim.model_validate(demo_capture["claims"][0])

    output = target / "audit.json"
    result = run_audit(
        claim_text,
        [source_path],
        extraction=extract,
        evidence_mode=EvidenceMode.REPLAY,
        model_run=False,
        output_path=str(output),
        approved=args.approve,
    )
    summaries = []
    from .tools import build_verdict

    for claim in demo_claims:
        verdict = build_verdict(claim.claim_id, claim.text, "replay", _demo_rows(source_path))
        summaries.append({"claim": claim.text, **verdict})
    summary = {
        "schema_version": 1,
        "evidence_mode": "replay",
        "model_run": False,
        "note": "Offline seeded demo. No live model was called.",
        "results": summaries,
        "persisted_audit": str(output) if args.approve else None,
    }
    (target / "demo-summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))
    return 0


def _demo_rows(source_path: str) -> list[dict[str, object]]:
    from .deterministic import load_sources

    return [row.model_dump(mode="json") for row in load_sources([source_path])[0].sentences]


def _review_command(args: argparse.Namespace) -> int:
    parent = load_audit(args.audit)
    claim_text = parent.verdicts[0].claim
    original_sources = [source.path for source in parent.sources]
    if args.replay:
        extraction = _extract_replay(args.replay)
        persistence = None
    else:
        live_args = argparse.Namespace(**{**vars(args), "claim": claim_text})
        session_id = parent.session_id or f"claim-ledger-review-{parent.audit_id}"
        extraction = _extract_live(live_args, session_id)
        persistence = _persist_live(live_args, session_id)
    result = run_audit(
        claim_text,
        original_sources + args.source,
        extraction=extraction,
        evidence_mode=EvidenceMode.REPLAY if args.replay else EvidenceMode.LIVE,
        model_run=not bool(args.replay),
        output_path=args.output,
        approved=args.approve,
        ledger_path=args.ledger,
        parent_audit_id=parent.audit_id,
        session_id=parent.session_id,
        persist=persistence,
    )
    _print_result(result, args.ledger)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "audit":
            return _audit_command(args)
        if args.command == "demo":
            return _demo_command(args)
        if args.command == "review":
            return _review_command(args)
        if args.command == "ledger":
            audit = load_audit(args.audit)
            appended = append_audit_to_ledger(audit, args.output)
            print(f"ledger_appended: {appended}")
            print(f"output: {args.output}")
            return 0
    except ProviderError as exc:
        print(f"provider error: {exc.code}: {exc.message}", file=sys.stderr)
        return 1
    except TurnTimeoutError as exc:
        print(f"turn timeout: {exc}", file=sys.stderr)
        return 3
    except AgentOutputValidationError as exc:
        print(f"invalid model output: {exc.raw_text}", file=sys.stderr)
        return 2
    except (ValueError, PermissionError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 2
