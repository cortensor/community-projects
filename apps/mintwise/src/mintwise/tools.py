"""The tools the agent may call. Every one is declared read-only except watch_token.

Each tool records what it returned in a ledger. The ledger is the only source of facts for the
final brief: the grounding check compares the model's numbers against it.
"""

from __future__ import annotations

import json
import os
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

from openminion import tool

from . import sources
from .flags import GREEN, TokenReport, Verdict, evaluate, usd


@dataclass
class Entry:
    mint: str
    symbol: str
    name: str
    level: str
    headline: str
    price_usd: Optional[float]
    liquidity_usd: Optional[float]
    problems: list[str]  # RED, AMBER and not-reported flag lines
    green_count: int


@dataclass
class Ledger:
    """Everything the tools returned during one run."""

    texts: list[str] = field(default_factory=list)
    entries: list[Entry] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    wallet: Optional[str] = None
    calls: list[str] = field(default_factory=list)
    allowed: list[str] = field(default_factory=list)  # addresses the user asked about; tools only touch these

    def all_text(self) -> str:
        return "\n".join(self.texts)


_lock = threading.Lock()
LEDGER = Ledger()


def reset_ledger() -> Ledger:
    global LEDGER
    with _lock:
        LEDGER = Ledger()
        return LEDGER


def record(entry: "Entry") -> None:
    """Keep one entry per mint, newest data wins."""
    LEDGER.entries[:] = [e for e in LEDGER.entries if e.mint != entry.mint] + [entry]


def allow(addresses: list[str]) -> None:
    for a in addresses:
        if a not in LEDGER.allowed:
            LEDGER.allowed.append(a)


def _distance(a: str, b: str) -> int:
    if abs(len(a) - len(b)) > 3:
        return 99
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def snap(address: str) -> Optional[str]:
    """Map the address the model typed back to the address the user gave.

    A small model sometimes changes a letter's case or drops a character when it copies a long
    address. Tools only act on addresses the user supplied: a near match (up to 3 edits) is
    corrected, anything else is refused. With no allowed list (direct library use) it passes through.
    """
    if not LEDGER.allowed or address in LEDGER.allowed:
        return address
    best = min(LEDGER.allowed, key=lambda a: _distance(address.lower(), a.lower()))
    return best if _distance(address.lower(), best.lower()) <= 3 else None


def entry_from(report: TokenReport, verdict: Verdict) -> Entry:
    probs = [f"[{f.level}] {f.title}: {f.detail}" for f in verdict.flags if f.level != GREEN]
    return Entry(
        mint=report.address, symbol=report.symbol, name=report.name, level=verdict.level, headline=verdict.headline,
        price_usd=report.price_usd, liquidity_usd=report.liquidity_usd, problems=probs,
        green_count=sum(1 for f in verdict.flags if f.level == GREEN),
    )


def render(e: Entry) -> str:
    price = "no price" if e.price_usd is None else f"price {_price(e.price_usd)}"
    liq = "liquidity not reported" if e.liquidity_usd is None else f"liquidity {usd(e.liquidity_usd)}"
    lines = [f"TOKEN {e.symbol} ({e.name}) mint {e.mint}", f"  result: {e.level}: {e.headline}", f"  {price}; {liq}"]
    lines += [f"  {p}" for p in e.problems] or ["  no red, amber or not-reported flags"]
    lines.append(f"  {e.green_count} checks passed")
    return "\n".join(lines)


def _price(v: float) -> str:
    if v >= 1:
        return f"${v:,.2f}"
    if v >= 0.01:
        return f"${v:.4f}"
    from decimal import Decimal

    return "$" + format(Decimal(f"{v:.3g}"), "f")


def check_one(mint: str) -> Entry:
    report = sources.token_report(mint)
    return entry_from(report, evaluate(report))


@tool(min_scope="READ_ONLY", idempotent=True, description="Check one Solana token by its mint address (or several, separated by commas). Returns a plain-language risk result with flags. Read-only.")
def check_token(mint: str) -> str:
    out = []
    for typed in [x.strip() for x in mint.split(",") if x.strip()][:5]:
        m = snap(typed)
        LEDGER.calls.append("check_token " + ("<refused>" if m is None else typed if m == typed else f"{typed} -> {m}"))
        if m is None:
            msg = "TOKEN (unlisted address): refused. That address is not one the user asked about."
            LEDGER.notes.append(msg)
            out.append(msg)
            continue
        try:
            e = check_one(m)
            record(e)
            out.append(render(e))
        except (sources.SourceError, ValueError, KeyError, TypeError, AttributeError) as err:
            why = err if isinstance(err, sources.SourceError) else "the data source returned something unreadable"
            msg = f"TOKEN {m}: could not be checked ({why}). Treat as unchecked, not as safe."
            LEDGER.notes.append(msg)
            out.append(msg)
    text = "\n".join(out)
    LEDGER.texts.append(text)
    return text


@tool(min_scope="READ_ONLY", idempotent=True, description="Scan a public Solana wallet address: list its biggest priced tokens and check each one. Read-only, never connects to the wallet.")
def scan_wallet(owner: str, max_tokens: int = 5) -> str:
    typed = owner
    owner = snap(owner) or ""
    LEDGER.calls.append("scan_wallet " + ("<refused>" if not owner else typed if owner == typed else f"{typed} -> {owner}"))
    if not owner:
        text = "WALLET (unlisted address): refused. That address is not one the user asked about."
        LEDGER.notes.append(text)
        LEDGER.texts.append(text)
        return text
    LEDGER.wallet = owner
    try:
        held = sources.wallet_tokens(owner)
    except sources.SourceError as err:
        text = f"WALLET {owner}: could not be read ({err})."
        LEDGER.notes.append(text)
        LEDGER.texts.append(text)
        return text
    quotes = sources.quotes(list(held)) if held else {}
    priced = sorted(((held[m] * (q["price"] or 0.0), m) for m, q in quotes.items() if q.get("price")), reverse=True)
    top = [m for _, m in priced[: max(1, min(int(max_tokens), 8))]]
    unpriced = len(held) - len(priced)
    lines = [f"WALLET {owner} holds {len(held)} token types; {len(priced)} have market data."]
    for value, m in priced[: len(top)]:
        lines.append(f"  holding {quotes[m]['symbol']} {m}: about {usd(value)}")
    if unpriced > 0:
        note = f"{unpriced} token types have no market data and were not checked. Unpriced tokens in a wallet are often unsolicited airdrops. Do not click or interact with them."
        LEDGER.notes.append(note)
        lines.append("  " + note)
    for m in top:
        try:
            e = check_one(m)
        except (sources.SourceError, ValueError, KeyError, TypeError, AttributeError) as err:
            why = err if isinstance(err, sources.SourceError) else "the data source returned something unreadable"
            msg = f"TOKEN {m}: could not be checked ({why}). Treat as unchecked, not as safe."
            LEDGER.notes.append(msg)
            lines.append(msg)
            continue
        record(e)
        lines.append(render(e))
    text = "\n".join(lines)
    LEDGER.texts.append(text)
    return text


WATCHLIST_PATH = Path(os.environ.get("MINTWISE_WATCHLIST", "var/watchlist.json"))


@tool(description="Add a token mint address to the local watchlist file on this computer. Changes a local file, so it needs the user's approval.")
def watch_token(mint_address: str, note: str = "") -> str:
    snapped = snap(mint_address) if sources.is_address(mint_address) else None
    if snapped is None:
        return "Not added: that is not a mint address from this conversation."
    mint = snapped
    WATCHLIST_PATH.parent.mkdir(parents=True, exist_ok=True)
    data = json.loads(WATCHLIST_PATH.read_text()) if WATCHLIST_PATH.exists() else {}
    data[mint] = {"note": note[:200]}
    WATCHLIST_PATH.write_text(json.dumps(data, indent=2) + "\n")
    return f"Added {mint} to the watchlist ({len(data)} saved)."


READ_ONLY_TOOLS = [check_token, scan_wallet]
