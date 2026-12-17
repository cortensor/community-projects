"""Deterministic fact extraction from listing text.

Everything here is regex/string work over the listing's own words — no model
involvement — so the agent's judgement is grounded in quotable evidence.
Each extracted fact keeps the verbatim snippet it came from.
"""

from __future__ import annotations

import re

from .models import Facts

_MONEY = r"\$?\s?([0-9][0-9,]*(?:\.[0-9]+)?)\s*(?:USD|USDC|USDT|dollars?)?"


def _snippet(text: str, match: re.Match, width: int = 90) -> str:
    start = max(0, match.start() - 20)
    end = min(len(text), match.end() + width)
    return " ".join(text[start:end].split())[:180]


def _first_money(patterns: list[str], text: str) -> tuple[float | None, str]:
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            raw = m.group(1).replace(",", "")
            try:
                return float(raw), _snippet(text, m)
            except ValueError:
                continue
    return None, ""


def extract_facts(text: str, title_hint: str = "") -> Facts:
    facts = Facts(title=title_hint)
    ev: dict[str, str] = {}

    pool, quote = _first_money(
        [
            _MONEY + r"\s*(?:prize pool|in prizes)",
            r"(?:total (?:proposed )?)?prize pool\s*(?:of|:)\s*" + _MONEY,
            r"pool of\s*" + _MONEY,
            r"prize pool[^0-9$]{0,30}\$\s?([0-9][0-9,]*(?:\.[0-9]+)?)",
        ],
        text,
    )
    if pool is not None:
        facts.pool_usd = pool
        ev["pool"] = quote

    m = re.search(r"(\d+)\s*(?:winners|winning|creators|places|slots)", text, re.I)
    if m:
        facts.winners = int(m.group(1))
        ev["winners"] = _snippet(text, m)

    m = re.search(
        r"(?:deadline|closes|ends?)[^.\n]{0,80}?"
        r"(?:\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{4}|"
        r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2},?\s+\d{4}|"
        r"\d{4}-\d{2}-\d{2})[^.\n]{0,40}",
        text,
        re.I,
    )
    if m:
        facts.deadline_text = " ".join(m.group(0).split())[:160]
        ev["deadline"] = facts.deadline_text

    fee, quote = _first_money(
        [
            r"entry fee[^0-9$]{0,30}" + _MONEY,
            r"registration fee[^0-9$]{0,30}" + _MONEY,
            r"pay\s*" + _MONEY + r"\s*(?:to enter|entry|registration)",
        ],
        text,
    )
    if fee is not None and fee > 0:
        facts.entry_fee_usd = fee
        ev["entry_fee"] = quote
    elif re.search(r"\bfree (?:to enter|entry|registration)\b", text, re.I):
        facts.entry_fee_usd = 0.0
        ev["entry_fee"] = "free entry stated"

    dep = re.search(
        r"(?:deposit|fund (?:your )?wallet|trading volume|minimum (?:deposit|balance)|"
        r"\$\s?[0-9,]+\s*(?:in )?volume|stake\s*\$)",
        text,
        re.I,
    )
    if dep:
        facts.requires_deposit_or_volume = True
        ev["deposit_or_volume"] = _snippet(text, dep)

    pair = re.search(
        r"(?:pair (?:your )?(?:agent )?wallet|connect (?:your )?(?:agent )?wallet|"
        r"qr pairing|scan (?:the )?qr (?:code )?to (?:connect|pair))",
        text,
        re.I,
    )
    if pair:
        facts.requires_wallet_pairing = True
        ev["wallet_pairing"] = _snippet(text, pair)

    ban = re.search(
        r"(?:ai[- ]generated (?:entries|content|submissions)[^.\n]{0,60}"
        r"(?:disqualif|prohibit|not (?:allowed|permitted|eligible))|"
        r"\(not ai generated\)|no ai[- ]generated)",
        text,
        re.I,
    )
    if ban:
        facts.bans_ai_generated = True
        ev["ai_ban"] = _snippet(text, ban)

    kyc = re.search(
        r"\b(?:kyc|identity (?:check|verification)|verify your identity|"
        r"eligibility checks?)\b",
        text,
        re.I,
    )
    if kyc:
        facts.requires_kyc = True
        ev["kyc"] = _snippet(text, kyc)

    assets = []
    for asset in ("USDC", "USDT", "USDG", "GNOT"):
        if re.search(rf"\b{asset}\b", text):
            assets.append(asset)
    for tok in re.findall(r"\$([A-Z]{2,10})\b", text):
        sym = "$" + tok
        if sym not in assets and tok not in ("USD",) and tok not in assets:
            assets.append(sym)
    if re.search(r"paid in \$?[A-Za-z ]*equivalent", text, re.I):
        pass
    facts.payout_assets = assets[:6]
    if assets:
        ev["payout_assets"] = ", ".join(assets[:6])

    lock = re.search(r"(?:staking lock|locked for|one-month lock|vesting)", text, re.I)
    if lock:
        facts.payout_has_staking_lock = True
        ev["staking_lock"] = _snippet(text, lock)

    esc = re.search(r"\bescrow(?:ed)?\b", text, re.I)
    if esc:
        facts.mentions_escrow = True
        ev["escrow"] = _snippet(text, esc)

    post = re.search(
        r"(?:publish|post) (?:an? )?(?:original )?(?:x post|thread|video|post on x)",
        text,
        re.I,
    )
    if post:
        facts.requires_social_post = True
        ev["social_post"] = _snippet(text, post)

    repo = re.search(r"public (?:source )?repository", text, re.I)
    if repo:
        facts.requires_public_repo = True
        ev["public_repo"] = _snippet(text, repo)

    facts.evidence = ev
    return facts
