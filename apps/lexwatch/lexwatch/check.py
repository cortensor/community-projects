"""Deterministic checks of guide citations against the official text.

The agent calls these through tools; nothing here talks to a model.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

from .citations import articles_for_url
from .lawtext import Article, parse_page
from .sources import load_cached

DATA = Path(__file__).resolve().parent.parent / "data"
SNAPSHOTS = DATA / "snapshots"
BASELINE = DATA / "baseline.json"


@dataclass
class Finding:
    guide_id: str
    step_id: str
    fonte: str
    url: str
    consulted: str
    article: str
    status: str  # ok | changed_since_baseline | amended_recently | revoked | not_found | no_snapshot | no_article_in_fonte
    detail: str = ""
    latest_note: str = ""
    article_sha: str = ""


def citations() -> list[dict]:
    return json.loads((DATA / "citations.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=256)
def law(url: str) -> dict[str, Article] | None:
    html = load_cached(url.split("#")[0], SNAPSHOTS)
    return parse_page(html) if html else None


def _baseline() -> dict:
    return json.loads(BASELINE.read_text()) if BASELINE.exists() else {}


def check_row(row: dict, baseline: dict | None = None) -> list[Finding]:
    baseline = baseline if baseline is not None else _baseline()
    url = row["url"].split("#")[0]
    base = dict(guide_id=row["guide_id"], step_id=row["step_id"], fonte=row["fonte"], url=url, consulted=row["consultadoEm"])
    arts = law(url)
    if arts is None:
        return [Finding(**base, article="", status="no_snapshot")]
    cited = articles_for_url(row["fonte"], url)
    if not cited:
        return [Finding(**base, article="", status="no_article_in_fonte")]
    consulted_year = int(row["consultadoEm"][:4])
    out = []
    for key in cited:
        art = arts.get(key)
        if art is None:
            out.append(Finding(**base, article=key, status="not_found", detail=f"{len(arts)} articles parsed on page"))
            continue
        last = max((n for n in art.notes if n.year), key=lambda n: n.year, default=None)
        f = Finding(**base, article=key, status="ok", article_sha=art.sha, latest_note=last.raw.replace("\n", " ") if last else "")
        prev = baseline.get(f"{url}#{key}")
        if art.revoked:
            f.status, f.detail = "revoked", art.text[:200].replace("\n", " ")
        elif prev and prev != art.sha:
            f.status, f.detail = "changed_since_baseline", f"sha {prev} -> {art.sha}"
        elif last and last.year >= consulted_year:
            f.status = "amended_recently"
            f.detail = f"latest amendment note is from {last.year}; guide consulted {row['consultadoEm']}"
        out.append(f)
    return out


def check_all() -> list[Finding]:
    baseline = _baseline()
    findings = []
    for row in citations():
        findings.extend(check_row(row, baseline))
    return findings


def write_baseline(findings: list[Finding]) -> int:
    data = {f"{f.url}#{f.article}": f.article_sha for f in findings if f.article_sha}
    BASELINE.write_text(json.dumps(data, indent=1, sort_keys=True))
    return len(data)


def summary(findings: list[Finding]) -> dict:
    out: dict[str, int] = {}
    for f in findings:
        out[f.status] = out.get(f.status, 0) + 1
    return out


def as_dicts(findings: list[Finding]) -> list[dict]:
    return [asdict(f) for f in findings]
