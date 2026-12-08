"""Deterministic claim splitting, source normalization, and lexical scoring."""

from __future__ import annotations

import hashlib
import math
from pathlib import Path
import re
import unicodedata

from .models import AtomicClaim, EvidenceSentence, SourceSnapshot

STOPWORDS = frozenset(
    "a an the and or but if then than that this these those is are was were be been "
    "being do does did have has had to of in on at by for from with as it its their "
    "they we our you your he she his her not no".split()
)
NEGATIONS = frozenset({"not", "no", "never", "neither", "nor", "without", "cannot"})
ANTONYMS = (
    (frozenset({"increase", "increased", "increases", "rise", "rose", "higher"}),
     frozenset({"decrease", "decreased", "decreases", "fall", "fell", "lower"})),
    (frozenset({"success", "successful", "effective"}),
     frozenset({"failure", "failed", "ineffective"})),
    (frozenset({"safe"}), frozenset({"unsafe", "dangerous", "harmful"})),
    (frozenset({"approve", "approved", "accept", "accepted"}),
     frozenset({"reject", "rejected", "deny", "denied"})),
    (frozenset({"before"}), frozenset({"after"})),
)
ABBREVIATIONS = ("Dr.", "Mr.", "Mrs.", "Ms.", "Prof.", "e.g.", "i.e.", "etc.", "vs.")
NUMBER_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40,
    "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
    "hundred": 100, "thousand": 1000, "million": 1000000,
}


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def split_sentences(text: str) -> list[str]:
    """Split on sentence punctuation/newlines while protecting common abbreviations."""

    collapsed = re.sub(r"\s+", " ", text).strip()
    if not collapsed:
        return []
    protected = collapsed
    for index, abbreviation in enumerate(ABBREVIATIONS):
        protected = protected.replace(abbreviation, f"@@ABBR{index}@@")
    pieces = re.split(r"(?<=[.!?])(?:[\"']?)\s+|[\r\n]+", protected)
    sentences = []
    for piece in pieces:
        for index, abbreviation in enumerate(ABBREVIATIONS):
            piece = piece.replace(f"@@ABBR{index}@@", abbreviation)
        cleaned = piece.strip()
        if cleaned:
            sentences.append(cleaned)
    return sentences


def split_atomic_claims(text: str) -> list[AtomicClaim]:
    """Give each sentence a stable ID; conservatively split explicit conjunctions."""

    claims: list[AtomicClaim] = []
    for sentence in split_sentences(text):
        # Only split a coordinating clause when both sides have a subject-like token.
        candidates = re.split(r"\s+but\s+", sentence, flags=re.IGNORECASE)
        if len(candidates) > 1 and all(len(candidate.split()) >= 3 for candidate in candidates):
            parts = candidates
        else:
            parts = [sentence]
        for part in parts:
            cleaned = part.strip()
            if cleaned:
                claims.append(AtomicClaim(claim_id=f"C{len(claims) + 1:03d}", text=cleaned))
    if not claims:
        raise ValueError("claim text must contain at least one non-empty sentence")
    return claims


def normalize_source(source_id: str, path: str, text: str) -> SourceSnapshot:
    """Create stable evidence IDs from the source ID and sentence index."""

    digest = sha256_text(text)
    records = tuple(
        EvidenceSentence(
            evidence_id=f"{source_id}:S{sentence_index + 1:03d}",
            source_id=source_id,
            sentence_index=sentence_index,
            text=sentence,
            content_sha256=digest,
        )
        for sentence_index, sentence in enumerate(split_sentences(text))
    )
    return SourceSnapshot(
        source_id=source_id, path=path, content_sha256=digest, sentences=records
    )


def load_sources(paths: list[str | Path]) -> list[SourceSnapshot]:
    """Read UTF-8 snapshots only; source IDs remain stable within an invocation."""

    snapshots: list[SourceSnapshot] = []
    seen_paths: set[Path] = set()
    for raw_path in paths:
        path = Path(raw_path).expanduser().resolve()
        if path in seen_paths:
            raise ValueError(f"duplicate source path: {path}")
        seen_paths.add(path)
        if not path.is_file():
            raise ValueError(f"source is not a file: {path}")
        text = path.read_text(encoding="utf-8")
        snapshots.append(normalize_source(f"SRC{len(snapshots) + 1}", str(path), text))
    return snapshots


def _stem(token: str) -> str:
    """A deliberately small normalizer, not a linguistic stemmer."""

    if len(token) > 5 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 5 and token.endswith("ing"):
        return token[:-3]
    if len(token) > 4 and token.endswith("ed"):
        return token[:-2]
    if len(token) > 4 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def tokens(text: str) -> list[str]:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", normalized)


def content_tokens(text: str) -> set[str]:
    return {_stem(token) for token in tokens(text) if token not in STOPWORDS}


def numbers(text: str) -> list[float]:
    values: list[float] = []
    raw = tokens(text)
    index = 0
    while index < len(raw):
        token = raw[index]
        if re.fullmatch(r"\d+(?:\.\d+)?", token):
            values.append(float(token))
        elif token in NUMBER_WORDS:
            values.append(float(NUMBER_WORDS[token]))
        index += 1
    return values


def has_negation(text: str) -> bool:
    return any(token in NEGATIONS for token in tokens(text))


def antonym_mismatch(claim: str, evidence: str) -> bool:
    claim_tokens = {_stem(token) for token in tokens(claim)}
    evidence_tokens = {_stem(token) for token in tokens(evidence)}
    for left, right in ANTONYMS:
        if (claim_tokens & left and evidence_tokens & right) or (
            claim_tokens & right and evidence_tokens & left
        ):
            return True
    return False


def numeric_mismatch(claim: str, evidence: str) -> bool:
    claim_numbers = numbers(claim)
    evidence_numbers = numbers(evidence)
    return bool(claim_numbers and evidence_numbers and claim_numbers != evidence_numbers)


def compare_claim_evidence(claim: str, evidence: str) -> dict[str, object]:
    """Return transparent lexical signals without claiming semantic entailment."""

    claim_tokens = content_tokens(claim)
    evidence_tokens = content_tokens(evidence)
    union = claim_tokens | evidence_tokens
    overlap = len(claim_tokens & evidence_tokens) / len(union) if union else 0.0
    coverage = len(claim_tokens & evidence_tokens) / len(claim_tokens) if claim_tokens else 0.0
    numeric = numeric_mismatch(claim, evidence)
    negation = has_negation(claim) != has_negation(evidence)
    antonym = antonym_mismatch(claim, evidence)
    contradiction_signals = numeric or negation or antonym
    relevant = max(overlap, coverage) >= 0.3
    contradiction = contradiction_signals and relevant
    return {
        "lexical_overlap": round(overlap, 6),
        "claim_coverage": round(coverage, 6),
        "contradiction_relevant": relevant,
        "numeric_mismatch": numeric,
        "negation_mismatch": negation,
        "antonym_mismatch": antonym,
        "contradiction": contradiction,
    }


def support_score(claim: str, evidence: str) -> float:
    """Expose the numeric Jaccard score for tests and CLI inspection."""

    return float(compare_claim_evidence(claim, evidence)["lexical_overlap"])


def round_confidence(value: float) -> float:
    """Round and bound a score so JSON serialization is stable."""

    if not math.isfinite(value):
        raise ValueError("confidence must be finite")
    return round(min(1.0, max(0.0, value)), 4)
