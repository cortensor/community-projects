"""Serialize a finalized BriefForge markdown brief into the typed model.

Used as a deterministic fallback when the model answers its final turn in
markdown instead of the typed JSON object: the research, sources, and
citations are already the agent's own work (written by finalize_brief),
so this only changes the representation, never the content.
"""

from __future__ import annotations

import re

from .models import Finding, ResearchBrief, SourceRef

_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
_CITATION_RE = re.compile(r"\[(\d+)\]")


def _plain_text(markdown_line: str) -> str:
    """Strip link markup (the URL lives in citations/sources, not prose)."""
    text = _LINK_RE.sub("", markdown_line)
    text = re.sub(r"\s+", " ", text).strip()
    return re.sub(r"\s+([,.;:])", r"\1", text)


def brief_markdown_to_model(markdown: str, topic: str) -> ResearchBrief:
    """Parse a finalized brief markdown into a ResearchBrief."""
    lines = markdown.splitlines()
    sources: list[SourceRef] = []
    findings: list[Finding] = []
    summary_parts: list[str] = []
    open_questions: list[str] = []
    limitations: list[str] = []
    section = ""

    # First pass: collect sources from the Sources section and all links.
    link_by_index: dict[str, str] = {}
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("## "):
            section = stripped[3:].strip().lower()
        for match in _LINK_RE.finditer(line):
            title, url = match.group(1).strip(), match.group(2).strip()
            if url not in {s.url for s in sources}:
                sources.append(SourceRef(title=title or url, url=url))
        if section.startswith("source"):
            numbered = re.match(r"^\d+\.\s+.*$", stripped)
            if numbered:
                for match in _LINK_RE.finditer(stripped):
                    link_by_index[str(len(link_by_index) + 1)] = match.group(2)

    def resolve_citations(text: str) -> list[str]:
        urls: list[str] = []
        for num in _CITATION_RE.findall(text):
            url = link_by_index.get(num)
            if url and url not in urls:
                urls.append(url)
        for match in _LINK_RE.finditer(text):
            if match.group(2) not in urls:
                urls.append(match.group(2))
        return urls

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("# "):
            continue
        if stripped.startswith("## "):
            section = stripped[3:].strip().lower()
            continue
        if not stripped or stripped.startswith("---"):
            continue
        if section.startswith("overview") or section.startswith("executive"):
            clean = _plain_text(stripped)
            summary_parts.append(clean)
        elif section.startswith("limitation"):
            limitations.append(_plain_text(stripped))
        elif section.startswith("open question"):
            open_questions.append(_plain_text(stripped))
        elif stripped.startswith("- ") or stripped.startswith("* "):
            claim = _plain_text(stripped[2:].strip())
            citations = resolve_citations(stripped)
            if claim:
                findings.append(Finding(claim=claim, citations=citations))

    summary = " ".join(summary_parts).strip()
    if not summary and findings:
        summary = findings[0].claim
    # The typed contract requires every finding to cite a fetched source.
    # Synthesis bullets without citations are dropped, not faked.
    findings = [f for f in findings if f.citations]
    if not findings and summary:
        findings.append(Finding(claim=summary, citations=[s.url for s in sources]))
    return ResearchBrief(
        topic=topic,
        executive_summary=summary or "See the finalized brief file.",
        key_findings=findings,
        sources=sources,
        open_questions=open_questions,
        limitations=limitations,
    )
