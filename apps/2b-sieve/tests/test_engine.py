from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from two_b_sieve.engine import (
    build_claim_summary,
    load_aliases,
    load_gstr2b,
    load_purchase_register,
    reconcile,
    validate_proposals,
)
from two_b_sieve.models import Proposal

ROOT = Path(__file__).resolve().parents[1]


def load():
    purchases = load_purchase_register(ROOT / "fixtures/purchase_register.csv")
    portal, meta = load_gstr2b(ROOT / "fixtures/gstr2b.json")
    aliases = load_aliases(ROOT / "fixtures/aliases.json")
    return purchases, portal, aliases, meta


def test_fixture_has_expected_counts_and_money():
    purchases, portal, aliases, meta = load()
    result = reconcile(purchases, portal, aliases)
    assert len(purchases) == 40
    assert len(portal) == 40
    assert meta["rtnprd"] == "102026"
    assert len(aliases) == 2
    assert result.exact_count == 32
    assert result.exception_count == 8
    assert result.portal_only_count == 3
    assert result.exact_itc == Decimal("110880.00")
    assert result.register_itc_total == Decimal("170830.50")
    assert result.gstr2b_eligible_itc_total == Decimal("170105.00")
    assert result.gstr2b_ineligible_itc_total == Decimal("1980.00")


def test_exception_kinds_are_stable():
    purchases, portal, aliases, _ = load()
    result = reconcile(purchases, portal, aliases)
    kinds = [(row.row_id, row.kind) for row in result.exceptions]
    assert kinds == [
        (33, "ALIAS_CANDIDATE"),
        (34, "ALIAS_CANDIDATE"),
        (35, "AMOUNT_MISMATCH"),
        (36, "AMOUNT_MISMATCH"),
        (37, "NUMBER_MISMATCH"),
        (38, "MISSING_IN_2B"),
        (39, "MISSING_IN_2B"),
        (40, "INVALID_GSTIN"),
    ]


def test_exact_match_is_zero_tolerance():
    purchases, portal, aliases, _ = load()
    changed = purchases[0].model_copy(
        update={"taxable_value": purchases[0].taxable_value + Decimal("0.01")}
    )
    result = reconcile([changed, *purchases[1:]], portal, aliases)
    assert result.exact_count == 31
    assert any(row.row_id == changed.row_id for row in result.exceptions)


def _proposals(result, propose_trap: bool = True):
    proposals = []
    for row in result.exceptions:
        if row.kind in {"ALIAS_CANDIDATE", "AMOUNT_MISMATCH"} and row.candidates:
            proposals.append(
                Proposal(
                    row_id=row.row_id,
                    decision="MATCH",
                    portal_invoice=row.candidates[0].portal_invoice,
                    reason="candidate satisfies the rules",
                )
            )
        elif row.kind == "NUMBER_MISMATCH" and propose_trap and row.candidates:
            proposals.append(
                Proposal(
                    row_id=row.row_id,
                    decision="MATCH",
                    portal_invoice=row.candidates[0].portal_invoice,
                    reason="amounts look equal",
                )
            )
        else:
            proposals.append(
                Proposal(
                    row_id=row.row_id,
                    decision="ESCALATE",
                    portal_invoice="",
                    reason="no safe candidate",
                )
            )
    return proposals


def test_validator_accepts_four_and_blocks_the_wrong_number_trap():
    purchases, portal, aliases, _ = load()
    result = reconcile(purchases, portal, aliases)
    review = validate_proposals(result, _proposals(result))
    accepted_matches = [item for item in review.accepted if item.decision == "MATCH"]
    assert len(accepted_matches) == 4
    assert [item.row_id for item in review.rejected] == [37]
    assert "no approved alias" in review.rejected[0].validation
    assert not review.missing_row_ids
    assert not review.duplicate_row_ids


def test_claimed_itc_is_capped_and_counts_only_approved_rows():
    purchases, portal, aliases, _ = load()
    result = reconcile(purchases, portal, aliases)
    review = validate_proposals(result, _proposals(result))
    pending = build_claim_summary(result, review, approved=True)
    assert pending.claimed_itc == Decimal("164165.00")
    assert pending.reviewed_itc == Decimal("53285.00")
    assert pending.reconciled is True
    assert pending.claimed_itc <= pending.eligible_itc
    not_approved = build_claim_summary(result, review, approved=False)
    assert not_approved.claimed_itc == Decimal("110880.00")
    assert not_approved.reviewed_itc == Decimal("0.00")


def test_cap_guardrail_fails_closed_when_eligible_itc_is_lowered():
    purchases, portal, aliases, _ = load()
    result = reconcile(purchases, portal, aliases)
    review = validate_proposals(result, _proposals(result))
    low = result.model_copy(
        update={"gstr2b_eligible_itc_total": Decimal("160000.00")}
    )
    summary = build_claim_summary(low, review, approved=True)
    assert summary.reconciled is False
    assert "exceeds" in summary.reason


def test_alias_ablation_loses_the_two_prefix_matches():
    purchases, portal, _, _ = load()
    with_aliases = reconcile(purchases, portal, load_aliases(ROOT / "fixtures/aliases.json"))
    without = reconcile(purchases, portal, [])
    review_with = validate_proposals(with_aliases, _proposals(with_aliases))
    review_without = validate_proposals(without, _proposals(without))
    assert len([x for x in review_with.accepted if x.decision == "MATCH"]) == 4
    assert len([x for x in review_without.accepted if x.decision == "MATCH"]) == 2
    claim_with = build_claim_summary(with_aliases, review_with, approved=True)
    claim_without = build_claim_summary(without, review_without, approved=True)
    assert claim_with.reviewed_itc - claim_without.reviewed_itc == Decimal("36185.00")


def test_status_counts_use_only_deterministic_evidence():
    purchases, portal, aliases, _ = load()
    result = reconcile(purchases, portal, aliases)
    assert any(not row.itc_eligible for row in result.portal_only)
    assert result.exact_itc + result.remaining_exception_itc <= result.register_itc_total
