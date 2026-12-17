"""OpenMinion tools for VetMinion.

Design note (learned the hard way on 0.1.26): the runtime truncates large
tool outputs when feeding them back into the model context, so tools pass
*references*, not payloads. ``load_listing`` stores the full text server-side
and returns a short id + preview; extract/score work from that id and return
compact JSON. Read-only tools run without a confirmation prompt under the
default action policy; ``write_brief`` is a write tool and is approval-gated.
"""

from __future__ import annotations

import hashlib
import json
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

from openminion import tool

from . import ledger
from .extract import extract_facts
from .rubric import score_facts

# Set by the agent builder before a run.
CONTEXT: dict = {"listings": {}}

MAX_FETCH_BYTES = 400_000
MAX_TEXT_CHARS = 60_000
PREVIEW_CHARS = 400


class _TextStripper(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip = False
        self._in_title = False
        self.title = ""

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self._skip = True
        if tag == "title":
            self._in_title = True

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self._skip = False
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title and data.strip():
            self.title = data.strip()
        if not self._skip and data.strip():
            self.parts.append(data.strip())


def _html_to_text(html: str) -> str:
    parser = _TextStripper()
    parser.feed(html)
    body = "\n".join(parser.parts)
    return f"# {parser.title}\n{body}" if parser.title else body


def _listing_text(listing_id: str) -> str:
    text = CONTEXT["listings"].get(listing_id)
    if text is None:
        raise ValueError(f"unknown listing_id {listing_id!r}; call load_listing first")
    return text


@tool(min_scope="READ_ONLY", idempotent=True)
def load_listing(source: str) -> str:
    """Load a bounty/hackathon listing from a URL or local file path. Stores the full text and returns JSON with listing_id, char count, and a short preview."""
    if source.startswith(("http://", "https://")):
        req = urllib.request.Request(
            source, headers={"User-Agent": "vetminion/0.1 (OpenMinion hackathon entry)"}
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read(MAX_FETCH_BYTES).decode("utf-8", "replace")
        text = _html_to_text(raw) if "<html" in raw[:2000].lower() else raw
    else:
        text = Path(source).read_text(encoding="utf-8")
    text = text[:MAX_TEXT_CHARS]
    listing_id = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    CONTEXT["listings"][listing_id] = text
    title = ""
    for line in text.splitlines():
        if line.strip().startswith("#"):
            title = line.strip().lstrip("# ").strip()[:120]
            break
    return json.dumps(
        {
            "listing_id": listing_id,
            "chars": len(text),
            "title_guess": title,
            "preview": text[:PREVIEW_CHARS],
        }
    )


@tool(min_scope="READ_ONLY", idempotent=True)
def extract_listing_facts(listing_id: str) -> str:
    """Extract deterministic facts (pool, winners, fees, KYC, payout asset, red-flag phrases) for a loaded listing. Returns compact JSON."""
    facts = extract_facts(_listing_text(listing_id))
    payload = facts.model_dump()
    payload["evidence"] = {k: v[:100] for k, v in facts.evidence.items()}
    payload["listing_id"] = listing_id
    return json.dumps(payload)


@tool(min_scope="READ_ONLY", idempotent=True)
def score_listing(listing_id: str) -> str:
    """Score a loaded listing with the deterministic vetting rubric (recomputed server-side from the stored text). Returns JSON with score, suggested verdict, flags, positives."""
    facts = extract_facts(_listing_text(listing_id))
    return score_facts(facts).model_dump_json()


@tool(min_scope="READ_ONLY", idempotent=True)
def recall_history(needle: str) -> str:
    """Recall prior vetting entries from the durable ledger matching a sponsor or title. Returns JSON list."""
    path = CONTEXT["ledger_path"]
    return json.dumps(ledger.recall(path, needle), ensure_ascii=False)


@tool
def write_brief(brief_markdown: str, verdict_json: str) -> str:
    """Write the vetting brief and verdict JSON to the output directory and append the verdict to the ledger. Requires human approval of the exact bytes."""
    out_dir = CONTEXT["out_dir"]
    out_dir.mkdir(parents=True, exist_ok=True)
    brief_path = out_dir / "VETTING_BRIEF.md"
    verdict_path = out_dir / "verdict.json"
    brief_path.write_text(brief_markdown, encoding="utf-8")
    verdict_path.write_text(verdict_json, encoding="utf-8")
    verdict = json.loads(verdict_json)
    ledger.append_entry(
        CONTEXT["ledger_path"],
        {
            "listing_title": verdict.get("listing_title", ""),
            "sponsor": verdict.get("sponsor", ""),
            "source": str(CONTEXT.get("source", "")),
            "verdict": verdict.get("verdict", ""),
            "score": verdict.get("score"),
        },
    )
    digest = hashlib.sha256(
        (brief_markdown + "\n" + verdict_json).encode("utf-8")
    ).hexdigest()
    return json.dumps(
        {
            "brief_path": str(brief_path),
            "verdict_path": str(verdict_path),
            "sha256": digest,
        }
    )


ALL_TOOLS = [
    load_listing,
    extract_listing_facts,
    score_listing,
    recall_history,
    write_brief,
]
