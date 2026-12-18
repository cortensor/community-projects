"""Deterministic GSTR-2B / purchase-register reconciliation."""

from __future__ import annotations

import csv
import json
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterable

from .gstin import is_valid_gstin, normalise_invoice_number
from .models import (
    AliasRule,
    Candidate,
    ClaimSummary,
    ExceptionRow,
    Gstr2bInvoice,
    MatchRecord,
    PurchaseInvoice,
    Reconciliation,
    ReviewResult,
    ValidatedProposal,
)


class DataError(ValueError):
    """Raised when an input file cannot be reconciled safely."""


def to_decimal(value: Any) -> Decimal:
    try:
        return Decimal(str(value if value not in (None, "") else "0")).quantize(
            Decimal("0.01")
        )
    except (InvalidOperation, ValueError) as exc:
        raise DataError(f"not a valid amount: {value!r}") from exc


def parse_date(value: Any) -> date:
    text = str(value or "").strip()
    for fmt in ("%d-%m-%Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise DataError(f"not a supported date: {value!r}")


def _read_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DataError(f"cannot read JSON {path}: {exc}") from exc


def load_purchase_register(path: Path) -> list[PurchaseInvoice]:
    try:
        handle = path.open(newline="", encoding="utf-8-sig")
    except OSError as exc:
        raise DataError(f"cannot read purchase register {path}: {exc}") from exc
    required = {
        "supplier_name",
        "supplier_gstin",
        "invoice_number",
        "invoice_date",
        "sub_total",
        "cgst",
        "sgst",
        "igst",
        "cess",
        "total",
    }
    rows: list[PurchaseInvoice] = []
    with handle:
        reader = csv.DictReader(handle)
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise DataError(
                "purchase register is missing columns: " + ", ".join(sorted(missing))
            )
        for line_number, raw in enumerate(reader, start=2):
            if not any(str(value or "").strip() for value in raw.values()):
                continue
            try:
                rows.append(
                    PurchaseInvoice(
                        row_id=len(rows) + 1,
                        supplier_name=str(raw.get("supplier_name", "")).strip(),
                        supplier_gstin=str(raw.get("supplier_gstin", "")).strip().upper(),
                        invoice_number=str(raw.get("invoice_number", "")).strip(),
                        invoice_date=parse_date(raw.get("invoice_date")),
                        taxable_value=to_decimal(raw.get("sub_total")),
                        igst=to_decimal(raw.get("igst")),
                        cgst=to_decimal(raw.get("cgst")),
                        sgst=to_decimal(raw.get("sgst")),
                        cess=to_decimal(raw.get("cess")),
                        total=to_decimal(raw.get("total")),
                        source_line=line_number,
                    )
                )
            except DataError:
                raise
            except (KeyError, TypeError, ValueError) as exc:
                raise DataError(
                    f"purchase register row {line_number} is malformed: {exc}"
                ) from exc
    return rows


def load_aliases(path: Path) -> list[AliasRule]:
    if not path.exists():
        return []
    payload = _read_json(path)
    if not isinstance(payload, dict):
        raise DataError("aliases JSON must be an object")
    raw_rules = payload.get("rules", [])
    if not isinstance(raw_rules, list):
        raise DataError("aliases JSON 'rules' must be a list")
    rules = []
    for index, raw in enumerate(raw_rules, start=1):
        if not isinstance(raw, dict):
            raise DataError(f"alias rule {index} must be an object")
        try:
            rules.append(
                AliasRule(
                    gstin=str(raw["gstin"]).strip().upper(),
                    book_invoice=str(raw["book_invoice"]).strip(),
                    portal_invoice=str(raw["portal_invoice"]).strip(),
                    reason=str(raw.get("reason", "")),
                    source=str(raw.get("source", "")),
                )
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise DataError(f"alias rule {index} is malformed: {exc}") from exc
    return rules


def load_gstr2b(path: Path) -> tuple[list[Gstr2bInvoice], dict[str, Any]]:
    payload = _read_json(path)
    if not isinstance(payload, dict):
        raise DataError("GSTR-2B JSON must be an object")
    data = payload.get("data") or {}
    if not isinstance(data, dict):
        raise DataError("GSTR-2B 'data' must be an object")
    docdata = data.get("docdata") or {}
    if not isinstance(docdata, dict):
        raise DataError("GSTR-2B 'docdata' must be an object")
    b2b = docdata.get("b2b") or []
    if not isinstance(b2b, list):
        raise DataError("GSTR-2B 'docdata.b2b' must be a list")
    invoices: list[Gstr2bInvoice] = []
    for supplier_index, supplier in enumerate(b2b, start=1):
        if not isinstance(supplier, dict):
            raise DataError(f"GSTR-2B supplier {supplier_index} must be an object")
        supplier_gstin = str(supplier.get("ctin", "")).strip().upper()
        supplier_name = str(supplier.get("trdnm", "")).strip()
        supplier_invoices = supplier.get("inv") or []
        if not isinstance(supplier_invoices, list):
            raise DataError(
                f"GSTR-2B supplier {supplier_index} 'inv' must be a list"
            )
        for raw in supplier_invoices:
            if not isinstance(raw, dict):
                raise DataError(
                    f"GSTR-2B supplier {supplier_index} has a malformed invoice"
                )
            items = raw.get("items") or []
            if not isinstance(items, list):
                raise DataError(
                    f"GSTR-2B supplier {supplier_index} has malformed items"
                )
            try:
                if items and (
                    raw.get("txval") is None or raw.get("igst") is None
                ):
                    taxable = sum(
                        (to_decimal(item.get("txval")) for item in items),
                        Decimal("0.00"),
                    )
                    igst = sum(
                        (to_decimal(item.get("igst")) for item in items),
                        Decimal("0.00"),
                    )
                    cgst = sum(
                        (to_decimal(item.get("cgst")) for item in items),
                        Decimal("0.00"),
                    )
                    sgst = sum(
                        (to_decimal(item.get("sgst")) for item in items),
                        Decimal("0.00"),
                    )
                    cess = sum(
                        (to_decimal(item.get("cess")) for item in items),
                        Decimal("0.00"),
                    )
                else:
                    taxable = to_decimal(raw.get("txval"))
                    igst = to_decimal(raw.get("igst"))
                    cgst = to_decimal(raw.get("cgst"))
                    sgst = to_decimal(raw.get("sgst"))
                    cess = to_decimal(raw.get("cess"))
            except (KeyError, TypeError, ValueError) as exc:
                raise DataError(
                    f"GSTR-2B supplier {supplier_index} has malformed item amounts: {exc}"
                ) from exc
            itc_flag = str(raw.get("itcavl", "Y")).strip().upper()
            reverse_charge = str(raw.get("rev", "N")).strip().upper() == "Y"
            itc_eligible = itc_flag != "N" and not reverse_charge
            reason = str(raw.get("rsn", "")).strip()
            if reverse_charge:
                reason = "reverse charge is out of scope"
            try:
                invoice_date = parse_date(raw.get("dt"))
                total = to_decimal(raw.get("val")) or (
                    taxable + igst + cgst + sgst + cess
                )
            except (KeyError, TypeError, ValueError) as exc:
                raise DataError(
                    f"GSTR-2B supplier {supplier_index} has malformed invoice: {exc}"
                ) from exc
            invoices.append(
                Gstr2bInvoice(
                    id=f"2b-{len(invoices) + 1:03d}",
                    supplier_name=supplier_name,
                    supplier_gstin=supplier_gstin,
                    invoice_number=str(raw.get("inum", "")).strip(),
                    invoice_date=invoice_date,
                    taxable_value=taxable,
                    igst=igst,
                    cgst=cgst,
                    sgst=sgst,
                    cess=cess,
                    total=total,
                    place_of_supply=str(raw.get("pos", "")).strip(),
                    itc_eligible=itc_eligible,
                    ineligibility_reason=reason,
                    reverse_charge=reverse_charge,
                )
            )
    return invoices, data


def _alias_for(
    aliases: Iterable[AliasRule],
    supplier_gstin: str,
    book_invoice: str,
    portal_invoice: str,
) -> bool:
    book = normalise_invoice_number(book_invoice)
    portal = normalise_invoice_number(portal_invoice)
    return any(
        rule.gstin == supplier_gstin
        and normalise_invoice_number(rule.book_invoice) == book
        and normalise_invoice_number(rule.portal_invoice) == portal
        for rule in aliases
    )


def _amount_within(delta: Decimal, tolerance_paise: int) -> bool:
    return abs(delta) <= Decimal(tolerance_paise) / Decimal("100")


def _kind_for(candidates: list[Candidate]) -> str:
    if not candidates:
        return "MISSING_IN_2B"
    if any(c.alias_used for c in candidates):
        return "ALIAS_CANDIDATE"
    if any(c.same_number and c.same_date for c in candidates):
        return "AMOUNT_MISMATCH"
    if any(c.same_date for c in candidates):
        return "NUMBER_MISMATCH"
    return "DATE_MISMATCH"


def reconcile(
    purchases: list[PurchaseInvoice],
    portal: list[Gstr2bInvoice],
    aliases: list[AliasRule] | None = None,
    *,
    tolerance_paise: int = 300,
) -> Reconciliation:
    aliases = aliases or []

    # 1. Exact matches are zero-tolerance and require an eligible 2B document.
    used_portal: set[str] = set()
    exact: list[MatchRecord] = []
    pending: list[PurchaseInvoice] = []
    for purchase in purchases:
        gstin_ok = is_valid_gstin(purchase.supplier_gstin)
        candidates = [
            item
            for item in portal
            if item.id not in used_portal
            and gstin_ok
            and item.itc_eligible
            and item.supplier_gstin == purchase.supplier_gstin
            and normalise_invoice_number(item.invoice_number)
            == normalise_invoice_number(purchase.invoice_number)
            and item.invoice_date == purchase.invoice_date
            and item.taxable_value == purchase.taxable_value
            and item.igst == purchase.igst
            and item.cgst == purchase.cgst
            and item.sgst == purchase.sgst
            and item.cess == purchase.cess
        ]
        if len(candidates) == 1:
            item = candidates[0]
            used_portal.add(item.id)
            exact.append(
                MatchRecord(
                    row_id=purchase.row_id,
                    g2b_id=item.id,
                    tier="EXACT",
                    book_invoice=purchase.invoice_number,
                    portal_invoice=item.invoice_number,
                    supplier_name=purchase.supplier_name,
                    taxable_value=item.taxable_value,
                    tax_total=item.tax_total,
                    reason="same GSTIN, invoice number, date and every amount at paise precision",
                )
            )
        else:
            pending.append(purchase)

    # 2. Build a bounded, explainable candidate set for each exception.
    exceptions: list[ExceptionRow] = []
    for purchase in pending:
        gstin_ok = is_valid_gstin(purchase.supplier_gstin)
        found: list[Candidate] = []
        if gstin_ok:
            for item in portal:
                if item.id in used_portal:
                    continue
                if item.supplier_gstin != purchase.supplier_gstin:
                    continue
                same_number = normalise_invoice_number(
                    item.invoice_number
                ) == normalise_invoice_number(purchase.invoice_number)
                same_date = item.invoice_date == purchase.invoice_date
                alias_used = _alias_for(
                    aliases,
                    purchase.supplier_gstin,
                    purchase.invoice_number,
                    item.invoice_number,
                )
                delta_taxable = purchase.taxable_value - item.taxable_value
                delta_tax = purchase.tax_total - item.tax_total
                amount_ok = _amount_within(
                    delta_tax, tolerance_paise
                ) and _amount_within(delta_taxable, tolerance_paise)
                # A candidate must be plausible on at least two of number, date
                # and amount, so the model never sees unrelated invoices.
                plausible = (
                    (same_number and same_date)
                    or (same_date and amount_ok)
                    or (same_number and amount_ok)
                )
                if not plausible:
                    continue
                reasons = []
                if same_number:
                    reasons.append("invoice number matches after punctuation normalisation")
                else:
                    reasons.append("invoice number differs")
                if same_date:
                    reasons.append("invoice date matches")
                if alias_used:
                    reasons.append("an approved prior-month alias maps the numbers")
                if amount_ok:
                    reasons.append(
                        f"tax within tolerance (delta {delta_tax:+.2f}, taxable {delta_taxable:+.2f})"
                    )
                else:
                    reasons.append(
                        f"tax outside tolerance (delta {delta_tax:+.2f}, taxable {delta_taxable:+.2f})"
                    )
                found.append(
                    Candidate(
                        g2b_id=item.id,
                        portal_invoice=item.invoice_number,
                        portal_name=item.supplier_name,
                        same_number=same_number,
                        same_date=same_date,
                        alias_used=alias_used,
                        delta_taxable=delta_taxable,
                        delta_tax=delta_tax,
                        itc_eligible=item.itc_eligible,
                        reasons=reasons,
                    )
                )
        found.sort(
            key=lambda candidate: (
                not candidate.alias_used,
                not candidate.same_number,
                abs(candidate.delta_tax),
                candidate.g2b_id,
            )
        )
        kind = "INVALID_GSTIN" if not gstin_ok else _kind_for(found[:5])
        note = ""
        if not gstin_ok:
            note = "GSTIN check digit failed; no portal match is safe"
        elif not found:
            note = "no same-GSTIN portal document is close enough to suggest"
        elif not any(c.itc_eligible for c in found):
            note = "the close portal document is marked ITC-ineligible"
        exceptions.append(
            ExceptionRow(
                row_id=purchase.row_id,
                kind=kind,
                book_invoice=purchase.invoice_number,
                supplier_name=purchase.supplier_name,
                supplier_gstin=purchase.supplier_gstin,
                invoice_date=purchase.invoice_date,
                taxable_value=purchase.taxable_value,
                tax_total=purchase.tax_total,
                total=purchase.total,
                candidates=found[:5],
                note=note,
            )
        )

    portal_only = [
        item for item in portal if item.id not in used_portal and item.id not in {
            c.g2b_id for row in exceptions for c in row.candidates
        }
    ]
    register_itc = sum((row.tax_total for row in purchases), Decimal("0.00"))
    eligible_itc = sum(
        (row.tax_total for row in portal if row.itc_eligible), Decimal("0.00")
    )
    ineligible_itc = sum(
        (row.tax_total for row in portal if not row.itc_eligible), Decimal("0.00")
    )
    exact_itc = sum((row.tax_total for row in exact), Decimal("0.00"))
    remaining = sum((row.tax_total for row in exceptions), Decimal("0.00"))
    return Reconciliation(
        register_invoice_count=len(purchases),
        gstr2b_invoice_count=len(portal),
        exact_matches=exact,
        exceptions=exceptions,
        portal_only=portal_only,
        register_itc_total=register_itc,
        gstr2b_eligible_itc_total=eligible_itc,
        gstr2b_ineligible_itc_total=ineligible_itc,
        exact_itc=exact_itc,
        remaining_exception_itc=remaining,
        tolerance_paise=tolerance_paise,
    )


def validate_proposals(
    reconciliation: Reconciliation,
    proposals: list,
    used_portal_ids: set[str] | None = None,
) -> ReviewResult:
    """Accept a model proposal only when deterministic constraints still hold."""
    by_row = {row.row_id: row for row in reconciliation.exceptions}
    used = set(used_portal_ids or {})
    duplicate_rows: list[int] = []
    seen: set[int] = set()
    for proposal in proposals:
        if proposal.row_id in seen:
            duplicate_rows.append(proposal.row_id)
        seen.add(proposal.row_id)
    missing = sorted(set(by_row) - seen)
    normalised_proposals = []
    validated: list[ValidatedProposal] = []
    processed_rows: set[int] = set()
    for proposal in proposals:
        normalised_proposals.append(proposal)
        row = by_row.get(proposal.row_id)
        if proposal.row_id in processed_rows:
            validated.append(
                ValidatedProposal(
                    **proposal.model_dump(),
                    accepted=False,
                    validation="duplicate proposal for this row",
                )
            )
            continue
        processed_rows.add(proposal.row_id)
        if row is None:
            validated.append(
                ValidatedProposal(
                    **proposal.model_dump(),
                    accepted=False,
                    validation="unknown row_id",
                )
            )
            continue
        if proposal.decision == "ESCALATE":
            if proposal.portal_invoice:
                proposal = proposal.model_copy(update={"portal_invoice": ""})
                normalised_proposals[-1] = proposal
            validated.append(
                ValidatedProposal(
                    **proposal.model_dump(),
                    accepted=True,
                    validation="escalated for human review",
                )
            )
            continue
        exact_candidate = None
        if not proposal.portal_invoice and len(row.candidates) == 1:
            exact_candidate = row.candidates[0]
            proposal = proposal.model_copy(
                update={"portal_invoice": exact_candidate.portal_invoice}
            )
            normalised_proposals[-1] = proposal
        else:
            for candidate in row.candidates:
                if normalise_invoice_number(
                    candidate.portal_invoice
                ) == normalise_invoice_number(proposal.portal_invoice):
                    exact_candidate = candidate
                    break
        if exact_candidate is None:
            reason = "proposed portal invoice is not in the candidate set"
        elif exact_candidate.g2b_id in used:
            reason = "portal invoice is already claimed"
        elif not exact_candidate.itc_eligible:
            reason = "portal invoice is ITC-ineligible"
        elif not exact_candidate.same_date:
            reason = "invoice date differs"
        elif not (
            exact_candidate.same_number or exact_candidate.alias_used
        ):
            reason = "invoice numbers differ and no approved alias links them"
        elif not (
            _amount_within(exact_candidate.delta_tax, reconciliation.tolerance_paise)
            and _amount_within(
                exact_candidate.delta_taxable, reconciliation.tolerance_paise
            )
        ):
            reason = "amount difference exceeds tolerance"
        else:
            reason = ""
        if reason:
            validated.append(
                ValidatedProposal(
                    **proposal.model_dump(),
                    accepted=False,
                    validation=reason,
                )
            )
            continue
        used.add(exact_candidate.g2b_id)
        validated.append(
            ValidatedProposal(
                **proposal.model_dump(),
                accepted=True,
                validation="same GSTIN/date, number or alias, and within tolerance",
            )
        )
    accepted = [item for item in validated if item.accepted]
    rejected = [item for item in validated if not item.accepted]
    return ReviewResult(
        proposals=normalised_proposals,
        validated=validated,
        accepted=accepted,
        rejected=rejected,
        missing_row_ids=missing,
        duplicate_row_ids=duplicate_rows,
    )


def build_claim_summary(
    reconciliation: Reconciliation,
    review: ReviewResult | None = None,
    *,
    approved: bool = False,
) -> ClaimSummary:
    reviewed_itc = Decimal("0.00")
    for item in (review.accepted if review and approved else []):
        if item.decision != "MATCH":
            continue
        row = next(
            (r for r in reconciliation.exceptions if r.row_id == item.row_id), None
        )
        if row is None:
            continue
        candidate = next(
            (
                c
                for c in row.candidates
                if normalise_invoice_number(c.portal_invoice)
                == normalise_invoice_number(item.portal_invoice)
            ),
            None,
        )
        if candidate is None:
            continue
        reviewed_itc += (row.tax_total - candidate.delta_tax)
    claimed = reconciliation.exact_itc + reviewed_itc
    blocked = max(Decimal("0.00"), reconciliation.register_itc_total - claimed)
    reconciled = claimed <= reconciliation.gstr2b_eligible_itc_total
    reason = (
        ""
        if reconciled
        else "claimed ITC exceeds GSTR-2B eligible ITC; export blocked"
    )
    return ClaimSummary(
        exact_itc=reconciliation.exact_itc,
        reviewed_itc=reviewed_itc,
        claimed_itc=claimed,
        eligible_itc=reconciliation.gstr2b_eligible_itc_total,
        blocked_itc=blocked,
        reconciled=reconciled,
        reason=reason,
    )
