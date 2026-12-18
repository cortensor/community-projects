#!/usr/bin/env python3
"""Scan git-tracked files for secret shapes and personal directory prefixes.

Stdlib only. Walks ``git ls-files`` and prints each hit as
``file:line:pattern_id``. Exits 1 when any hit remains, 0 when the tree is
clean, and 2 on usage or scan errors.

The four patterns in ``policies/secret_patterns.json`` are always loaded.
Generic token shapes are added here. Personal directory prefixes are reported
with an empty allowlist (``PATH_ALLOWLIST``): nothing is accepted unless an
owner adds an entry.

A ``gitleaks`` binary on ``PATH`` is announced and not executed. The regex
scan does not depend on it.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

# These source strings do not match themselves: a metacharacter follows the prefix.
GENERIC_PATTERNS: tuple[tuple[str, str], ...] = (
    ("openai_api_key", r"sk-[A-Za-z0-9]{20,}"),
    ("slack_token", r"xox[baprs]-"),
    ("google_api_key", r"AIza[0-9A-Za-z_-]{35}"),
)

# Assembled so this file does not contain the contiguous prefixes it searches for.
PERSONAL_PATHS: tuple[tuple[str, str], ...] = (
    ("personal_home", "/" + "home" + "/"),
    ("personal_users", "/" + "Users" + "/"),
    ("personal_workspace", "/" + "workspace" + "/"),
)

# Relative paths, or exact line texts, that may contain a personal prefix.
# Empty by default: every personal path is a hit.
PATH_ALLOWLIST: tuple[str, ...] = ()

AWS_DOC_EXAMPLE = "AKIAIOSFODNN7EXAMPLE"
DUMMY_VALUE = "mock-not-a-real-key"
PATTERNS_REL = "policies/secret_patterns.json"


class ScanError(Exception):
    """The tree could not be scanned."""


def load_patterns(root: Path) -> list[tuple[str, re.Pattern[str]]]:
    path = root / PATTERNS_REL
    if not path.is_file():
        raise ScanError(f"missing {PATTERNS_REL}")
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ScanError(f"invalid {PATTERNS_REL}: {exc}") from exc
    patterns: list[tuple[str, re.Pattern[str]]] = []
    for entry in entries:
        try:
            pattern_id = entry["pattern_id"]
            compiled = re.compile(entry["regex"])
        except (KeyError, TypeError, re.error) as exc:
            raise ScanError(f"invalid pattern entry: {exc}") from exc
        patterns.append((pattern_id, compiled))
    patterns.extend((pattern_id, re.compile(expr)) for pattern_id, expr in GENERIC_PATTERNS)
    return patterns


def tracked_files(root: Path) -> list[str]:
    proc = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z"],
        check=False,
        capture_output=True,
    )
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", errors="replace").strip()
        raise ScanError(detail or "git ls-files failed")
    text = proc.stdout.decode("utf-8", errors="surrogateescape")
    return [name for name in text.split("\0") if name]


def regex_source_line(rel: str, line: str) -> bool:
    """True for pattern-definition lines in the secret-pattern policy."""
    return rel == PATTERNS_REL and '"regex"' in line


def secret_allowed(match: re.Match[str]) -> bool:
    text = match.group(0)
    return text == AWS_DOC_EXAMPLE or DUMMY_VALUE in text


def path_allowed(rel: str, line: str) -> bool:
    return rel in PATH_ALLOWLIST or line.strip() in PATH_ALLOWLIST


def hits_on_line(rel: str, lineno: int, line: str, patterns: list[tuple[str, re.Pattern[str]]]) -> list[str]:
    found: list[str] = []
    if not regex_source_line(rel, line):
        for pattern_id, pattern in patterns:
            if any(not secret_allowed(match) for match in pattern.finditer(line)):
                found.append(f"{rel}:{lineno}:{pattern_id}")
    if not path_allowed(rel, line):
        for pattern_id, needle in PERSONAL_PATHS:
            if needle in line:
                found.append(f"{rel}:{lineno}:{pattern_id}")
    return found


def read_text(path: Path) -> str | None:
    """Return text to scan. Symlinks contribute their target, not the target body."""
    if path.is_symlink():
        return path.readlink().as_posix()
    if not path.is_file():
        raise ScanError(f"tracked file missing: {path}")
    data = path.read_bytes()
    if b"\0" in data:
        return None
    return data.decode("utf-8", errors="replace")


def scan_repo(root: Path) -> list[str]:
    patterns = load_patterns(root)
    hits: list[str] = []
    for rel in tracked_files(root):
        text = read_text(root / rel)
        if text is None:
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            hits.extend(hits_on_line(rel, lineno, line, patterns))
    hits.sort(key=lambda hit: (hit.rsplit(":", 2)[0], int(hit.rsplit(":", 2)[1]), hit.rsplit(":", 2)[2]))
    return hits


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv if argv is None else argv)
    if len(args) > 2:
        print("usage: check_secrets.py [repo]", file=sys.stderr)
        return 2
    root = Path(args[1]).resolve() if len(args) == 2 else Path(__file__).resolve().parent.parent
    if shutil.which("gitleaks"):
        print("gitleaks: found on PATH; not used", file=sys.stderr)
    try:
        hits = scan_repo(root)
    except ScanError as exc:
        print(f"check_secrets: {exc}", file=sys.stderr)
        return 2
    for hit in hits:
        print(hit)
    if hits:
        print(f"check_secrets: {len(hits)} hit(s)", file=sys.stderr)
        return 1
    print("check_secrets: clean", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
