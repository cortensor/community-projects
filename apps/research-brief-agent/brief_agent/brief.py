"""Structured brief: parse the model's answer, validate it, render Markdown.

Output contract (hardened 18 Dec 2026 after real local-model runs):

- The agent is instructed to answer with exactly one JSON object. When it
  does, we parse that.
- Small local models sometimes answer in plain prose instead, even after
  genuine tool calls. Prose is rendered into the same structure using only
  the agent's own sentences plus source telemetry recorded by the tools
  (``observed_sources``) — the app never writes or patches brief content.
- Either way the result must pass ``validate_brief``: non-empty summary,
  no refusal/fallback text, at least two key points, at least one source
  whose URL was actually observed in a tool result, and at least one next
  step. A brief that fails validation is rejected (CLI exit code 2), never
  silently smoothed over or presented as a success.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

BRIEF_INSTRUCTIONS = """You are a research brief agent. Use your tools to gather
facts about the user's topic, then answer with EXACTLY ONE JSON object and
nothing else, using these keys:

{
  "summary": "2-3 sentences summarising the topic",
  "key_points": ["3-5 short factual points, each one sentence"],
  "sources": [{"title": "source title", "url": "source url"}],
  "next_steps": ["2-3 concrete follow-up questions or actions"]
}

Rules:
- Only state facts your tools returned; do not invent sources or URLs.
- Copy each source title and URL exactly as the tool result shows them.
- If a tool returned nothing useful, say so in the summary instead of guessing.
- Keep every key_point to one sentence and grounded in a tool result.
- "next_steps" is REQUIRED: always include exactly 2 follow-up questions.
"""

_REFUSAL_PATTERNS = (
    r"\bi (?:cannot|can't|can not|am unable to|am not able to)\b",
    r"\bas an ai\b",
    r"\bi (?:do not|don't) have (?:access|information)\b",
    r"\bno (?:results|information) (?:found|available)\b",
    r"\bunable to (?:find|retrieve|complete)\b",
    r"\btidak dapat\b",
    r"\bmaaf,? saya tidak\b",
)
_PLACEHOLDERS = {"(empty model reply)", "(no summary returned)", ""}
_URL_RE = re.compile(r"https?://[^\s)\]\"'<>]+")
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'])")


class BriefValidationError(ValueError):
    """Raised when a parsed brief fails the output contract."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("Brief failed validation: " + "; ".join(errors))


@dataclass
class Brief:
    topic: str
    summary: str
    key_points: list[str] = field(default_factory=list)
    sources: list[dict] = field(default_factory=list)
    next_steps: list[str] = field(default_factory=list)
    raw_text: str = ""
    parse_note: str = ""


def _extract_json(text: str) -> dict | None:
    """Return the first {...} JSON object in text, or None."""
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        obj = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    return obj if isinstance(obj, dict) else None


def _sentences(text: str) -> list[str]:
    flat = re.sub(r"\s+", " ", text).strip()
    if not flat:
        return []
    return [s.strip() for s in _SENTENCE_RE.split(flat) if s.strip()]


def _prose_next_steps(text: str) -> list[str]:
    """Pull bullet/numbered lines after a 'next steps' heading, if present."""
    steps: list[str] = []
    inline = re.search(r"(?is)next steps?\s*:\s*(.+)$", text)
    if inline:
        chunk = inline.group(1).strip()
        parts = re.split(r"(?:^|\s)(?:[-*]|\d+[.)])\s+", chunk)
        steps = [p.strip(" .") + "." for p in parts if len(p.strip()) >= 10]
        if steps:
            return steps[:3]
    in_section = False
    for line in text.splitlines():
        stripped = line.strip()
        if re.match(r"(?i)#*\s*next steps\b", stripped):
            in_section = True
            continue
        if in_section:
            m = re.match(r"(?:[-*]|\d+[.)])\s+(.+)", stripped)
            if m:
                steps.append(m.group(1).strip())
            elif stripped.startswith("#"):
                break
    return steps[:3]


def _parse_prose(
    topic: str, text: str, observed_sources: list[dict] | None
) -> Brief:
    """Render a prose answer into brief structure without adding content.

    Summary/key points are the agent's own sentences verbatim. Sources come
    from URLs in the answer, or — when the answer cites none inline — from
    tool telemetry (``observed_sources``), i.e. pages the tools really
    fetched during this run.
    """
    urls = [u.rstrip(".,;") for u in _URL_RE.findall(text)]
    body = _URL_RE.sub("", text)
    sentences = [s for s in _sentences(body) if len(s) >= 15]
    summary = sentences[0] if sentences else text.strip()
    key_points = sentences[1:6]

    sources: list[dict] = []
    seen: set[str] = set()
    observed_by_url = {
        str(s.get("url", "")): str(s.get("title", ""))
        for s in (observed_sources or [])
        if s.get("url")
    }
    for url in urls:
        if url not in seen:
            seen.add(url)
            sources.append({"title": observed_by_url.get(url) or topic, "url": url})
    if not sources:
        for src in observed_sources or []:
            url = str(src.get("url", ""))
            if url and url not in seen:
                seen.add(url)
                sources.append({"title": str(src.get("title", "")), "url": url})

    return Brief(
        topic=topic,
        summary=summary,
        key_points=key_points,
        sources=sources[:6],
        next_steps=_prose_next_steps(text),
        raw_text=text,
        parse_note=(
            "Model reply was prose, not JSON; rendered into brief structure "
            "from the agent's own sentences plus tool source telemetry. "
            "No brief content was written or edited by the app."
        ),
    )


def parse_brief(
    topic: str, text: str, observed_sources: list[dict] | None = None
) -> Brief:
    obj = _extract_json(text)
    if obj is None:
        return _parse_prose(topic, text, observed_sources)
    summary = str(obj.get("summary") or "").strip()
    key_points = [str(p).strip() for p in obj.get("key_points") or [] if str(p).strip()]
    sources = [
        {"title": str(s.get("title", "")), "url": str(s.get("url", ""))}
        for s in (obj.get("sources") or [])
        if isinstance(s, dict)
    ]
    next_steps = [str(s).strip() for s in obj.get("next_steps") or [] if str(s).strip()]
    return Brief(
        topic=topic,
        summary=summary,
        key_points=key_points[:5],
        sources=sources[:6],
        next_steps=next_steps[:3],
        raw_text=text,
        parse_note="Parsed from the model's JSON reply.",
    )


def validate_brief(
    brief: Brief, observed_urls: set[str] | None = None
) -> list[str]:
    """Return contract violations; empty list means the brief is usable."""
    errors: list[str] = []
    summary = (brief.summary or "").strip()
    if summary in _PLACEHOLDERS:
        errors.append("summary is empty")
    elif any(re.search(p, summary, re.IGNORECASE) for p in _REFUSAL_PATTERNS):
        errors.append("summary is a refusal/fallback, not a brief")
    if len([p for p in brief.key_points if p.strip()]) < 2:
        errors.append("key_points (takeaways) missing or fewer than 2")
    urls = [str(s.get("url", "")).strip() for s in brief.sources]
    http_urls = [u for u in urls if u.startswith(("http://", "https://"))]
    if not http_urls:
        errors.append("no source with an http(s) URL")
    elif observed_urls is not None:
        unobserved = [u for u in http_urls if u not in observed_urls]
        if unobserved:
            errors.append(
                "source URL(s) not observed in any tool result: "
                + ", ".join(unobserved)
            )
    if not [s for s in brief.next_steps if s.strip()]:
        errors.append("next_steps missing")
    return errors


def parse_and_validate(
    topic: str, text: str, observed_sources: list[dict] | None = None
) -> Brief:
    """Parse, then enforce the contract. Raises BriefValidationError."""
    brief = parse_brief(topic, text, observed_sources)
    observed_urls = None
    if observed_sources is not None:
        observed_urls = {
            str(s.get("url", "")) for s in observed_sources if s.get("url")
        }
    errors = validate_brief(brief, observed_urls)
    if errors:
        raise BriefValidationError(errors)
    return brief


def render_markdown(brief: Brief, *, provider: str, model: str, session_id: str) -> str:
    lines = [
        f"# Research Brief: {brief.topic}",
        "",
        f"_Provider: {provider} / {model} · OpenMinion session: {session_id}_",
        "",
        "## Summary",
        "",
        brief.summary,
        "",
    ]
    if brief.key_points:
        lines += ["## Key points", ""]
        lines += [f"- {point}" for point in brief.key_points]
        lines += [""]
    if brief.sources:
        lines += ["## Sources", ""]
        for src in brief.sources:
            title = src.get("title") or src.get("url") or "(untitled)"
            url = src.get("url") or ""
            lines.append(f"- [{title}]({url})" if url else f"- {title}")
        lines += [""]
    if brief.next_steps:
        lines += ["## Next steps", ""]
        lines += [f"- {step}" for step in brief.next_steps]
        lines += [""]
    lines += ["---", "", f"_Parse note: {brief.parse_note}_", ""]
    return "\n".join(lines)


def slugify(topic: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")
    return slug[:60] or "brief"
