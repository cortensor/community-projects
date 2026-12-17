"""Parse Brazilian legal citations such as
"Lei 8.213/1991, art. 60, §§ 3º e 4º, e Decreto 3.048/1999, art. 72, III".
"""
from __future__ import annotations

import re

# Codes cited by name, mapped to the number in their planalto URL.
NAMED = {
    r"Constitui[çc][ãa]o(?: Federal)?|\bCF\b": "cf",
    r"C[óo]digo Civil": "10406",
    r"C[óo]digo de Defesa do Consumidor|\bCDC\b": "8078",
    r"\bCLT\b|Consolida[çc][ãa]o das Leis do Trabalho": "5452",
    r"C[óo]digo de Processo Civil|\bCPC\b": "13105",
    r"C[óo]digo de Tr[âa]nsito(?: Brasileiro)?|\bCTB\b": "9503",
    r"C[óo]digo Eleitoral": "4737",
    r"Estatuto da Crian[çc]a e do Adolescente|\bECA\b": "8069",
    r"\bLOAS\b": "8742",
    r"C[óo]digo Penal": "2848",
}
_NUMBERED = re.compile(
    r"(?:Lei Complementar|\bLC\b|Decreto-Lei|Decreto|Medida Provis[óo]ria|\bMP\b|Emenda Constitucional|\bEC\b|Lei)"
    r"\s*(?:n[ºo°.]*\s*)?(\d[\d.]*)(?:\s*/\s*\d{2,4})?",
    re.I,
)
# Non-statutory instruments: they end a law's segment but are never on planalto.
_OTHER = re.compile(
    r"\b(?:IN|Instru[çc][ãa]o Normativa|Provimento|Portaria|Resolu[çc][ãa]o|C[óo]digo Nacional de Normas|Tema|S[úu]mula|Of[íi]cio|Manual|Nota T[ée]cnica)\b",
)
_NAMED = re.compile("|".join(f"(?P<n{i}>{p})" for i, p in enumerate(NAMED)), re.I)
_NAMED_IDS = list(NAMED.values())
_ACT_NUMBER = re.compile(r"\d[\d.]*\s*/\s*\d{2,4}|\bde\s+\d{4}\b")
_TOKEN = re.compile(
    r"arts?\.|§+|caput|par[aá]grafo\s+[úu]nico|incisos?|al[ií]neas?|"
    r"\d+(?:\.\d+)?\s*(?:º|o\b|°)?(?:-[A-Z]{1,2}(?![A-Za-zÀ-ú]))?",
    re.I,
)
_URL_NUM = re.compile(r"/(?:lcp|del|emc|mpv|l|d)(\d+)", re.I)


def url_law_id(url: str) -> str | None:
    low = url.lower()
    if "/constituicao/constituicao" in low:
        return "cf"
    m = _URL_NUM.search(low.rsplit("/", 1)[-1] and "/" + low.rsplit("/", 1)[-1])
    return m.group(1).lstrip("0") if m else None


def _mentions(fonte: str) -> list[tuple[int, str]]:
    # "(Lei 11.788/2008)" right after a citation names the amending act, not a new citation.
    found = [
        (m.start(), m.group(1).replace(".", "").lstrip("0"))
        for m in _NUMBERED.finditer(fonte)
        if not fonte[max(0, m.start() - 2):m.start()].strip().endswith("(")
    ]
    for m in _NAMED.finditer(fonte):
        idx = next(i for i, g in enumerate(m.groups()) if g)
        found.append((m.start(), _NAMED_IDS[idx]))
    found.extend((m.start(), "other") for m in _OTHER.finditer(fonte))
    found.sort()
    # "CDC (Lei 8.078/1990)" names one act twice; keep the first of adjacent duplicates.
    out: list[tuple[int, str]] = []
    for pos, law_id in found:
        if out and out[-1][1] == law_id:
            continue
        out.append((pos, law_id))
    return out


def _article_tokens(segment: str) -> list[str]:
    segment = _ACT_NUMBER.sub(" ", segment)
    arts, mode = [], None
    for tok in _TOKEN.findall(segment):
        low = tok.lower()
        if low.startswith("art"):
            mode = "art"
        elif low.startswith(("§", "par", "inc", "al", "caput")):
            mode = "sub"
        elif mode == "art":
            m = re.match(r"(\d+(?:\.\d+)?)\s*(?:º|o|°)?(?:-([A-Z]{1,2}))?", tok)
            if m:
                num = m.group(1).replace(".", "")
                arts.append(f"{int(num)}-{m.group(2).upper()}" if m.group(2) else str(int(num)))
    return list(dict.fromkeys(arts))


def articles_for_url(fonte: str, url: str) -> list[str]:
    """Articles of the act at `url` cited in `fonte`.

    The fonte is split at every act mention; segments naming the URL's act win.
    When none names it, a single-act fonte gives all its articles, and a
    multi-act fonte gives the first act's articles (the URL usually points at
    the act that amended it, which quotes the article).
    """
    target = url_law_id(url)
    mentions = _mentions(fonte)
    if not mentions:
        return _article_tokens(fonte)
    segments = []
    for i, (pos, law_id) in enumerate(mentions):
        end = mentions[i + 1][0] if i + 1 < len(mentions) else len(fonte)
        segments.append((law_id, fonte[pos:end]))
    if target:
        found = _article_tokens(" ".join(seg for law_id, seg in segments if law_id == target))
        if found:
            return found
    with_articles = [seg for _, seg in segments if _article_tokens(seg)]
    if len({law_id for law_id, _ in segments}) == 1:
        return _article_tokens(fonte)
    return _article_tokens(with_articles[0]) if with_articles else []
