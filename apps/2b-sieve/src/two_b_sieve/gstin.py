"""GSTIN checksum and invoice-number normalisation helpers."""

from __future__ import annotations

import re
from string import ascii_uppercase, digits

_ALPHABET = digits + ascii_uppercase
_VALUE = {char: index for index, char in enumerate(_ALPHABET)}
_GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")


def _check_digit(first_fourteen: str) -> str:
    total = 0
    for index, char in enumerate(first_fourteen):
        value = _VALUE[char]
        if index % 2:
            value *= 2
            value = value // 36 + value % 36
        total += value
    return _ALPHABET[(36 - total % 36) % 36]


def is_valid_gstin(value: str) -> bool:
    """Return whether ``value`` has the structure and mod-36 check digit."""
    candidate = str(value or "").strip().upper()
    if not _GSTIN_RE.fullmatch(candidate):
        return False
    return _check_digit(candidate[:14]) == candidate[14]


def make_gstin(state_code: str, pan: str) -> str:
    """Build a checksum-valid GSTIN for synthetic fixtures."""
    base = f"{state_code}{pan.upper()}1Z"
    return base + _check_digit(base)


def normalise_invoice_number(value: str) -> str:
    """Remove spaces and punctuation, but keep leading zeroes and digits."""
    return re.sub(r"[^A-Za-z0-9]", "", str(value or "")).upper()
