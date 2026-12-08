"""Seeded, fully offline demonstration fixtures (no credentials or model calls)."""

from __future__ import annotations

from pathlib import Path

DEMO_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "demo"
CLAIM_TEXT = (
    "The trial enrolled 240 participants. The treatment reduced symptoms. "
    "The therapy works for every diagnosed patient."
)
SOURCE_TEXT = (
    "The phase 2 trial enrolled 180 participants at two local clinics. "
    "The treatment reduced symptoms in the enrolled group. "
    "No evidence was collected for other patient populations.\n"
)


def write_demo_fixtures(directory: str | Path | None = None) -> tuple[str, str]:
    """Materialize the three-claim demo without touching user-owned files."""

    target = Path(directory) if directory is not None else DEMO_DIR
    target.mkdir(parents=True, exist_ok=True)
    claim_path = target / "claims.txt"
    source_path = target / "source.txt"
    claim_path.write_text(CLAIM_TEXT + "\n", encoding="utf-8")
    source_path.write_text(SOURCE_TEXT, encoding="utf-8")
    return str(claim_path), str(source_path)
