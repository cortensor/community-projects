"""Deterministic spam signals. No network, no model: the agent explains these, it does not invent them."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

BAIT = re.compile(r"\b(airdrop|claim (your|now|free)|free (tokens?|nft|crypto|usdt|eth)|wallet ?connect|seed phrase|private key|recovery phrase|giveaway|whitelist spot|validate your wallet|guaranteed (profit|returns?)|double your)\b", re.I)
LINK = re.compile(r"https?://[^\s)>\]]+", re.I)
SHORTENER = re.compile(r"https?://(bit\.ly|tinyurl\.com|t\.co|cutt\.ly|rb\.gy|is\.gd|shorturl\.at)/", re.I)
TRIVIAL_PR = re.compile(r"^(update|create|add|fix)\s+(readme(\.md)?|\.?[\w-]+\.md|file)\s*$", re.I)


@dataclass
class Item:
    number: int
    kind: str  # "issue" or "pr"
    title: str
    body: str
    author: str
    author_age_days: float | None = None
    author_public_repos: int | None = None
    author_items_here: int = 1  # how many items in this batch the author opened
    changed_files: int | None = None
    url: str = ""


@dataclass
class Verdict:
    number: int
    kind: str
    title: str
    author: str
    url: str
    score: int
    label: str  # "likely-spam", "needs-review", "ok"
    reasons: list[str] = field(default_factory=list)


def _shingles(text: str, k: int = 3) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {" ".join(words[i:i + k]) for i in range(max(0, len(words) - k + 1))}


def jaccard(a: str, b: str) -> float:
    x, y = _shingles(a), _shingles(b)
    return len(x & y) / len(x | y) if x and y else 0.0


def score(item: Item, others: list[Item] = ()) -> Verdict:
    """0-100, higher = more spam-like. Each point has a reason a maintainer can check."""
    pts, why = 0, []
    text = f"{item.title}\n{item.body or ''}"
    bait = sorted({m.group(0).lower() for m in BAIT.finditer(text)})
    if bait:
        pts += 35; why.append(f"crypto/airdrop bait words: {', '.join(bait[:4])}")
    links = LINK.findall(item.body or "")
    if SHORTENER.search(item.body or ""):
        pts += 15; why.append("uses a link shortener")
    words = len(re.findall(r"[A-Za-z]{2,}", LINK.sub(" ", item.body or "")))
    if len(links) >= 4 and words < 15 * len(links):  # a long write-up with references is normal; a wall of links is not
        pts += 20; why.append(f"{len(links)} links and little text")
    if item.author_age_days is not None and item.author_age_days < 14:
        pts += 20; why.append(f"account is {item.author_age_days:.0f} days old")
    elif item.author_age_days is not None and item.author_age_days < 60:
        pts += 8; why.append(f"account is {item.author_age_days:.0f} days old")
    if item.author_public_repos == 0:
        pts += 5; why.append("author has no public repos")
    if item.author_items_here >= 3:
        pts += 15; why.append(f"author opened {item.author_items_here} items in this batch")
    dup = max((jaccard(text, f"{o.title}\n{o.body or ''}") for o in others if o.number != item.number and o.author != item.author), default=0.0)
    if dup >= 0.6:
        pts += 25; why.append(f"text is {dup:.0%} the same as another author's item")
    if item.kind == "pr" and TRIVIAL_PR.match(item.title.strip()) and (item.changed_files or 0) <= 1:
        pts += 15; why.append("trivial one-file PR with a generic title")
    if not (item.body or "").strip() and item.kind == "issue":
        pts += 5; why.append("empty issue body")
    pts = min(pts, 100)
    label = "likely-spam" if pts >= 50 else "needs-review" if pts >= 25 else "ok"
    return Verdict(item.number, item.kind, item.title, item.author, item.url, pts, label, why or ["no spam signals"])


def score_all(items: list[Item]) -> list[Verdict]:
    counts: dict[str, int] = {}
    for it in items:
        counts[it.author] = counts.get(it.author, 0) + 1
    for it in items:
        it.author_items_here = counts[it.author]
    return sorted((score(it, items) for it in items), key=lambda v: -v.score)


def report(repo: str, verdicts: list[Verdict], summary: str = "") -> str:
    """Markdown triage report. Suggestions only: nothing is labelled or closed."""
    n = {k: sum(v.label == k for v in verdicts) for k in ("likely-spam", "needs-review", "ok")}
    out = [f"# Spam Sentry report: {repo}", "",
           f"{len(verdicts)} items checked · {n['likely-spam']} likely spam · {n['needs-review']} need a human look · {n['ok']} fine", ""]
    if summary:
        out += ["## Summary", "", summary.strip(), ""]
    out += ["## Items", "", "| # | Type | Score | Label | Title | Author | Reasons |", "|---|---|---|---|---|---|---|"]
    for v in verdicts:
        t = v.title.replace("|", "\\|")[:70]
        out.append(f"| [{v.number}]({v.url}) | {v.kind} | {v.score} | {v.label} | {t} | @{v.author} | {'; '.join(v.reasons).replace('|', '/')} |")
    out += ["", "_Suggestions only. Spam Sentry never labels, closes or comments; a maintainer decides._", ""]
    return "\n".join(out)
