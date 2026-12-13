"""Deterministic extraction of CLI, Python import, and path claims from Markdown."""

from __future__ import annotations

import hashlib
import re
import shlex
from typing import Iterable

from driftguard.domain.models import Claim, ClaimKind

_SHELL_FENCE_LANGS = {"bash", "sh", "shell", "console", "zsh", "powershell", "ps1"}
_PY_FENCE_LANGS = {"python", "py"}
_PROMPT_PREFIX_RE = re.compile(r"^\s*(?:\$|PS[^>]*>)\s+")
_FROM_IMPORT_RE = re.compile(r"^\s*from\s+([a-zA-Z_][\w\.]*)\s+import\s+(.+)$")
_PLAIN_IMPORT_RE = re.compile(r"^\s*import\s+([a-zA-Z_][\w\.]*)(?:\s+as\s+\w+)?\s*$")
_INLINE_PATH_RE = re.compile(
    r"`((?:docs|examples|scripts|src|tests|skills|fixtures)/[A-Za-z0-9_.\-/]+)`"
)
_PLACEHOLDER_TOKEN_RE = re.compile(r"^(?:<[^<>]+>|\[[^\[\]]+\]|\{[^{}]+\}|\.\.\.)$")


def is_placeholder_token(token: str) -> bool:
    """Return True if a token is clearly documentation placeholder syntax."""
    stripped = token.strip().strip("\"'")
    if not stripped:
        return True
    if _PLACEHOLDER_TOKEN_RE.match(stripped):
        return True
    return "<" in stripped and ">" in stripped


def _make_claim_id(kind: ClaimKind, source_file: str, line_number: int, raw_text: str) -> str:
    payload = f"{kind.value}|{source_file}|{line_number}|{raw_text}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:12]


def _safe_split_shell(line: str) -> list[str]:
    try:
        return shlex.split(line, posix=True)
    except ValueError:
        return line.split()


def _extract_cli_claim(
    line: str,
    source_file: str,
    line_number: int,
    cli_binaries: set[str],
) -> Claim | None:
    cleaned = _PROMPT_PREFIX_RE.sub("", line).strip()
    if not cleaned or cleaned.startswith("#"):
        return None
    tokens = _safe_split_shell(cleaned)
    if not tokens:
        return None
    binary = tokens[0]
    if binary not in cli_binaries:
        return None
    return Claim(
        claim_id=_make_claim_id(ClaimKind.CLI_COMMAND, source_file, line_number, cleaned),
        kind=ClaimKind.CLI_COMMAND,
        source_file=source_file,
        line_number=line_number,
        raw_text=cleaned,
        tokens=tokens,
    )


def _extract_python_imports(
    line: str,
    source_file: str,
    line_number: int,
) -> list[Claim]:
    stripped = line.strip()
    if not stripped or stripped.startswith("#"):
        return []
    from_match = _FROM_IMPORT_RE.match(stripped)
    if from_match:
        module_name = from_match.group(1)
        symbols_raw = from_match.group(2).split("#", 1)[0].strip("() ")
        claims: list[Claim] = []
        for part in symbols_raw.split(","):
            sym = part.strip().split(" as ")[0].strip()
            if not sym or sym == "*" or is_placeholder_token(sym):
                continue
            claims.append(
                Claim(
                    claim_id=_make_claim_id(ClaimKind.PYTHON_IMPORT, source_file, line_number, f"{module_name}:{sym}"),
                    kind=ClaimKind.PYTHON_IMPORT,
                    source_file=source_file,
                    line_number=line_number,
                    raw_text=stripped,
                    tokens=[module_name, sym],
                )
            )
        return claims

    plain_match = _PLAIN_IMPORT_RE.match(stripped)
    if not plain_match:
        return []
    module_name = plain_match.group(1)
    return [
        Claim(
            claim_id=_make_claim_id(ClaimKind.PYTHON_IMPORT, source_file, line_number, module_name),
            kind=ClaimKind.PYTHON_IMPORT,
            source_file=source_file,
            line_number=line_number,
            raw_text=stripped,
            tokens=[module_name],
        )
    ]


def _extract_inline_paths(line: str, source_file: str, line_number: int) -> list[Claim]:
    claims: list[Claim] = []
    for match in _INLINE_PATH_RE.finditer(line):
        rel_path = match.group(1).rstrip(".,:;")
        if "<" in rel_path or "*" in rel_path or "{" in rel_path:
            continue
        claims.append(
            Claim(
                claim_id=_make_claim_id(ClaimKind.REPO_PATH, source_file, line_number, rel_path),
                kind=ClaimKind.REPO_PATH,
                source_file=source_file,
                line_number=line_number,
                raw_text=rel_path,
                tokens=[rel_path],
            )
        )
    return claims


def extract_claims_from_markdown(
    markdown_text: str,
    source_file: str,
    cli_binaries: Iterable[str] = (),
) -> list[Claim]:
    """Extract deterministic CLI, Python import, and repository path claims."""
    binaries_set = {b.strip() for b in cli_binaries if b.strip()}
    claims: list[Claim] = []
    seen_ids: set[str] = set()
    fence_lang: str | None = None

    def _add(claim: Claim | None) -> None:
        if claim is None or claim.claim_id in seen_ids:
            return
        seen_ids.add(claim.claim_id)
        claims.append(claim)

    for line_no, raw_line in enumerate(markdown_text.splitlines(), start=1):
        stripped = raw_line.strip()
        if stripped.startswith("```"):
            lang = stripped[3:].strip().lower().split()[0] if stripped[3:].strip() else ""
            fence_lang = None if fence_lang is not None else lang
            continue

        if fence_lang is None:
            for path_claim in _extract_inline_paths(raw_line, source_file, line_no):
                _add(path_claim)
            continue

        if fence_lang in _SHELL_FENCE_LANGS or fence_lang == "":
            _add(_extract_cli_claim(raw_line, source_file, line_no, binaries_set))
        if fence_lang in _PY_FENCE_LANGS:
            for import_claim in _extract_python_imports(raw_line, source_file, line_no):
                _add(import_claim)

    return claims
