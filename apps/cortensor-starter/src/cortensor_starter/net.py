"""One place to build HTTP clients, so tests can swap in a mock transport."""

from __future__ import annotations

import httpx

from . import __version__

USER_AGENT = f"cortensor-starter/{__version__}"


def make_client(timeout: float = 10.0, transport: httpx.BaseTransport | None = None) -> httpx.Client:
    return httpx.Client(
        timeout=timeout,
        headers={"User-Agent": USER_AGENT},
        transport=transport,
        follow_redirects=True,
    )
