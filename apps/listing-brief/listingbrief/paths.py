from __future__ import annotations

from pathlib import Path


class PathNotAllowed(ValueError):
    """Raised when a requested path is outside the listing root."""


def resolve_under_root(root: Path, raw: str | Path) -> Path:
    """Resolve raw against root and reject any path that leaves root."""
    base = root.resolve()
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = base / candidate
    resolved = candidate.resolve()
    try:
        resolved.relative_to(base)
    except ValueError as exc:
        raise PathNotAllowed(f"path escapes the listing root: {raw}") from exc
    return resolved
