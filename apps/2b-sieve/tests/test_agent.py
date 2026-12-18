from __future__ import annotations

from pathlib import Path

import pytest

from two_b_sieve.agent import (
    approval_callback,
    build_decision_prompt,
    commit_reviewed_matches_impl,
)
from two_b_sieve.engine import build_claim_summary, load_aliases, load_gstr2b, load_purchase_register, reconcile, validate_proposals
from two_b_sieve.models import Proposal
from two_b_sieve.render import render_html

ROOT = Path(__file__).resolve().parents[1]


def setup_result():
    purchases = load_purchase_register(ROOT / "fixtures/purchase_register.csv")
    portal, _ = load_gstr2b(ROOT / "fixtures/gstr2b.json")
    aliases = load_aliases(ROOT / "fixtures/aliases.json")
    return purchases, portal, aliases, reconcile(purchases, portal, aliases)


def _proposals(result):
    proposals = []
    for row in result.exceptions:
        if row.kind in {"ALIAS_CANDIDATE", "AMOUNT_MISMATCH"} and row.candidates:
            proposals.append(Proposal(row_id=row.row_id, decision="MATCH", portal_invoice=row.candidates[0].portal_invoice, reason="ok"))
        elif row.kind == "NUMBER_MISMATCH" and row.candidates:
            proposals.append(Proposal(row_id=row.row_id, decision="MATCH", portal_invoice=row.candidates[0].portal_invoice, reason="trap"))
        else:
            proposals.append(Proposal(row_id=row.row_id, decision="ESCALATE", portal_invoice="", reason="open"))
    return proposals


def test_prompt_names_rules_schema_and_aliases():
    *_, result = setup_result()
    prompt = build_decision_prompt(result, load_aliases(ROOT / "fixtures/aliases.json"))
    assert "proposals" in prompt
    assert "INV/26-27/1015" in prompt
    assert "Same amount and same date alone is not enough" in prompt
    assert "Alias memory is disabled" not in prompt
    no_alias = build_decision_prompt(result, [], include_aliases=False)
    assert "Alias memory is disabled" in no_alias


def test_commit_helper_rechecks_batch_and_cap():
    pending = {
        "batch_id": "demo",
        "exact_itc": "110880.00",
        "reviewed_itc": "53285.00",
        "eligible_itc": "170105.00",
        "accepted": [{"row_id": 33}],
    }
    result = commit_reviewed_matches_impl(pending, batch_id="demo")
    assert result["claimed_itc"] == "164165.00"
    with pytest.raises(ValueError):
        commit_reviewed_matches_impl(pending, batch_id="other")
    pending["eligible_itc"] = "100000.00"
    with pytest.raises(ValueError, match="exceed"):
        commit_reviewed_matches_impl(pending, batch_id="demo")
    pending["accepted"] = []
    with pytest.raises(ValueError, match="no validated"):
        commit_reviewed_matches_impl(pending, batch_id="demo")


def test_approval_callback_allows_only_the_expected_batch_once():
    log = []
    callback = approval_callback("allow", expected_batch_id="demo", log=log)
    assert callback("commit_reviewed_matches", {"batch_id": "demo"}, "id-1") is True
    assert callback("commit_reviewed_matches", {"batch_id": "demo"}, "id-2") is False
    deny = approval_callback("deny", expected_batch_id="demo", log=log)
    assert deny("commit_reviewed_matches", {"batch_id": "demo"}, "id-3") is False
    assert [entry["decision"] for entry in log] == ["allow_once", "deny", "deny"]


def test_html_report_contains_the_guardrail_and_the_measured_numbers():
    purchases, portal, aliases, result = setup_result()
    review = validate_proposals(result, _proposals(result))
    claim = build_claim_summary(result, review, approved=True)
    report = {
        "tool": "2B-Sieve",
        "period": "102026",
        "generated_at": "2026-12-18T00:00:00+00:00",
        "counts": {
            "purchase_rows": 40,
            "gstr2b_invoices": 40,
            "exact": 32,
            "exceptions": 8,
            "portal_only": 3,
        },
        "reconciliation": result.model_dump(mode="json"),
        "agent": {
            "model_label": "Ollama qwen2.5:3b",
            "review": review.model_dump(mode="json"),
            "run": {"run_id": "run-1", "stats": {"duration_ms": 12345}},
        },
        "approval": {
            "committed": True,
            "reviewed_matches": 4,
            "blocked_wrong_number_proposals": [i.model_dump() for i in review.rejected],
        },
        "claim": claim.model_dump(mode="json"),
        "guardrails": {"claimed_le_eligible": True},
        "session_id": "2bsieve-102026-memory",
    }
    html = render_html(report)
    assert "Blocked" in html
    assert "1,64,165.00" in html
    assert "Ollama qwen2.5:3b" in html
    assert "exact matcher and validator" in html
    assert "<script" not in html
