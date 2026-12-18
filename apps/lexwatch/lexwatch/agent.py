"""The OpenMinion agent: reviews each flagged citation and proposes a review item.

Deterministic work (fetch, parse, compare) lives in check.py. The model only does
what needs judgment: read the amended article next to the guide's sentence,
decide whether the guide is now wrong, and say why in Portuguese for the editor.
Writing to the review queue is WRITE_SAFE, so OpenMinion asks a human first.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import asdict
from pathlib import Path
from urllib.parse import urljoin

from openminion import Agent, tool

from . import check
from .lawtext import html_to_text
from .sources import fetch, load_cached

ROOT = Path(__file__).resolve().parent.parent
QUEUE = ROOT / "out" / "review_queue.jsonl"
ACTS = check.DATA / "acts"
_ROMAN = re.compile(r"\b([IVXL]+)\b")
_PAR = re.compile(r"§+\s*(\d+)")
_ACT_DATE = re.compile(
    r"(LEI COMPLEMENTAR|LEI|EMENDA CONSTITUCIONAL|DECRETO-LEI|DECRETO|MEDIDA PROVIS[ÓO]RIA)\s+N[ºo°]\s*([\d.]+)\s*,\s*DE\s+(\d{1,2})[ºo°]?\s+DE\s+([A-ZÇ]+)\s+DE\s+(\d{4})",
    re.I,
)
_MONTHS = {m: i for i, m in enumerate(
    ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
     "setembro", "outubro", "novembro", "dezembro"], 1)}


# What amendment_context showed for each (guide, step): queue_review checks the verdict against it.
_SEEN: dict[tuple[str, str], bool] = {}


def _row(guide_id: str, step_id: str) -> dict:
    for r in check.citations():
        if r["guide_id"] == guide_id and r["step_id"] == step_id:
            return r
    raise KeyError(f"no citation {guide_id}/{step_id}")


def _cited_parts(fonte: str) -> dict:
    return {"incisos": sorted(set(_ROMAN.findall(fonte))), "paragrafos": sorted(set(_PAR.findall(fonte)))}


@tool(min_scope="READ_ONLY", idempotent=True)
def list_flags() -> dict:
    """List guide citations whose cited article changed, was amended in the guide's year, or was not found."""
    findings = [f for f in check.check_all() if f.status != "ok"]
    return {
        "retrieved_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "count": len(findings),
        "flags": [
            {"guide_id": f.guide_id, "step_id": f.step_id, "article": f.article, "status": f.status}
            for f in findings
        ],
    }


@tool(min_scope="READ_ONLY", idempotent=True)
def amendment_context(guide_id: str, step_id: str, article: str) -> dict:
    """Show the guide sentence, its citation, and the lines of the cited article that carry recent amendment notes."""
    row = _row(guide_id, step_id)
    url = row["url"].split("#")[0]
    art = (check.law(url) or {}).get(article)
    consulted_year = int(row["consultadoEm"][:4])
    recent, cited_lines = [], []
    parts = _cited_parts(row["fonte"])
    if art:
        for line in art.text.split("\n\n") if "\n\n" in art.text else re.split(r"\n(?=[IVXL]+\s*-|§|Parágrafo)", art.text):
            flat = " ".join(line.split())
            years = [int(y) for y in re.findall(r"de (\d{4})\)", flat)]
            hrefs = [urljoin(url, h) for h in re.findall(r"⟦([^⟧]+)⟧", flat)]
            clean = re.sub(r"\s*⟦[^⟧]+⟧", "", flat)
            if years and max(years) >= consulted_year:
                recent.append({"text": clean[:700], "amending_act_urls": sorted(set(hrefs))})
            head = clean[:12]
            if any(re.match(rf"{r}\s*-", head) for r in parts["incisos"]) or any(
                re.match(rf"§\s*{p}\b", head) for p in parts["paragrafos"]
            ):
                cited_lines.append(clean[:700])
    _SEEN[(guide_id, step_id)] = art is not None
    return {
        "retrieved_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "guide_id": guide_id,
        "step_id": step_id,
        "guide_title": row.get("titulo", ""),
        "guide_text": row.get("descricao", ""),
        "fonte": row["fonte"],
        "guide_consulted_on": row["consultadoEm"],
        "official_url": url,
        "article_found": art is not None,
        "article_head": " ".join(art.text.split())[:400] if art else "",
        "cited_parts": parts,
        "cited_lines_now": cited_lines[:8],
        "lines_with_recent_amendments": recent[:8],
    }


@tool(min_scope="READ_ONLY", idempotent=True)
def amending_act(url: str) -> dict:
    """Open an amending act on planalto.gov.br and return its official date and its first lines."""
    url = url.split("#")[0]
    html = load_cached(url, ACTS)
    if html is None:
        html = fetch(url, ACTS).html
    text = html_to_text(html)
    m = _ACT_DATE.search(text)
    date = ""
    if m:
        month = _MONTHS.get(m.group(4).lower())
        if month:
            date = f"{m.group(5)}-{month:02d}-{int(m.group(3)):02d}"
    body = re.sub(r"\s*⟦[^⟧]+⟧", "", " ".join(text.split()))
    return {
        "effective_from": _effects_clause(body),
        "retrieved_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "url": url,
        "act": f"{m.group(1).title()} nº {m.group(2)}" if m else "",
        "published_date": date,
        "opening": body[:1200],
    }


_EFFECTS = re.compile(r"entra(?:m)? em vigor|produz(?:ir[aá])? efeitos?", re.I)
_EFFECTS_END = re.compile(r"\s(?:Bras[ií]lia,|Art\. \d)")


def _effects_clause(body: str) -> str:
    """The act's own clause on when it starts to apply (vacatio legis), as printed in the act."""
    hits = list(_EFFECTS.finditer(body))
    if not hits:
        return ""
    start = body.rfind(" Art", 0, hits[-1].start())
    start = hits[-1].start() if start < 0 or hits[-1].start() - start > 200 else start + 1
    end = _EFFECTS_END.search(body, hits[-1].end())
    return body[start:end.start() if end else start + 700][:700].strip()


@tool(min_scope="WRITE_SAFE", idempotent=False)
def queue_review(guide_id: str, step_id: str, verdict: str, reason_pt: str, amending_act: str = "", act_date: str = "") -> str:
    """Add one item to the editor's review queue. verdict is one of: outdated, upcoming, check, still_correct."""
    if verdict not in {"outdated", "upcoming", "check", "still_correct"}:
        return "error: verdict must be outdated, upcoming, check or still_correct"
    try:
        _row(guide_id, step_id)
    except KeyError:
        return f"error: no citation {guide_id}/{step_id}; copy guide_id and step_id exactly from amendment_context"
    if (guide_id, step_id) not in _SEEN:
        return "error: call amendment_context for this guide and step before queueing a verdict"
    if not _SEEN[(guide_id, step_id)] and verdict != "check":
        return "error: the cited article was not found on the official page, so the only allowed verdict is check"
    QUEUE.parent.mkdir(parents=True, exist_ok=True)
    item = {
        "queued_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "guide_id": guide_id, "step_id": step_id, "verdict": verdict,
        "reason_pt": reason_pt, "amending_act": amending_act, "act_date": act_date,
    }
    with QUEUE.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(item, ensure_ascii=False) + "\n")
    return f"queued {guide_id}/{step_id} as {verdict}"


INSTRUCTIONS = """You review one citation from a Brazilian legal guide written for ordinary people.
Steps:
1. Call amendment_context with the guide_id, step_id and article you are given.
2. For each amending act URL in lines_with_recent_amendments, call amending_act to get its official date
   and effective_from (the act's own clause saying from when each change applies).
3. Compare guide_text with cited_lines_now (the wording in force today) and decide:
   - outdated: a part the guide cites is now revoked, or its wording in force no longer supports guide_text.
   - still_correct: the wording in force still supports guide_text; recent amendments touch other parts.
   - upcoming: the guide is right today, but a change already published starts to apply on a later date
     (read effective_from; compiled pages often print the new wording or a "Vide" note before it applies).
   - check: the evidence is not enough to tell. If article_found is false, the verdict must be check.
   An amendment dated before guide_consulted_on can still make the guide outdated if the guide was not updated.
4. Call queue_review once with your verdict and a reason in Brazilian Portuguese (2 sentences max, plain words, name the act and its date).
Never invent dates or act numbers: use only what the tools return."""


def make_agent(model: str | None = None, session_id: str = "lexwatch") -> Agent:
    return Agent(
        name="lexwatch",
        model=model,
        instructions=INSTRUCTIONS,
        tools=[amendment_context, amending_act, queue_review],
        session_id=session_id,
    )
