"""Plain-language risk flags for one Solana token.

Pure Python, no network. The rules and thresholds match the Secondlook Android app so both
tools give the same answer for the same data. A signal the data source does not report is
shown as "not reported" and is never counted as safe.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

RED, AMBER, GREEN, UNKNOWN = "RED", "AMBER", "GREEN", "UNKNOWN"
# Long-running, issuer-backed mints. Pool age and one day of sell share say little about them, so
# those two checks are skipped for them. Every other check still applies.
ESTABLISHED = {
    "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",  # USDC
    "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB",  # USDT
}
_ORDER = [RED, AMBER, UNKNOWN, GREEN]


@dataclass
class TokenReport:
    address: str
    name: str = "Unknown token"
    symbol: str = "?"
    price_usd: Optional[float] = None
    change_24h_pct: Optional[float] = None
    liquidity_usd: Optional[float] = None
    fdv_usd: Optional[float] = None
    volume_24h_usd: Optional[float] = None
    holders: Optional[int] = None
    top10_pct: Optional[float] = None
    mint_authority: Optional[str] = None  # "yes" / "no" / None
    freeze_authority: Optional[str] = None
    honeypot: Optional[str] = None
    gt_score: Optional[float] = None
    oldest_pool_created_at: Optional[str] = None
    buys_24h: Optional[int] = None
    sells_24h: Optional[int] = None


@dataclass
class Flag:
    level: str
    title: str
    detail: str


@dataclass
class Verdict:
    level: str
    headline: str
    flags: list[Flag] = field(default_factory=list)

    @property
    def not_reported(self) -> int:
        return sum(1 for f in self.flags if f.level == UNKNOWN)


def usd(v: float) -> str:
    if v >= 1e9:
        return f"${v / 1e9:.2f}B"
    if v >= 1e6:
        return f"${v / 1e6:.2f}M"
    if v >= 1e3:
        return f"${v / 1e3:.1f}K"
    return f"${v:.2f}"


def pct(v: float) -> str:
    return f"{v:.1f}%"


def _age(seconds: float) -> str:
    days = int(seconds // 86400)
    if days >= 365:
        return f"{days // 365} yr"
    if days >= 1:
        return f"{days} days"
    hours = int(seconds // 3600)
    if hours >= 1:
        return f"{hours} h"
    return f"{int(seconds // 60)} min"


def _num(v) -> Optional[float]:
    """A number, or None when the value is missing or not a number."""
    if isinstance(v, bool) or v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def evaluate(r: TokenReport, now: Optional[datetime] = None) -> Verdict:
    now = now or datetime.now(timezone.utc)
    flags: list[Flag] = []

    if r.mint_authority == "yes":
        flags.append(Flag(RED, "Supply can still grow", "The mint authority is still set, so new tokens can be created at any time."))
    elif r.mint_authority == "no":
        flags.append(Flag(GREEN, "Supply is fixed", "No mint authority: nobody can create more of this token."))
    else:
        flags.append(Flag(UNKNOWN, "Mint authority not reported", "No mint authority data for this token."))

    if r.freeze_authority == "yes":
        flags.append(Flag(RED, "Tokens can be frozen", "The freeze authority is still set, so the issuer can freeze wallets holding it."))
    elif r.freeze_authority == "no":
        flags.append(Flag(GREEN, "No freeze authority", "Nobody can freeze this token in your wallet."))
    else:
        flags.append(Flag(UNKNOWN, "Freeze authority not reported", "No freeze authority data for this token."))

    if r.honeypot == "yes":
        flags.append(Flag(RED, "Flagged as a honeypot", "Marked as a likely honeypot: buying may work but selling may not."))

    liq = r.liquidity_usd
    if liq is None:
        flags.append(Flag(UNKNOWN, "Liquidity not reported", "No pool liquidity found."))
    elif liq < 10_000:
        flags.append(Flag(RED, "Very thin liquidity", f"Only {usd(liq)} in pools. Even a small sale can move the price hard."))
    elif liq < 100_000:
        flags.append(Flag(AMBER, "Thin liquidity", f"{usd(liq)} in pools. Large orders will slip."))
    else:
        flags.append(Flag(GREEN, "Healthy liquidity", f"{usd(liq)} across pools."))

    t10 = r.top10_pct
    if t10 is None:
        flags.append(Flag(UNKNOWN, "Holder spread not reported", "No holder distribution data."))
    elif t10 > 80:
        flags.append(Flag(RED, "A few wallets hold almost everything", f"Top 10 holders own {pct(t10)} of supply."))
    elif t10 > 50:
        flags.append(Flag(AMBER, "Concentrated holders", f"Top 10 holders own {pct(t10)} of supply."))
    else:
        flags.append(Flag(GREEN, "Holders are spread out", f"Top 10 holders own {pct(t10)} of supply."))

    created = None
    if r.oldest_pool_created_at:
        try:
            created = datetime.fromisoformat(str(r.oldest_pool_created_at).replace("Z", "+00:00"))
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
        except (ValueError, TypeError):
            created = None
    established = r.address in ESTABLISHED
    if established:
        pass  # skipped for established mints
    elif created is None:
        flags.append(Flag(UNKNOWN, "Market age not reported", "No pool creation date was found for this token."))
    else:
        secs = (now - created).total_seconds()
        if secs < 86400:
            flags.append(Flag(RED, "Brand-new market", f"Its oldest top pool is only {_age(secs)} old."))
        elif secs < 7 * 86400:
            flags.append(Flag(AMBER, "Young market", f"Its oldest top pool is {_age(secs)} old."))
        else:
            flags.append(Flag(GREEN, "Established market", f"Its oldest top pool is {_age(secs)} old."))

    b, s = _num(r.buys_24h), _num(r.sells_24h)
    if established:
        pass  # skipped for established mints
    elif b is None or s is None:
        flags.append(Flag(UNKNOWN, "Sell pressure not reported", "No usable 24h buy and sell counts for its busiest pool."))
    elif b + s < 20:
        flags.append(Flag(UNKNOWN, "Sell pressure not reported", f"Only {b + s} trades in the last 24h, too few to judge."))
    else:
        share = s * 100.0 / (b + s)
        if share >= 65:
            flags.append(Flag(AMBER, "Heavy selling today", f"{pct(share)} of the last 24h trades in its top pool were sells ({s} sells, {b} buys)."))

    if r.gt_score is None:
        flags.append(Flag(UNKNOWN, "Trust score not reported", "GeckoTerminal has no trust score for this token."))
    elif r.gt_score < 30:
        flags.append(Flag(AMBER, "Low trust score", f"GeckoTerminal score is {r.gt_score:.0f} out of 100."))

    if r.holders is None:
        flags.append(Flag(UNKNOWN, "Holder count not reported", "No holder count for this token."))
    elif _num(r.holders) is None:
        flags.append(Flag(UNKNOWN, "Holder count not reported", "The holder count was not a number."))
    elif _num(r.holders) < 500:
        flags.append(Flag(AMBER, "Very few holders", f"Only {_num(r.holders):.0f} wallets hold it."))

    if any(f.level == RED for f in flags):
        level = RED
    elif any(f.level == AMBER for f in flags):
        level = AMBER
    elif all(f.level == UNKNOWN for f in flags):
        level = UNKNOWN
    else:
        level = GREEN
    missing = sum(1 for f in flags if f.level == UNKNOWN)
    if level == RED:
        headline = "High risk: read the red flags before you buy"
    elif level == AMBER:
        headline = "Be careful: some warning signs"
    elif level == UNKNOWN:
        headline = "Not enough data to judge"
    elif missing == 0:
        headline = "No red flags in this data"
    else:
        headline = f"No red flags in the reported data; {missing} signal{'' if missing == 1 else 's'} not reported"
    flags.sort(key=lambda f: _ORDER.index(f.level))
    return Verdict(level, headline, flags)
