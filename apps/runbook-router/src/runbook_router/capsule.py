"""Skill capsules: what of a runbook actually reaches the model.

A capsule is the only place runbook text enters a prompt. It is bounded on
purpose: a context budget that is too small quietly truncates the tail of a
long runbook (the last recovery step usually lives at the tail), so the capsule
records exactly how much of each runbook it kept, whether the end marker
survived, and where the cut happened. The bench compares that record with what
the capture proxy saw in the outgoing request.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .catalog import Document, split_sections

DEFAULT_MAX_CHARS = 6000
DEFAULT_MAX_SKILLS = 2
_TRUNCATION_NOTE = "\n\n[TRUNCATED: {omitted} characters omitted from this runbook]"


@dataclass
class Capsule:
    skill_id: str
    version: str
    heading: str | None
    text: str
    chars_total: int
    chars_included: int
    truncated: bool
    marker_start_present: bool
    marker_end_present: bool

    @property
    def omission(self) -> int:
        return max(0, self.chars_total - self.chars_included)


@dataclass
class CapsuleBundle:
    capsules: list[Capsule] = field(default_factory=list)
    max_chars: int = DEFAULT_MAX_CHARS
    truncated_skills: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n\n".join(capsule.text for capsule in self.capsules)

    @property
    def chars(self) -> int:
        return len(self.text)

    @property
    def markers(self) -> list[str]:
        found: list[str] = []
        for capsule in self.capsules:
            found.extend(
                marker
                for marker in (capsule.marker_start_present, capsule.marker_end_present)
            )
        return found

    def summary(self) -> dict:
        return {
            "skills": [capsule.skill_id for capsule in self.capsules],
            "chars": self.chars,
            "max_chars": self.max_chars,
            "truncated": list(self.truncated_skills),
            "capsules": [
                {
                    "skill_id": capsule.skill_id,
                    "version": capsule.version,
                    "chars_total": capsule.chars_total,
                    "chars_included": capsule.chars_included,
                    "truncated": capsule.truncated,
                    "marker_start_present": capsule.marker_start_present,
                    "marker_end_present": capsule.marker_end_present,
                }
                for capsule in self.capsules
            ],
        }


def _body_of(document: Document) -> str:
    """The runbook without front matter; markers included on purpose."""

    text = document.text
    lines = text.split("\n")
    if lines and lines[0].strip() == "---":
        for index in range(1, len(lines)):
            if lines[index].strip() == "---":
                return "\n".join(lines[index + 1 :]).strip("\n")
    return text.strip("\n")


def render_capsule(
    document: Document,
    *,
    max_chars: int = DEFAULT_MAX_CHARS,
    heading: str | None = None,
) -> Capsule:
    body = _body_of(document)
    header = f'<runbook skill_id="{document.skill_id}" version="{document.version}">'
    footer = "</runbook>"
    budget = max(200, max_chars)

    if heading:
        section = document.section(heading)
        if section is not None:
            body = f"## {section.heading}\n{section.text}"

    marker_start = document.marker_start
    marker_end = document.marker_end
    prefix = f"{header}\n"
    suffix = f"\n{footer}"

    room = budget - len(prefix) - len(suffix)
    if room < 0:
        room = 0

    if len(body) <= room:
        text = prefix + body + suffix
        return Capsule(
            skill_id=document.skill_id,
            version=document.version,
            heading=heading,
            text=text,
            chars_total=len(body) + len(prefix) + len(suffix),
            chars_included=len(text),
            truncated=False,
            marker_start_present=marker_start in text if marker_start else True,
            marker_end_present=marker_end in text if marker_end else True,
        )

    # Keep whole sections while they fit, then fill the remaining room with the
    # head of the next section. A capsule that stops at the last fitting section
    # boundary looks tidy and drops most of a long runbook, which is worse.
    cut = ""
    consumed = 0
    pending = ""
    for section in split_sections(body):
        block = f"## {section.heading}\n{section.text}\n\n"
        if consumed + len(block) > room:
            pending = block
            break
        cut += block
        consumed += len(block)
    if pending and room - consumed > 80:
        cut += pending[: room - consumed].rstrip() + "\n"
    if not cut:
        cut = body[:room]

    note = _TRUNCATION_NOTE.format(omitted=max(0, len(body) - len(cut)))
    text = prefix + cut.rstrip() + note + suffix
    return Capsule(
        skill_id=document.skill_id,
        version=document.version,
        heading=heading,
        text=text,
        chars_total=len(body) + len(prefix) + len(suffix),
        chars_included=len(text),
        truncated=True,
        marker_start_present=marker_start in text if marker_start else True,
        marker_end_present=marker_end in text if marker_end else True,
    )


def render_bundle(
    documents: list[Document],
    *,
    max_chars_per_skill: int = DEFAULT_MAX_CHARS,
    max_total_chars: int | None = None,
) -> CapsuleBundle:
    """Render one capsule per selected runbook, optionally bounded in total."""

    bundle = CapsuleBundle(max_chars=max_chars_per_skill)
    remaining = max_total_chars
    for document in documents:
        budget = max_chars_per_skill
        if remaining is not None:
            if remaining < 300:
                break
            budget = min(budget, remaining)
        capsule = render_capsule(document, max_chars=budget)
        bundle.capsules.append(capsule)
        if capsule.truncated:
            bundle.truncated_skills.append(capsule.skill_id)
        if remaining is not None:
            remaining -= len(capsule.text)
    return bundle
