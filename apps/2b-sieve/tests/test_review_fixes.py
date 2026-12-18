from __future__ import annotations

import json
from pathlib import Path
from decimal import Decimal

import pytest
from pydantic import BaseModel, ValidationError

import two_b_sieve.agent as agent_module
import two_b_sieve.cli as cli
from two_b_sieve.engine import (
    DataError,
    load_aliases,
    load_gstr2b,
    load_purchase_register,
    reconcile,
    validate_proposals,
)
from two_b_sieve.models import Proposal, ProposalBatch

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"


def load():
    purchases = load_purchase_register(FIXTURES / "purchase_register.csv")
    portal, _ = load_gstr2b(FIXTURES / "gstr2b.json")
    aliases = load_aliases(FIXTURES / "aliases.json")
    return purchases, portal, aliases


def test_reverse_charge_is_never_exact_or_accepted():
    purchases, portal, aliases = load()
    result = reconcile(purchases, portal, aliases)
    exact = result.exact_matches[0]
    reverse_portal = [
        item.model_copy(
            update={"reverse_charge": True, "itc_eligible": False}
        )
        if item.id == exact.g2b_id
        else item
        for item in portal
    ]
    changed = reconcile(purchases, reverse_portal, aliases)
    assert changed.exact_count == 31
    row = next(row for row in changed.exceptions if row.row_id == exact.row_id)
    assert row.candidates
    assert not row.candidates[0].itc_eligible
    review = validate_proposals(
        changed,
        [
            Proposal(
                row_id=row.row_id,
                decision="MATCH",
                portal_invoice=row.candidates[0].portal_invoice,
                reason="reverse charge trap",
            )
        ],
        {match.g2b_id for match in changed.exact_matches},
    )
    assert review.rejected
    assert "ITC-ineligible" in review.rejected[0].validation


def test_one_portal_invoice_cannot_be_claimed_by_two_exception_rows():
    purchases, portal, aliases = load()
    result = reconcile(purchases, portal, aliases)
    target = next(row for row in result.exceptions if row.row_id == 35)
    extra = next(row for row in purchases if row.row_id == 35).model_copy(
        update={
            "row_id": 999,
            "cgst": Decimal("3601.50"),
            "sgst": Decimal("3601.50"),
            "total": Decimal("47203.00"),
        }
    )
    changed = reconcile([*purchases, extra], portal, aliases)
    review = validate_proposals(
        changed,
        [
            Proposal(
                row_id=35,
                decision="MATCH",
                portal_invoice=target.candidates[0].portal_invoice,
                reason="first claim",
            ),
            Proposal(
                row_id=999,
                decision="MATCH",
                portal_invoice=target.candidates[0].portal_invoice,
                reason="second claim",
            ),
        ],
        {match.g2b_id for match in changed.exact_matches},
    )
    assert review.rejected
    assert "already claimed" in review.rejected[0].validation


def test_a_duplicate_exact_purchase_is_left_open():
    purchases, portal, aliases = load()
    duplicate = purchases[0].model_copy(update={"row_id": 999})
    changed = reconcile([*purchases, duplicate], portal, aliases)
    assert changed.exact_count == 32
    assert any(row.row_id == 999 for row in changed.exceptions)


def test_duplicate_proposals_for_one_row_are_rejected():
    purchases, portal, aliases = load()
    result = reconcile(purchases, portal, aliases)
    row = next(row for row in result.exceptions if row.row_id == 35)
    proposal = Proposal(
        row_id=35,
        decision="MATCH",
        portal_invoice=row.candidates[0].portal_invoice,
        reason="first",
    )
    review = validate_proposals(result, [proposal, proposal])
    assert len([item for item in review.accepted if item.decision == "MATCH"]) == 1
    assert any("duplicate proposal" in item.validation for item in review.rejected)
    assert review.duplicate_row_ids == [35]


def test_match_without_portal_invoice_uses_the_only_candidate():
    purchases, portal, aliases = load()
    result = reconcile(purchases, portal, aliases)
    row = next(row for row in result.exceptions if row.row_id == 35)
    review = validate_proposals(
        result,
        [Proposal(row_id=35, decision="MATCH", portal_invoice="", reason="candidate")],
    )
    assert review.accepted[0].portal_invoice == row.candidates[0].portal_invoice


def test_escalation_portal_invoice_is_stripped():
    purchases, portal, aliases = load()
    result = reconcile(purchases, portal, aliases)
    review = validate_proposals(
        result,
        [
            Proposal(
                row_id=35,
                decision="ESCALATE",
                portal_invoice="INV/26-27/204",
                reason="not sure",
            )
        ],
    )
    assert review.proposals[0].decision == "ESCALATE"
    assert review.proposals[0].portal_invoice == ""


def test_malformed_inputs_raise_data_error(tmp_path):
    bad_b2b = tmp_path / "bad.json"
    bad_b2b.write_text('{"data":{"docdata":{"b2b":[{"inv":[{}]}]}}}')
    with pytest.raises(DataError):
        load_gstr2b(bad_b2b)

    bad_aliases = tmp_path / "aliases.json"
    bad_aliases.write_text('{"rules":[{"gstin":"27AAACR5055K1Z7"}]}')
    with pytest.raises(DataError):
        load_aliases(bad_aliases)

    bad_csv = tmp_path / "bad.csv"
    bad_csv.write_text("supplier_name\nx\n")
    with pytest.raises(DataError):
        load_purchase_register(bad_csv)


def test_tolerance_is_bounded_and_finite(tmp_path):
    for value in ("-1", "100", "nan", "inf"):
        assert cli.main(["analyze", "--out", str(tmp_path / "out"), "--tolerance-inr", value]) == 1
        assert not (tmp_path / "out").exists()


def test_cli_catches_pydantic_validation_errors(tmp_path, monkeypatch):
    class Tiny(BaseModel):
        value: int

    try:
        Tiny(value="not-an-int")
    except ValidationError as exc:
        error = exc

    def fail(path):
        raise error

    monkeypatch.setattr(cli, "load_gstr2b", fail)
    assert cli.main(["analyze", "--out", str(tmp_path / "out")]) == 1


def test_analysis_writes_only_the_analysis_file(tmp_path):
    assert cli.main(["analyze", "--out", str(tmp_path / "out")]) == 0
    assert (tmp_path / "out" / "analysis.json").exists()
    assert not (tmp_path / "out" / "index.html").exists()


def test_model_omission_blocks_the_commit(tmp_path, monkeypatch):
    fake_batch = ProposalBatch(
        proposals=[
            Proposal(
                row_id=33,
                decision="MATCH",
                portal_invoice="INV/26-27/1015",
                reason="alias",
            )
        ]
    )
    fake_details = {
        "run_id": "fake-run",
        "session_id": "fake-session",
        "thread_id": "fake-thread",
        "run_state": "completed",
        "stats": {},
        "provider_measured": "ollama",
        "model_role_measured": "brain-orchestrator",
        "calls": [],
        "missing_row_ids": [34, 35, 36, 37],
        "blockers": [],
    }
    monkeypatch.setattr(
        cli, "ask_for_proposals", lambda *args, **kwargs: (fake_batch, fake_details)
    )

    def fail_if_commit_called(*args, **kwargs):
        raise AssertionError("commit must not be called when a candidate row was omitted")

    monkeypatch.setattr(cli, "run_commit_turn", fail_if_commit_called)
    out = tmp_path / "run"
    code = cli.main(
        [
            "run",
            "--register",
            str(FIXTURES / "purchase_register.csv"),
            "--gstr2b",
            str(FIXTURES / "gstr2b.json"),
            "--aliases",
            str(FIXTURES / "aliases.json"),
            "--out",
            str(out),
            "--approval",
            "allow",
            "--model-label",
            "fake",
        ]
    )
    assert code == 0
    report = json.loads((out / "run.json").read_text())
    assert report["approval"]["committed"] is False
    assert report["approval"]["review_complete"] is False
    assert report["approval"]["model_missing_row_ids"] == [34, 35, 36, 37]
    assert not (out / "approved_matches.json").exists()
    assert "omitted candidate rows" in report["approval"]["note"]


def test_stale_approved_file_is_removed_before_commit_turn(tmp_path, monkeypatch):
    class FakeResult:
        run_id = "fake"
        session_id = "fake"
        thread_id = "fake"
        run_state = "completed"
        metadata = {"provider": "ollama", "model": "brain-orchestrator"}
        stats = {}
        raw = {"metadata": {}}

    class FakeAgent:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def run(self, *args, **kwargs):
            return FakeResult()

    monkeypatch.setattr(agent_module, "Agent", FakeAgent)
    output = tmp_path / "approved_matches.json"
    output.write_text('{"batch_id":"stale"}')
    pending = tmp_path / "pending.json"
    pending.write_text("{}")
    details, _ = agent_module.run_commit_turn(
        pending_path=pending,
        output_path=output,
        batch_id="new",
        mode="allow",
    )
    assert details["committed"] is False
    assert not output.exists()
