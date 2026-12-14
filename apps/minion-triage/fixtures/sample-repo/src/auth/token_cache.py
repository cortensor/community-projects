"""In-memory access token cache with TTL checks."""

from __future__ import annotations

from dataclasses import dataclass
import time


@dataclass
class CachedToken:
    token: str
    expires_at: float
    revoked: bool = False


class TokenCache:
    """Caches short-lived API tokens keyed by subject id."""

    def __init__(self) -> None:
        self._entries: dict[str, CachedToken] = {}

    def put(self, subject_id: str, token: str, ttl_seconds: float) -> None:
        self._entries[subject_id] = CachedToken(
            token=token,
            expires_at=time.time() + ttl_seconds,
            revoked=False,
        )

    def revoke(self, subject_id: str) -> None:
        entry = self._entries.get(subject_id)
        if entry is not None:
            entry.revoked = True

    def get_valid_token(self, subject_id: str, now: float | None = None) -> str | None:
        """Return token if valid; bug: ignores revoked flag and allows now == expires_at."""
        entry = self._entries.get(subject_id)
        if entry is None:
            return None
        current = time.time() if now is None else now
        if current <= entry.expires_at:
            return entry.token
        return None
