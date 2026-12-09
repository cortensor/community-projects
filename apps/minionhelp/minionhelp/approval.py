"""Operator approval decisions for MinionHelp.

The runtime's action policy routes approval-gated tools through a
callback; the CLI asks the operator on stdin. This module holds the
pure decision rule so it is unit-testable without I/O.
"""

from __future__ import annotations

AFFIRMATIVE_TOKENS = ("yes", "y", "proceed", "go", "confirm", "sure")


def parse_approval_decision(text: str | None) -> bool:
    """True only for an affirmative operator answer (None/EOF -> False)."""
    if text is None:
        return False
    return text.strip().lower() in AFFIRMATIVE_TOKENS
