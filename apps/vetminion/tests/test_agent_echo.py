"""End-to-end echo runs: SDK executes tools, policy gates the write."""

from pathlib import Path

from vetminion.agent import vet_listing
from vetminion.offline import install_offline_completer

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def _run(tmp_path: Path, approval: str):
    source = str(EXAMPLES / "transit-listing.txt")
    install_offline_completer(source)
    return vet_listing(
        source,
        home=tmp_path / "home",
        out_dir=tmp_path / "out",
        ledger_path=tmp_path / "home" / "vetting-ledger.jsonl",
        provider="echo",
        model=None,
        approval=approval,
        session_id="test-transit",
    )


def test_echo_run_approved_writes_brief(tmp_path):
    verdict = _run(tmp_path, "yes")
    assert verdict.verdict == "gas"
    assert verdict.score >= 60
    brief = tmp_path / "out" / "VETTING_BRIEF.md"
    assert brief.exists()
    assert "gas" in brief.read_text(encoding="utf-8")
    ledger = tmp_path / "home" / "vetting-ledger.jsonl"
    assert ledger.exists() and "gas" in ledger.read_text(encoding="utf-8")


def test_echo_run_denied_writes_nothing(tmp_path):
    verdict = _run(tmp_path, "no")
    assert verdict.verdict == "gas"  # verdict still produced
    assert not (tmp_path / "out" / "VETTING_BRIEF.md").exists()


def test_echo_run_fee_trap_skips(tmp_path):
    source = str(EXAMPLES / "fee-trap-listing.txt")
    install_offline_completer(source)
    verdict = vet_listing(
        source,
        home=tmp_path / "home",
        out_dir=tmp_path / "out",
        ledger_path=tmp_path / "home" / "vetting-ledger.jsonl",
        provider="echo",
        model=None,
        approval="yes",
        session_id="test-fee-trap",
    )
    assert verdict.verdict == "skip"
    assert any("DEPOSIT" in f or "AI_BANNED" in f for f in verdict.red_flags)
