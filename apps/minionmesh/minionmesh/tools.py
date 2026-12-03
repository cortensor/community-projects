"""Custom OpenMinion tools for MinionMesh.

Two read-only tools over the bundled corpus. Both are declared with
``min_scope="READ_ONLY"`` so OpenMinion's default action policy runs them
without a confirmation prompt (verified in the run transcript).
"""

from __future__ import annotations

from pathlib import Path

from openminion import tool

CORPUS_DIR = Path(__file__).resolve().parent.parent / "corpus"


def _safe_path(name: str) -> Path:
    """Resolve a corpus file name, refusing anything outside the corpus."""
    candidate = (CORPUS_DIR / name).resolve()
    if CORPUS_DIR.resolve() not in candidate.parents:
        raise ValueError(f"refusing to read outside the corpus: {name!r}")
    return candidate


@tool(min_scope="READ_ONLY", idempotent=True)
def list_sources() -> str:
    """List the source documents available in the MinionMesh corpus."""
    names = sorted(p.name for p in CORPUS_DIR.glob("*.md"))
    return "Available sources:\n" + "\n".join(f"- {n}" for n in names)


@tool(min_scope="READ_ONLY", idempotent=True)
def read_source(name: str) -> str:
    """Read one corpus source document by file name, e.g. '01_origins.md'."""
    path = _safe_path(name)
    if not path.exists():
        available = ", ".join(sorted(p.name for p in CORPUS_DIR.glob("*.md")))
        raise FileNotFoundError(
            f"source {name!r} not found. Available sources: {available}"
        )
    return path.read_text(encoding="utf-8")
