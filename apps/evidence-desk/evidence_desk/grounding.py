"""Deterministic grounding: exact quotes, figures, dates.

Everything in this module is plain Python with no model involved. That is
deliberate: in evidence work the load-bearing facts (does the source really
say this? do the numbers match? how old is it?) must be checkable without
trusting a language model. The model synthesises a verdict *on top of* this
bundle, and its cited quotes are re-verified against these offsets.
"""
from __future__ import annotations

import html
import re
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .models import FigureCheck, Freshness, Quote

STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "by",
    "with", "at", "from", "is", "are", "was", "were", "be", "been", "it",
    "its", "this", "that", "as", "an", "will", "has", "have", "had",
}

_FIGURE_RE = re.compile(
    r"(?:US\$|\$|€|£)?\d{1,3}(?:,\d{3})*(?:\.\d+)?\s?(?:%|percent|million|billion|thousand|M|B|K)?"
    r"|(?:US\$|\$|€|£)\d+(?:\.\d+)?"
)
_DATE_RES = [
    re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"),
    re.compile(
        r"\b(January|February|March|April|May|June|July|August|September|"
        r"October|November|December)\s+(\d{1,2}),?\s+(\d{4})\b"
    ),
    re.compile(
        r"\b(\d{1,2})\s+(January|February|March|April|May|June|July|August|"
        r"September|October|November|December)\s+(\d{4})\b"
    ),
]
_MONTHS = {
    name: i + 1
    for i, name in enumerate(
        ["January", "February", "March", "April", "May", "June", "July",
         "August", "September", "October", "November", "December"]
    )
}
# Sentence = run of text ending in . ! or ?, but a '.' between digits is a
# decimal point ("$4.2 million"), not a sentence boundary.
_SENTENCE_RE = re.compile(r"(?:[^.!?\n]|\.(?=\d)|(?<=\d)\.)+[.!?]")
_TOKEN_RE = re.compile(r"[a-z]+|\d+(?:\.\d+)?%?")
# Time-period filler differs between paraphrases ("third quarter" vs "Q3")
# and should not decide duplicate identity; entity + figures should.
_PERIOD_TOKENS = {
    "quarter", "q1", "q2", "q3", "q4", "first", "second", "third", "fourth",
}


@dataclass
class Source:
    source_id: str
    origin: str  # file path or URL
    text: str


def read_source(origin: str) -> Source:
    """Read a local file or fetch a URL (HTML is crudely text-extracted)."""
    if origin.startswith(("http://", "https://")):
        request = urllib.request.Request(
            origin, headers={"User-Agent": "EvidenceDesk/0.1 (+hackathon demo)"}
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read().decode("utf-8", errors="replace")
        text = _html_to_text(raw) if "<html" in raw[:2000].lower() else raw
        source_id = origin.rstrip("/").rsplit("/", 1)[-1] or origin
    else:
        path = Path(origin)
        text = path.read_text(encoding="utf-8")
        source_id = path.name
    return Source(source_id=source_id, origin=origin, text=text)


def _html_to_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", raw)
    raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    return re.sub(r"\s+", " ", html.unescape(raw)).strip()


def tokens(text: str) -> set[str]:
    return {
        t
        for t in _TOKEN_RE.findall(text.lower())
        if t not in STOPWORDS
        and t not in _PERIOD_TOKENS
        and (len(t) > 2 or t[0].isdigit())
    }


def sentences_with_offsets(text: str) -> list[tuple[str, int, int]]:
    out = []
    for match in _SENTENCE_RE.finditer(text):
        sentence = match.group(0)
        stripped = sentence.strip()
        if len(stripped) < 12:
            continue
        start = match.start() + (len(sentence) - len(sentence.lstrip()))
        out.append((stripped, start, start + len(stripped)))
    return out


def extract_figures(text: str) -> list[str]:
    figures = []
    for match in _FIGURE_RE.finditer(text):
        value = match.group(0).strip()
        # skip bare years and tiny integers that are usually not evidence
        if re.fullmatch(r"(19|20)\d{2}", value):
            continue
        if re.fullmatch(r"\d", value):
            continue
        # skip digits glued to a letter, e.g. the "3" in "Q3"
        if match.start() > 0 and text[match.start() - 1].isalpha():
            continue
        if value not in figures:
            figures.append(value)
    return figures


def _normalise_figure(figure: str) -> str:
    return re.sub(r"[\s,]", "", figure.lower()).replace("percent", "%")


def check_figures(claim: str, sources: list[Source]) -> FigureCheck:
    claim_figures = extract_figures(claim)
    source_figures = {
        _normalise_figure(f) for source in sources for f in extract_figures(source.text)
    }
    matched, mismatched = [], []
    for figure in claim_figures:
        (matched if _normalise_figure(figure) in source_figures else mismatched).append(figure)
    return FigureCheck(
        claim_figures=claim_figures,
        matched_figures=matched,
        mismatched_figures=mismatched,
        consistent=not mismatched,
    )


def extract_quotes(claim: str, source: Source, max_quotes: int = 3) -> list[Quote]:
    """Rank source sentences by claim-token overlap; return exact quotes."""
    claim_tokens = tokens(claim)
    claim_figures = {_normalise_figure(f) for f in extract_figures(claim)}
    scored = []
    for sentence, start, end in sentences_with_offsets(source.text):
        overlap = len(claim_tokens & tokens(sentence))
        figure_bonus = 2 * len(
            claim_figures & {_normalise_figure(f) for f in extract_figures(sentence)}
        )
        score = overlap + figure_bonus
        if score > 0:
            scored.append((score, start, sentence, end))
    scored.sort(key=lambda item: (-item[0], item[1]))
    if scored:
        # Keep only quotes in the same league as the best match; this drops
        # title/header lines that merely share the entity name.
        floor = max(2, scored[0][0] * 0.5)
        scored = [item for item in scored if item[0] >= floor]
    quotes = []
    for _score, start, sentence, end in scored[:max_quotes]:
        quote = Quote(source_id=source.source_id, text=sentence, start=start, end=end)
        assert quote.verify_against(source.text)  # offsets are exact by construction
        quotes.append(quote)
    return quotes


def extract_dates(text: str) -> list[datetime]:
    dates: list[datetime] = []
    for match in _DATE_RES[0].finditer(text):
        y, m, d = (int(g) for g in match.groups())
        dates.append(datetime(y, m, d, tzinfo=timezone.utc))
    for match in _DATE_RES[1].finditer(text):
        month, day, year = match.groups()
        dates.append(datetime(int(year), _MONTHS[month], int(day), tzinfo=timezone.utc))
    for match in _DATE_RES[2].finditer(text):
        day, month, year = match.groups()
        dates.append(datetime(int(year), _MONTHS[month], int(day), tzinfo=timezone.utc))
    return dates


def assess_freshness(
    sources: list[Source],
    *,
    reference_time: datetime | None = None,
    window_hours: float = 36.0,
) -> Freshness:
    reference = reference_time or datetime.now(timezone.utc)
    # Ignore future dates (scheduled events mentioned in a source are not
    # its publication date and would fake freshness).
    dates = [
        d
        for source in sources
        for d in extract_dates(source.text)
        if d <= reference
    ]
    if not dates:
        return Freshness(
            window_hours=window_hours,
            stale=True,
            note="No date found in any source; freshness cannot be established.",
        )
    newest = max(dates)
    age_hours = (reference - newest).total_seconds() / 3600.0
    stale = age_hours > window_hours
    return Freshness(
        newest_source_date=newest.date().isoformat(),
        age_hours=round(age_hours, 1),
        window_hours=window_hours,
        stale=stale,
        note=(
            f"Newest source date {newest.date().isoformat()} is "
            f"{age_hours:.1f}h old (window {window_hours:.0f}h)."
        ),
    )
