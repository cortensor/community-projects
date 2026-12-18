"""Command line entry point for 2B-Sieve."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from .agent import (
    AgentRunError,
    ask_for_proposals,
    build_decision_prompt,
    run_commit_turn,
)
from .engine import (
    DataError,
    build_claim_summary,
    load_aliases,
    load_gstr2b,
    load_purchase_register,
    reconcile,
    validate_proposals,
)
from .models import Proposal
from .render import render_html


def _money(value: Decimal | str | float) -> str:
    amount = Decimal(str(value))
    quantized = amount.quantize(Decimal("0.01"))
    sign = "-" if quantized < 0 else ""
    whole, fraction = f"{abs(quantized):.2f}".split(".")
    if len(whole) > 3:
        last_three = whole[-3:]
        rest = whole[:-3]
        groups = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        integer = ",".join(reversed(groups)) + "," + last_three
    else:
        integer = whole or "0"
    return f"{sign}₹{integer}.{fraction}"


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _base_report(
    *,
    args: argparse.Namespace,
    purchases,
    portal,
    aliases,
    reconciliation,
    portal_meta: dict[str, Any],
) -> dict[str, Any]:
    return {
        "tool": "2B-Sieve",
        "version": "0.1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "period": str(portal_meta.get("rtnprd", "")),
        "inputs": {
            "register": str(args.register),
            "gstr2b": str(args.gstr2b),
            "aliases": str(args.aliases) if not args.no_aliases else "",
            "register_sha256": _hash(args.register),
            "gstr2b_sha256": _hash(args.gstr2b),
            "aliases_sha256": _hash(args.aliases)
            if args.aliases.exists()
            else "",
            "fixture": "synthetic 40-invoice holdout; no client data",
        },
        "counts": {
            "purchase_rows": len(purchases),
            "gstr2b_invoices": len(portal),
            "exact": reconciliation.exact_count,
            "exceptions": reconciliation.exception_count,
            "portal_only": reconciliation.portal_only_count,
            "aliases_loaded": len(aliases),
        },
        "reconciliation": reconciliation.model_dump(mode="json"),
        "aliases": [alias.model_dump(mode="json") for alias in aliases],
        "agent": None,
        "approval": None,
        "claim": build_claim_summary(reconciliation, None, approved=False).model_dump(
            mode="json"
        ),
        "guardrails": {
            "exact_match_tolerance_paise": 0,
            "suggestion_tolerance_paise": reconciliation.tolerance_paise,
            "wrong_number_requires_alias": True,
            "claim_cap_is_code_enforced": True,
        },
    }


def _print_summary(report: dict[str, Any], *, mode: str) -> None:
    counts = report["counts"]
    claim = report["claim"]
    print("")
    print("2B-Sieve")
    print(f"  {counts['purchase_rows']} purchase rows  ·  {counts['gstr2b_invoices']} GSTR-2B documents")
    print(f"  {counts['exact']} exact  ·  {counts['exceptions']} exceptions  ·  {counts['portal_only']} portal-only")
    print("")
    print(f"  Safely locked        {_money(claim['exact_itc'])}")
    if report.get("agent"):
        review = report["agent"]["review"]
        accepted_matches = [
            item
            for item in review["accepted"]
            if item["decision"] == "MATCH"
        ]
        model_row_ids = report["agent"].get("model_row_ids") or []
        rule_only = report["agent"].get("rule_only_row_ids") or []
        print(
            f"  Model reviewed       {len(model_row_ids)} candidate rows"
            + (f"; {len(rule_only)} rule-escalated" if rule_only else "")
        )
        print(f"  Model proposed       {sum(1 for p in review['proposals'] if p['decision'] == 'MATCH')} matches")
        print(f"  Validator accepted   {len(accepted_matches)} matches")
        if report["agent"].get("review_complete") is False:
            print("  Review               incomplete (model omitted candidate rows)")
    print(f"  Ready to claim       {_money(claim['claimed_itc'])}")
    print(f"  GSTR-2B eligible     {_money(claim['eligible_itc'])}")
    print(f"  Open / blocked       {_money(claim['blocked_itc'])}")
    if claim["reason"]:
        print(f"  BLOCKED: {claim['reason']}")
    print("")
    if mode == "analyze":
        print("  Deterministic only. No model was called.")
    else:
        print(
            "  Real OpenMinion run. Approval mode: "
            + str(report["approval"].get("mode", "unknown"))
            + " · "
            + ("committed" if report["approval"]["committed"] else "not committed")
        )

    exceptions = report["reconciliation"]["exceptions"]
    if exceptions:
        print("")
        print("  Exception rows")
        for row in exceptions:
            portal_invoices = ", ".join(
                candidate["portal_invoice"] for candidate in row["candidates"]
            )
            print(
                f"    row {row['row_id']:>2}  {row['kind']:<17} "
                f"{row['book_invoice']:<20} {row['supplier_name']}"
                + (f" -> {portal_invoices}" if portal_invoices else "")
            )


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=True, default=str) + "\n",
        encoding="utf-8",
    )


def _write_chase_list(path: Path, report: dict[str, Any]) -> None:
    approved_rows: set[int] = set()
    agent = report.get("agent")
    if agent and report.get("approval", {}).get("committed"):
        approved_rows = {
            row["row_id"]
            for row in agent["review"]["accepted"]
            if row["decision"] == "MATCH"
        }
    rows = []
    for row in report["reconciliation"]["exceptions"]:
        if row["row_id"] in approved_rows:
            continue
        suggested = ", ".join(
            candidate["portal_invoice"] for candidate in row["candidates"]
        )
        rows.append(
            {
                "source": "purchase register",
                "row_id": row["row_id"],
                "kind": row["kind"],
                "supplier": row["supplier_name"],
                "gstin": row["supplier_gstin"],
                "book_invoice": row["book_invoice"],
                "invoice_date": row["invoice_date"],
                "tax_total": row["tax_total"],
                "candidate_portal_invoice": suggested,
                "note": row["note"],
            }
        )
    for portal in report["reconciliation"]["portal_only"]:
        rows.append(
            {
                "source": "gstr-2b",
                "row_id": "",
                "kind": "MISSING_IN_BOOKS" if portal["itc_eligible"] else "ITC_INELIGIBLE",
                "supplier": portal["supplier_name"],
                "gstin": portal["supplier_gstin"],
                "book_invoice": "",
                "invoice_date": portal["invoice_date"],
                "tax_total": str(
                    Decimal(portal["igst"])
                    + Decimal(portal["cgst"])
                    + Decimal(portal["sgst"])
                    + Decimal(portal["cess"])
                ),
                "candidate_portal_invoice": portal["invoice_number"],
                "note": "in GSTR-2B; not in purchase register",
            }
        )
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "source",
                "row_id",
                "kind",
                "supplier",
                "gstin",
                "book_invoice",
                "invoice_date",
                "tax_total",
                "candidate_portal_invoice",
                "note",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)


def _pending_payload(
    report: dict[str, Any],
    reconciliation,
    review,
    batch_id: str,
) -> dict[str, Any]:
    claim = build_claim_summary(
        reconciliation, review, approved=True
    )
    accepted = []
    for item in review.accepted:
        if item.decision != "MATCH":
            continue
        row = next(
            (
                row
                for row in report["reconciliation"]["exceptions"]
                if row["row_id"] == item.row_id
            ),
            None,
        )
        if row is None:
            continue
        candidate = next(
            (
                candidate
                for candidate in row["candidates"]
                if candidate["portal_invoice"] == item.portal_invoice
            ),
            None,
        )
        if candidate is None:
            continue
        accepted.append(
            {
                "row_id": item.row_id,
                "g2b_id": candidate["g2b_id"],
                "book_invoice": row["book_invoice"],
                "portal_invoice": candidate["portal_invoice"],
                "supplier_name": row["supplier_name"],
                "taxable_value": row["taxable_value"],
                "tax_total": str(
                    Decimal(str(row["tax_total"]))
                    - Decimal(str(candidate["delta_tax"]))
                ),
                "reason": item.reason,
                "validation": item.validation,
            }
        )
    return {
        "batch_id": batch_id,
        "exact_itc": str(claim.exact_itc),
        "reviewed_itc": str(claim.reviewed_itc),
        "eligible_itc": str(claim.eligible_itc),
        "accepted": accepted,
    }


def _load(args: argparse.Namespace):
    tolerance = float(args.tolerance_inr)
    if not math.isfinite(tolerance) or tolerance < 0 or tolerance > 10:
        raise DataError(
            "--tolerance-inr must be a finite number from 0 to 10 inclusive"
        )
    purchases = load_purchase_register(args.register)
    portal, meta = load_gstr2b(args.gstr2b)
    aliases = [] if args.no_aliases else load_aliases(args.aliases)
    reconciliation = reconcile(
        purchases,
        portal,
        aliases,
        tolerance_paise=int(round(tolerance * 100)),
    )
    return purchases, portal, aliases, reconciliation, meta


def _asset_prefix(out_dir: Path) -> str:
    """Path from the report directory back to the repository root."""
    try:
        relative = os.path.relpath(Path.cwd().resolve(), out_dir.resolve())
    except ValueError:
        return "../"
    relative = relative.replace(os.sep, "/")
    return "" if relative == "." else relative.rstrip("/") + "/"


def _analyze(args: argparse.Namespace) -> int:
    purchases, portal, aliases, reconciliation, meta = _load(args)
    report = _base_report(
        args=args,
        purchases=purchases,
        portal=portal,
        aliases=aliases,
        reconciliation=reconciliation,
        portal_meta=meta,
    )
    if Decimal(str(report["claim"]["claimed_itc"])) > Decimal(
        str(report["claim"]["eligible_itc"])
    ):
        print(
            "GUARDRAIL BLOCKED: claimed ITC is above GSTR-2B eligible ITC.",
            file=sys.stderr,
        )
        return 2
    args.out.mkdir(parents=True, exist_ok=True)
    _write_json(args.out / "analysis.json", report)
    _print_summary(report, mode="analyze")
    print(f"  wrote {args.out / 'analysis.json'}")
    return 0


def _run(args: argparse.Namespace) -> int:
    purchases, portal, aliases, reconciliation, meta = _load(args)
    report = _base_report(
        args=args,
        purchases=purchases,
        portal=portal,
        aliases=aliases,
        reconciliation=reconciliation,
        portal_meta=meta,
    )
    args.out.mkdir(parents=True, exist_ok=True)
    session_id = args.session or (
        f"2bsieve-{report['period']}-{'memory' if not args.no_aliases else 'noalias'}"
    )
    report["session_id"] = session_id
    report["agent"] = {
        "include_aliases": not args.no_aliases,
        "model_label": args.model_label or "not supplied",
    }
    # The template is kept for review; the exact per-batch messages are in
    # agent.run.calls[].prompt. Both contain only synthetic fixture values.
    report["agent"]["prompt_template"] = build_decision_prompt(
        reconciliation, aliases, include_aliases=not args.no_aliases
    )
    try:
        batch, details = ask_for_proposals(
            reconciliation,
            aliases,
            include_aliases=not args.no_aliases,
            config_path=str(args.config) if args.config else None,
            model=args.model,
            agent_id=args.agent,
            session_id=session_id,
            timeout_seconds=args.timeout,
        )
    except AgentRunError as exc:
        report["agent"]["error"] = str(exc)
        _write_json(args.out / "run.json", report)
        print(f"agent failed: {exc}", file=sys.stderr)
        print(
            "No reviewed matches were committed. Analysis is still valid; run "
            "`two-b-sieve analyze` for the deterministic baseline.",
            file=sys.stderr,
        )
        return 3
    report["agent"]["run"] = details
    report["agent"]["provider_measured"] = details.get("provider_measured", "")
    report["agent"]["model_role_measured"] = details.get("model_role_measured", "")
    model_missing = list(details.get("missing_row_ids") or [])
    model_proposal_ids = {proposal.row_id for proposal in batch.proposals}
    extra_proposals = [
        Proposal(
            row_id=row.row_id,
            decision="ESCALATE",
            portal_invoice="",
            reason=(
                "model omitted this candidate row; left open"
                if row.candidates
                else "no same-GSTIN candidate; deterministic rule escalated it"
            ),
        )
        for row in reconciliation.exceptions
        if row.row_id not in model_proposal_ids
    ]
    review = validate_proposals(
        reconciliation,
        [*batch.proposals, *extra_proposals],
        {match.g2b_id for match in reconciliation.exact_matches},
    )
    report["agent"]["model_row_ids"] = [
        row.row_id for row in reconciliation.exceptions if row.candidates
    ]
    report["agent"]["rule_only_row_ids"] = [
        row.row_id for row in reconciliation.exceptions if not row.candidates
    ]
    report["agent"]["proposals"] = [
        proposal.model_dump() for proposal in review.proposals
    ]
    report["agent"]["review"] = review.model_dump(mode="json")
    accepted_matches = [
        item for item in review.accepted if item.decision == "MATCH"
    ]
    batch_id = args.batch_id or f"2bsieve-{report['period']}-reviewed"
    for stale in (
        args.out / "pending_reviewed.json",
        args.out / "approved_matches.json",
    ):
        if stale.exists():
            stale.unlink()

    report["approval"] = {
        "mode": args.approval,
        "batch_id": batch_id,
        "committed": False,
        "decisions": [],
        "commit": None,
        "review_complete": not model_missing,
        "model_missing_row_ids": model_missing,
    }
    if accepted_matches and not model_missing:
        pending_path = args.out / "pending_reviewed.json"
        approved_path = args.out / "approved_matches.json"
        pending = _pending_payload(
            report, reconciliation, review, batch_id
        )
        _write_json(pending_path, pending)
        try:
            commit_details, decision_log = run_commit_turn(
                pending_path=pending_path,
                output_path=approved_path,
                batch_id=batch_id,
                mode=args.approval,
                config_path=str(args.config) if args.config else None,
                model=args.model,
                agent_id=args.agent,
                session_id=session_id,
                timeout_seconds=args.timeout,
            )
        except AgentRunError as exc:
            report["approval"]["commit_error"] = str(exc)
            print(f"commit turn failed: {exc}", file=sys.stderr)
        else:
            report["approval"]["commit"] = commit_details
            report["approval"]["decisions"] = decision_log
            report["approval"]["committed"] = bool(commit_details.get("committed"))
    else:
        report["approval"]["note"] = (
            "The model omitted candidate rows "
            + ", ".join(str(row_id) for row_id in model_missing)
            + "; no reviewed match was committed."
            if model_missing
            else "No model match survived deterministic validation; no write was requested."
        )

    approved = bool(report["approval"]["committed"])
    report["claim"] = build_claim_summary(
        reconciliation, review, approved=approved
    ).model_dump(mode="json")
    report["guardrails"]["claimed_le_eligible"] = (
        Decimal(str(report["claim"]["claimed_itc"]))
        <= Decimal(str(report["claim"]["eligible_itc"]))
    )
    report["guardrails"]["claimed_itc"] = report["claim"]["claimed_itc"]
    report["guardrails"]["eligible_itc"] = report["claim"]["eligible_itc"]
    report["approval"]["reviewed_matches"] = len(accepted_matches)
    report["approval"]["blocked_wrong_number_proposals"] = [
        item.model_dump()
        for item in review.rejected
        if item.decision == "MATCH"
    ]
    review_stats = (report["agent"].get("run") or {}).get("stats") or {}
    commit_details = report["approval"].get("commit") or {}
    commit_stats = commit_details.get("stats") or {}
    report["totals"] = {
        "review_llm_calls": int(review_stats.get("llm_calls", 0) or 0),
        "approval_llm_calls": int(commit_stats.get("llm_calls", 0) or 0),
        "llm_calls": int(review_stats.get("llm_calls", 0) or 0)
        + int(commit_stats.get("llm_calls", 0) or 0),
        "tool_calls": int(review_stats.get("tool_calls", 0) or 0)
        + int(commit_stats.get("tool_calls", 0) or 0),
        "duration_ms": int(review_stats.get("duration_ms", 0) or 0)
        + int(commit_stats.get("duration_ms", 0) or 0),
        "model_batches": len((report["agent"].get("run") or {}).get("calls") or []),
    }
    report["agent"]["review_complete"] = not model_missing
    if not report["guardrails"]["claimed_le_eligible"]:
        print(
            "GUARDRAIL BLOCKED: claimed ITC is above GSTR-2B eligible ITC. "
            "No output was written.",
            file=sys.stderr,
        )
        return 2
    _write_json(args.out / "run.json", report)
    _write_chase_list(args.out / "chase_list.csv", report)
    (args.out / "index.html").write_text(
        render_html(report, asset_prefix=_asset_prefix(args.out)),
        encoding="utf-8",
    )
    _print_summary(report, mode="run")
    print(f"  wrote {args.out / 'run.json'}")
    print(f"  wrote {args.out / 'chase_list.csv'}")
    print(f"  wrote {args.out / 'index.html'}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="two-b-sieve",
        description="Local-first GSTR-2B vs purchase-register reconciliation.",
    )
    parser.add_argument("--register", type=Path, default=Path("fixtures/purchase_register.csv"))
    parser.add_argument("--gstr2b", type=Path, default=Path("fixtures/gstr2b.json"))
    parser.add_argument("--aliases", type=Path, default=Path("fixtures/aliases.json"))
    parser.add_argument("--no-aliases", action="store_true", help="Disable prior-month alias memory for an ablation.")
    parser.add_argument("--out", type=Path, default=Path("out"))
    parser.add_argument("--tolerance-inr", type=float, default=3.0)
    sub = parser.add_subparsers(dest="command", required=True)

    for name in ("analyze", "run"):
        command = sub.add_parser(name)
        command.add_argument("--register", type=Path, default=Path("fixtures/purchase_register.csv"))
        command.add_argument("--gstr2b", type=Path, default=Path("fixtures/gstr2b.json"))
        command.add_argument("--aliases", type=Path, default=Path("fixtures/aliases.json"))
        command.add_argument("--no-aliases", action="store_true")
        command.add_argument("--out", type=Path, default=Path("out"))
        command.add_argument("--tolerance-inr", type=float, default=3.0)
        if name == "run":
            command.add_argument("--config", type=Path, default=None)
            command.add_argument("--model", default=None)
            command.add_argument("--agent", default=None)
            command.add_argument("--session", default=None)
            command.add_argument("--batch-id", default=None)
            command.add_argument(
                "--approval",
                choices=("allow", "deny", "prompt"),
                default="prompt",
            )
            command.add_argument("--timeout", type=float, default=300.0)
            command.add_argument(
                "--model-label",
                default="",
                help="Operator-supplied display label; OpenMinion's run result does not expose the concrete provider model tag.",
            )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "run" and args.approval == "prompt" and not sys.stdin.isatty():
        # A non-interactive run must fail closed rather than wait forever.
        print(
            "approval mode 'prompt' needs a terminal; pass --approval allow or deny.",
            file=sys.stderr,
        )
        return 1
    try:
        if args.command == "analyze":
            return _analyze(args)
        return _run(args)
    except (DataError, ValidationError) as exc:
        print(f"input error: {exc}", file=sys.stderr)
        return 1
