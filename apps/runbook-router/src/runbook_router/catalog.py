"""Runbook loading: markdown files with front matter, headings and markers.

A runbook file is a normal ``SKILL.md``-shaped document: YAML front matter, one
to five ``##`` sections, and two marker comments that let the harness prove
what actually reached the model::

    <!--marker:RB-05S-->
    ...
    <!--marker:RB-05E-->

The markers are inert in rendered markdown and are what the capture proxy
looks for in an outgoing request body.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
from pathlib import Path
import re
from typing import Iterable

import yaml

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_MARKER_START_RE = re.compile(r"<!--\s*marker:([A-Za-z0-9\-]+)S\s*-->")
_MARKER_END_RE = re.compile(r"<!--\s*marker:([A-Za-z0-9\-]+)E\s*-->")


class CatalogError(RuntimeError):
    """Raised when a runbook directory cannot be read as a catalog."""


@dataclass(frozen=True)
class Section:
    heading: str
    level: int
    text: str


@dataclass
class Document:
    """One runbook version, exactly as it sits on disk."""

    skill_id: str
    name: str
    path: str
    text: str
    front: dict = field(default_factory=dict)
    sha256: str = ""
    marker_start: str = ""
    marker_end: str = ""

    @property
    def description(self) -> str:
        return str(self.front.get("description", "") or "").strip()

    @property
    def tags(self) -> list[str]:
        raw = self.front.get("tags") or []
        return [str(item).strip() for item in raw if str(item).strip()]

    @property
    def keywords(self) -> list[str]:
        raw = self.front.get("keywords") or []
        return [str(item).strip() for item in raw if str(item).strip()]

    @property
    def version(self) -> str:
        """Local version id: content hash prefix.

        The SDK reports its own ``version_hash``; the ledger maps one to the
        other. Offline runs (no SDK, no ledger) cite this local id instead.
        """

        return self.sha256[:16]

    @property
    def sections(self) -> list[Section]:
        return split_sections(self.text)

    @property
    def headings(self) -> list[str]:
        return [section.heading for section in self.sections]

    def section(self, heading: str) -> Section | None:
        wanted = normalize_heading(heading)
        for section in self.sections:
            if normalize_heading(section.heading) == wanted:
                return section
        return None


def normalize_heading(value: str) -> str:
    return " ".join(str(value or "").replace("#", " ").split()).casefold()


def slugify_skill_id(name: str) -> str:
    """Mirror the SDK's skill-id derivation for names that lack ``id:``."""

    slug = re.sub(r"[^a-z0-9]+", "_", str(namespace_name(name)).lower()).strip("_")
    return slug or "skill"


def namespace_name(name: str) -> str:
    return str(name or "").strip()


def split_sections(text: str) -> list[Section]:
    """Split markdown into headinglevel sections (1..6), body included."""

    lines = (text or "").replace("\r\n", "\n").split("\n")
    in_front = bool(lines) and lines[0].strip() == "---"
    if in_front:
        for index in range(1, len(lines)):
            if lines[index].strip() == "---":
                lines = lines[index + 1 :]
                break
    sections: list[Section] = []
    current_heading = ""
    current_level = 0
    buffer: list[str] = []

    def flush() -> None:
        if not current_heading:
            return
        body = "\n".join(buffer).strip("\n")
        sections.append(Section(heading=current_heading, level=current_level, text=body))

    for line in lines:
        match = _HEADING_RE.match(line)
        if match:
            flush()
            current_level = len(match.group(1))
            current_heading = match.group(2).strip()
            buffer = []
            continue
        if current_heading:
            buffer.append(line)
    flush()
    return sections


def parse_front_matter(text: str) -> tuple[dict, str]:
    raw = (text or "").replace("\r\n", "\n")
    lines = raw.split("\n")
    if not lines or lines[0].strip() != "---":
        return {}, raw
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            block = "\n".join(lines[1:index])
            body = "\n".join(lines[index + 1 :])
            try:
                parsed = yaml.safe_load(block) or {}
            except yaml.YAMLError as exc:  # pragma: no cover - defensive
                raise CatalogError(f"invalid front matter: {exc}") from exc
            if not isinstance(parsed, dict):
                raise CatalogError("front matter must be a mapping")
            return parsed, body
    return {}, raw


def load_document(path: str | Path) -> Document:
    file_path = Path(path)
    text = file_path.read_text(encoding="utf-8")
    front, _ = parse_front_matter(text)
    name = str(front.get("name") or file_path.stem).strip()
    declared_id = str(front.get("id") or "").strip()
    skill_id = declared_id or slugify_skill_id(name)
    start = _MARKER_START_RE.search(text)
    end = _MARKER_END_RE.search(text)
    return Document(
        skill_id=skill_id,
        name=name,
        path=str(file_path),
        text=text,
        front=front,
        sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        marker_start=start.group(0) if start else "",
        marker_end=end.group(0) if end else "",
    )


def load_runbooks(directory: str | Path) -> list[Document]:
    root = Path(directory)
    if not root.is_dir():
        raise CatalogError(f"runbook directory not found: {root}")
    files = sorted(path for path in root.rglob("*.md") if path.is_file())
    documents = [load_document(path) for path in files]
    seen: dict[str, str] = {}
    for document in documents:
        other = seen.get(document.skill_id)
        if other is not None:
            raise CatalogError(
                f"duplicate skill id {document.skill_id!r} in {other} and {document.path}"
            )
        seen[document.skill_id] = document.path
    return documents


def runbook_set(documents: Iterable[Document], names: Iterable[str]) -> list[Document]:
    """Pick a named subset, preserving the catalog order.

    ``names`` accepts skill ids or runbook file stems (``rb-05-payment-webhook-500``).
    """

    wanted = {str(name).strip() for name in names if str(name).strip()}
    out = [
        document
        for document in documents
        if document.skill_id in wanted or Path(document.path).stem in wanted or document.name in wanted
    ]
    missing = wanted - {document.skill_id for document in out} - {
        Path(document.path).stem for document in out
    } - {document.name for document in out}
    if missing:
        raise CatalogError(f"unknown runbooks in set: {', '.join(sorted(missing))}")
    return out
