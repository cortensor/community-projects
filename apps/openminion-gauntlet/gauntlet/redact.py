"""Remove secrets and local paths from anything Gauntlet stores or publishes."""

from __future__ import annotations

import re
from pathlib import Path


def redact(text: str) -> str:
    """Strip local home paths and anything that looks like a key from shared text."""
    text = text.replace(str(Path.home()), "~")
    text = re.sub(r"(gsk_|sk-|AIza|AQ\.)[A-Za-z0-9_\-]{12,}", "<redacted-key>", text)
    return re.sub(r"\borg_[A-Za-z0-9]{12,}", "org_<redacted>", text)
