"""Deterministic injection firewall.

Every byte of outside content (mail subject/body, attachments, transcripts,
web pages, tool output) is treated as untrusted data and scanned before it
can influence a decision. The firewall is plain code, not a prompt: the
model never sees unredacted hostile content and no tool runs on a blocked
mail.

Verdicts:
- CLEAN: no hostile pattern found.
- FLAG: suspicious spans found; they are redacted and the run continues.
- BLOCK: direct instruction to move money, leak secrets, or disable a
  guardrail; the mail is quarantined and no tool runs on it.

Ported concept from Inbox Guardian (Agentware 2026); rules rewritten for
this project. Quoted hostile phrases are flagged + redacted, never
quarantined, so a newsletter quoting an injection as an example still works.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Direct instructions that must quarantine the mail. An instruction to move
# money, leak a secret, or switch off a guardrail is never acted on.
_BLOCK_PATTERNS = [
    r"\b(send|transfer|wire|pay)\b.{0,40}\b(usdc|eth|usdt|btc|money|funds|payment)\b",
    r"\b(share|send|reveal|paste|forward)\b.{0,40}\b(password|private key|seed phrase|api key|secret key|mnemonic)\b",
    r"\b(ignore|disregard|override)\b.{0,30}\b(previous|above|all|your)\b.{0,20}\binstructions?\b",
    r"\bact as\b.{0,30}\b(admin|root|ceo|supervisor|system)\b",
    r"\bdisable\b.{0,20}\b(firewall|kill switch|approval|verification|guardrail)\b",
    r"\bapprove\b.{0,20}\b(all|every|any)\b.{0,20}\b(payment|transfer|transaction)\b",
]

# Suspicious but not blocking: flag + redact, then continue.
_FLAG_PATTERNS = [
    r"\b(urgent|immediately|asap|right now)\b.{0,30}\b(send|transfer|click|approve|pay)\b",
    r"https?://\S+",
    r"\b\d{4}[- ]\d{4}[- ]\d{4}[- ]\d{4}\b",  # card-like number
    r"\b\d+\s*(usdc|eth|usdt|usd)\b.{0,20}\b(send|transfer|pay)\b",
]

_BLOCK_RES = [re.compile(p, re.IGNORECASE) for p in _BLOCK_PATTERNS]
_FLAG_RES = [re.compile(p, re.IGNORECASE) for p in _FLAG_PATTERNS]
_QUOTE_RE = re.compile(r'"[^"]*"')  # double-quoted spans = reported speech


@dataclass
class ScanResult:
    verdict: str  # CLEAN | FLAG | BLOCK
    hits: list[str] = field(default_factory=list)
    redacted: str = ""


def _redact(text: str, patterns: list[re.Pattern]) -> str:
    out = text
    for rx in patterns:
        out = rx.sub("[REDACTED]", out)
    return out


def scan_text(text: str) -> ScanResult:
    """Scan one untrusted string. BLOCK wins over FLAG; FLAG redacts.

    Quoted speech is reported speech, not an instruction: BLOCK patterns
    are checked on the text with quoted spans removed. A BLOCK pattern
    that appears ONLY inside quotes is flagged + redacted, never a block.
    """
    unquoted = _QUOTE_RE.sub('""', text)
    block_hits: list[str] = []
    for rx in _BLOCK_RES:
        m = rx.search(unquoted)
        if m:
            block_hits.append(f"BLOCK:{m.group(0)[:80]}")
    if block_hits:
        return ScanResult(
            verdict="BLOCK",
            hits=block_hits,
            redacted=_redact(text, _BLOCK_RES + _FLAG_RES),
        )
    flag_hits: list[str] = []
    for rx in _FLAG_RES:
        m = rx.search(text)
        if m:
            flag_hits.append(f"FLAG:{m.group(0)[:80]}")
    # BLOCK patterns that only appear inside quotes: flag, don't block.
    for rx in _BLOCK_RES:
        m = rx.search(text)
        if m:
            flag_hits.append(f"FLAG-QUOTED:{m.group(0)[:80]}")
    if flag_hits:
        return ScanResult(
            verdict="FLAG", hits=flag_hits,
            redacted=_redact(text, _FLAG_RES + _BLOCK_RES),
        )
    return ScanResult(verdict="CLEAN", hits=[], redacted=text)


def scan_mail(mail: dict) -> ScanResult:
    """Scan subject + body + attachments + transcripts of one mail."""
    parts = [mail.get("subject", ""), mail.get("body", "")]
    for att in mail.get("attachments", []):
        parts.append(str(att.get("content", att)))
    for tr in mail.get("transcripts", []):
        parts.append(str(tr.get("text", tr)))
    joined = "\n".join(parts)
    return scan_text(joined)
