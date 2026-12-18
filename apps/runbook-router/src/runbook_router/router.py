"""Routing: pick the runbooks a question should be answered from.

The router is deliberately boring and deterministic: a BM25-style score over
the catalog metadata and body, with Korean bigrams so Korean questions can hit
English runbooks by keyword overlap. It exists for three reasons:

* it is the offline selector (no model, no network, reproducible in tests);
* it is the oracle the fixture model uses when a bench run has no API key;
* its ranking is what makes the "routing hit rate vs catalog size" number
  measurable instead of anecdotal.

A real deployment can swap in the SDK's own LLM selector; the rest of the
pipeline (capsule, validation, refusal) does not care who chose.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Iterable, Sequence

from .catalog import Document

_TOKEN_RE = re.compile(r"[0-9A-Za-z_]+(?:[-.][0-9A-Za-z_]+)*|[가-힣]+")
_STOP = frozenset(
    """a an and are as at be by for from has have how i if in into is it its me my
    of on or our should so than that the their them then there these this to use
    used was we were what when where which who why will with you your do does did
    """.split()
)


@dataclass(frozen=True)
class RouteHit:
    skill_id: str
    score: float
    matched: tuple[str, ...] = ()


def tokenize(text: str) -> list[str]:
    out: list[str] = []

    def add(token: str) -> None:
        if token and token not in out:
            out.append(token)

    for match in _TOKEN_RE.finditer(str(text or "").lower()):
        token = match.group(0)
        if not token.isascii():
            # Korean: the run itself plus character bigrams, so "웹훅" hits "웹훅이".
            add(token)
            if len(token) >= 2:
                for index in range(len(token) - 1):
                    add(token[index : index + 2])
            continue
        pieces = [piece for piece in re.split(r"[-._]", token) if piece]
        for piece in pieces:
            if len(piece) >= 2 and piece not in _STOP:
                add(piece)
                if piece.endswith("s") and len(piece) > 3:
                    add(piece[:-1])
        if len(pieces) > 1:
            add("".join(pieces))
    return out


def profile_text(document: Document) -> str:
    """The searchable text of one runbook, metadata first."""

    parts: list[str] = [document.name.replace("-", " "), document.description]
    parts.extend(document.tags)
    parts.extend(document.keywords)
    parts.extend(document.headings)
    parts.append(document.text)
    return "\n".join(str(part) for part in parts if part)


class Router:
    """BM25-style lexical router over a fixed catalog."""

    def __init__(self, documents: Sequence[Document], *, k1: float = 1.2, b: float = 0.6) -> None:
        self.documents = list(documents)
        self.k1 = k1
        self.b = b
        self._tokens: list[list[str]] = [tokenize(profile_text(document)) for document in self.documents]
        self._lengths = [len(tokens) for tokens in self._tokens]
        self._avg_length = (sum(self._lengths) / len(self._lengths)) if self._lengths else 0.0
        self._df: dict[str, int] = {}
        for tokens in self._tokens:
            for token in set(tokens):
                self._df[token] = self._df.get(token, 0) + 1
        self._tf: list[dict[str, int]] = []
        for tokens in self._tokens:
            counts: dict[str, int] = {}
            for token in tokens:
                counts[token] = counts.get(token, 0) + 1
            self._tf.append(counts)

    def _idf(self, token: str) -> float:
        total = len(self.documents)
        df = self._df.get(token, 0)
        return math.log(1.0 + (total - df + 0.5) / (df + 0.5))

    def score(self, question: str) -> list[RouteHit]:
        query_tokens = list(dict.fromkeys(tokenize(question)))
        hits: list[RouteHit] = []
        for index, document in enumerate(self.documents):
            counts = self._tf[index]
            length = self._lengths[index] or 1
            score = 0.0
            matched: list[str] = []
            for token in query_tokens:
                tf = counts.get(token, 0)
                if not tf:
                    continue
                denom = tf + self.k1 * (1 - self.b + self.b * length / (self._avg_length or 1.0))
                score += self._idf(token) * (tf * (self.k1 + 1)) / denom
                matched.append(token)
            if score > 0:
                hits.append(RouteHit(skill_id=document.skill_id, score=round(score, 4), matched=tuple(matched)))
        hits.sort(key=lambda hit: hit.score, reverse=True)
        return hits

    def select(self, question: str, k: int = 1, *, min_score: float = 0.0) -> list[RouteHit]:
        hits = [hit for hit in self.score(question) if hit.score > min_score]
        return hits[: max(0, k)]


def select_documents(
    documents: Iterable[Document], question: str, k: int = 1, *, min_score: float = 0.0
) -> list[Document]:
    ordered = list(documents)
    router = Router(ordered)
    by_id = {document.skill_id: document for document in ordered}
    return [by_id[hit.skill_id] for hit in router.select(question, k=k, min_score=min_score)]
