"""End-to-end workflow tests on the zero-key echo provider.

These run the real OpenMinion runtime (sessions, tool registration, approval
gate in our workflow) with no API key and no network.
"""
from datetime import datetime, timezone
from pathlib import Path

from evidence_desk.config import ProviderSettings
from evidence_desk.memory_store import ClaimMemory
from evidence_desk.workflow import verify_claim

ROOT = Path(__file__).resolve().parent.parent
SOURCE = str(ROOT / "fixtures" / "northwind-release.md")
REFERENCE = datetime(2026, 12, 12, 3, 0, tzinfo=timezone.utc)
ECHO = ProviderSettings("echo")


def _verify(tmp_path, claim, memory, **kwargs):
    return verify_claim(
        claim,
        [SOURCE],
        memory=memory,
        settings=ECHO,
        workdir=tmp_path / "work",
        reference_time=REFERENCE,
        **kwargs,
    )


def test_supported_claim_echo(tmp_path):
    with ClaimMemory(tmp_path / "claims.db") as memory:
        result = _verify(
            tmp_path,
            "Northwind Rail revenue rose 12% to $4.2 million in the third quarter",
            memory,
        )
    assert result.verdict.verdict == "supported"
    assert result.mode == "deterministic-fallback"
    assert result.reviewer.agree
    assert result.verdict.supporting_quotes


def test_unsupported_figure_echo(tmp_path):
    with ClaimMemory(tmp_path / "claims.db") as memory:
        result = _verify(
            tmp_path,
            "Northwind Rail revenue rose 18% to $5.1 million in the third quarter",
            memory,
        )
    assert result.verdict.verdict == "unsupported"
    assert not result.verdict.figure_check.consistent


def test_duplicate_second_run_echo(tmp_path):
    with ClaimMemory(tmp_path / "claims.db") as memory:
        _verify(
            tmp_path,
            "Northwind Rail revenue rose 12% to $4.2 million in the third quarter",
            memory,
        )
        result = _verify(
            tmp_path,
            "In Q3, Northwind Rail revenue rose 12% to $4.2 million",
            memory,
        )
    assert result.verdict.verdict == "duplicate"
    assert result.mode == "duplicate-memory"


def test_approval_denied_writes_nothing(tmp_path):
    packet = tmp_path / "packet.md"
    with ClaimMemory(tmp_path / "claims.db") as memory:
        result = _verify(
            tmp_path,
            "Northwind Rail revenue rose 12% to $4.2 million in the third quarter",
            memory,
            packet_path=str(packet),
            approval_callback=lambda *_: False,
        )
    assert result.approval_requested
    assert not result.packet_written
    assert not packet.exists()


def test_approval_granted_writes_packet(tmp_path):
    packet = tmp_path / "packet.md"
    with ClaimMemory(tmp_path / "claims.db") as memory:
        result = _verify(
            tmp_path,
            "Northwind Rail revenue rose 12% to $4.2 million in the third quarter",
            memory,
            packet_path=str(packet),
            approval_callback=lambda *_: True,
        )
    assert result.packet_written
    content = packet.read_text()
    assert "supported" in content
    assert "revenue rose 12%" in content
