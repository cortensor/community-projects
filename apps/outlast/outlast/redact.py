"""Keep secrets out of what Outlast stores.

An error text can carry one. A provider may repeat the key it was sent in the body of
its error, and OpenMinion passes that body on in the message of its ProviderError.
Outlast keeps the message of a failed step in its job store, so the text is cleaned
before it is cut to length and written: a key cut in half is still most of a key.

What counts as a secret is the value of any environment variable whose name says so
(KEY, TOKEN, SECRET, PASSWORD). That covers the provider keys and the A2A token, which
are the only secrets Outlast is ever handed, without a list of providers to keep up.
"""

from __future__ import annotations

import os
import re

MASK = "***"
SHORTEST = 8  # a value shorter than this is a flag or a number, not a secret
_SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|PASSWD", re.IGNORECASE)


def secrets() -> list[str]:
    """The secret values in the environment now, longest first, so that a secret which
    contains another is replaced whole."""
    found = {
        value for name, value in os.environ.items()
        if _SECRET_NAME.search(name) and len(value) >= SHORTEST
    }
    return sorted(found, key=len, reverse=True)


def scrub(text: str) -> str:
    """`text` with every secret value replaced by `***`."""
    for value in secrets():
        if value in text:
            text = text.replace(value, MASK)
    return text
