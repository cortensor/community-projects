"""Turn a planalto.gov.br page into current article text plus amendment notes.

Compiled pages keep superseded wording inside <strike>; that text is dropped so
only the wording in force is hashed and compared.
"""
from __future__ import annotations

import hashlib
import html as htmllib
import re
from dataclasses import dataclass, field

_STRIKE = re.compile(r"<(strike|s|del)\b[^>]*>.*?</\1\s*>", re.I | re.S)
_SCRIPT = re.compile(r"<(script|style)\b[^>]*>.*?</\1\s*>", re.I | re.S)
_BLOCK = re.compile(r"</?(p|br|div|tr|li|h\d|table|center)\b[^>]*>", re.I)
_TAG = re.compile(r"<[^>]+>")
_NOTE_LINK = re.compile(r'<a\b[^>]*href="([^"]+)"[^>]*>((?:(?!</a>).){0,400}?\((?:Reda|Inclu|Acresc|Revog|Renum|Vide)(?:(?!</a>).)*?)</a>', re.I | re.S)
_ART_HEAD = re.compile(r'^\s*["“]?\s*Art\s*\.?\s*(\d+(?:\.\d+)?)\s*(?:º|o|°)?\s*(?:-([A-Z]{1,2})(?![A-Za-zÀ-ú]))?', re.M)
_NOTE = re.compile(
    r"\((Redação dada|Incluíd[oa]|Acrescid[oa]|Revogad[oa]|Renumerad[oa]|Vide|Vigência|Produção de efeitos)"
    r"([^()]{0,240})\)\s*(?:⟦([^⟧]+)⟧)?",
    re.I,
)
_LAW_REF = re.compile(
    r"(Lei Complementar|Lei|Decreto-Lei|Decreto|Medida Provisória|Emenda Constitucional)\s*n?[ºo°.]*\s*([\d.]+)"
    r"(?:\s*,\s*de\s*(\d{1,2}(?:º)?\s+de\s+\w+\s+de\s+)?(\d{4}))?",
    re.I,
)


def html_to_text(html: str) -> str:
    html = _SCRIPT.sub(" ", html)
    html = _STRIKE.sub(" ", html)
    html = _NOTE_LINK.sub(lambda m: f"{m.group(2)} ⟦{m.group(1)}⟧", html)
    html = _BLOCK.sub("\n", html)
    text = htmllib.unescape(_TAG.sub(" ", html))
    text = text.replace("\xa0", " ")
    lines = [re.sub(r"[ \t\r\f\v]+", " ", ln).strip() for ln in text.split("\n")]
    return "\n".join(ln for ln in lines if ln)


@dataclass
class Note:
    kind: str
    raw: str
    act: str = ""
    number: str = ""
    year: int | None = None
    href: str = ""


@dataclass
class Article:
    key: str
    text: str
    notes: list[Note] = field(default_factory=list)
    superseded: list["Article"] = field(default_factory=list)

    @property
    def sha(self) -> str:
        return hashlib.sha256(re.sub(r"\s+", " ", self.text).encode()).hexdigest()[:16]

    @property
    def revoked(self) -> bool:
        head = self.text[:200].lower()
        return "(revogad" in head and len(re.sub(r"\(.*?\)", "", self.text).strip()) < 80

    def latest_year(self) -> int | None:
        years = [n.year for n in self.notes if n.year and n.kind.lower().startswith(("redação", "incluíd", "acrescid", "revogad"))]
        return max(years) if years else None


def norm_key(num: str, suffix: str | None = None) -> str:
    num = num.replace(".", "")
    return f"{int(num)}-{suffix.upper()}" if suffix else str(int(num))


def parse_notes(text: str) -> list[Note]:
    notes = []
    for m in _NOTE.finditer(text):
        kind, rest = m.group(1), m.group(2)
        note = Note(kind=kind, raw=m.group(0).split("⟦")[0].strip(), href=m.group(3) or "")
        ref = _LAW_REF.search(rest)
        if ref:
            note.act, note.number = ref.group(1), ref.group(2)
            if ref.group(4):
                note.year = int(ref.group(4))
        notes.append(note)
    return notes


def split_articles(text: str) -> dict[str, Article]:
    heads = list(_ART_HEAD.finditer(text))
    arts: dict[str, Article] = {}
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        key = norm_key(m.group(1), m.group(2))
        body = text[m.start():end].strip()
        art = Article(key=key, text=body, notes=parse_notes(body))
        prev = arts.get(key)
        if prev is not None:
            # planalto sometimes leaves an older wording unstruck right before the
            # newer one; keep the wording with the most recent amendment note.
            art.superseded = prev.superseded + [prev]
            if (prev.latest_year() or 0) > (art.latest_year() or 0):
                prev.superseded.append(art)
                continue
        arts[key] = art
    return arts


def parse_page(html: str) -> dict[str, Article]:
    return split_articles(html_to_text(html))
