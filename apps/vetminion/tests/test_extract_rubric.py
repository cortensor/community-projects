from pathlib import Path

from vetminion.extract import extract_facts
from vetminion.rubric import score_facts

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def _load(name: str) -> str:
    return (EXAMPLES / name).read_text(encoding="utf-8")


def test_transit_facts():
    facts = extract_facts(_load("transit-listing.txt"), title_hint="Transit")
    assert facts.pool_usd == 1000
    assert facts.winners == 30
    assert "USDC" in facts.payout_assets
    assert facts.entry_fee_usd is None
    assert not facts.requires_deposit_or_volume
    assert facts.requires_social_post


def test_transit_scores_gas():
    result = score_facts(extract_facts(_load("transit-listing.txt")))
    assert result.suggested_verdict == "gas"
    assert result.score >= 60


def test_cortensor_facts_and_flags():
    facts = extract_facts(_load("cortensor-h5.txt"), title_hint="Cortensor Hackathon #5")
    assert facts.pool_usd == 1150
    assert "$COR" in facts.payout_assets
    assert facts.payout_has_staking_lock
    assert facts.requires_kyc
    result = score_facts(facts)
    codes = {f.code for f in result.flags}
    assert "TOKEN_PAYOUT" in codes
    assert "STAKING_LOCK" in codes
    assert "KYC" in codes
    assert result.suggested_verdict in ("conditional", "gas")


def test_fee_trap_is_skip():
    facts = extract_facts(_load("fee-trap-listing.txt"))
    assert facts.entry_fee_usd == 25
    assert facts.requires_deposit_or_volume
    assert facts.requires_wallet_pairing
    assert facts.bans_ai_generated
    result = score_facts(facts)
    assert result.suggested_verdict == "skip"
    assert result.score < 40


def test_evidence_quotes_present():
    facts = extract_facts(_load("transit-listing.txt"))
    assert facts.evidence  # grounded quotes exist
    assert "pool" in facts.evidence
