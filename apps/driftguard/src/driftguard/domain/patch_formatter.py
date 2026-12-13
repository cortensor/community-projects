"""Pure unified diff formatter for non-destructive doc patch proposals."""

from __future__ import annotations

import difflib


def build_unified_diff(target_file: str, original_text: str, updated_text: str) -> str:
    """Return a clean git-apply compatible unified diff for a target file."""
    if original_text == updated_text:
        return ""
    original_lines = original_text.splitlines(keepends=True)
    updated_lines = updated_text.splitlines(keepends=True)
    diff_lines = difflib.unified_diff(
        original_lines,
        updated_lines,
        fromfile=f"a/{target_file}",
        tofile=f"b/{target_file}",
        lineterm="\n",
    )
    return "".join(diff_lines)
