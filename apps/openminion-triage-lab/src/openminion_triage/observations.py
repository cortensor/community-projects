from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

CONTENT_WORD = re.compile(r"[a-z0-9]{4,}")
CLAIM_NUMBER = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)(%?)")
FIELD_WORD_MIN_LENGTH = 4
VERBATIM_MIN_LENGTH = 8
PARTIAL_MIN_OVERLAP = 2
PARTIAL_MIN_COVERAGE = 0.5
NUMBER_WORDS = {
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
}
VALUES_MIN_LIST_ITEMS = 2
VALUES_MIN_LIST_COVERAGE = 0.5

MATCH_VERBATIM = "verbatim"
MATCH_VALUES = "values"
MATCH_PARTIAL = "partial"
MATCH_NAMED = "named"
MATCH_NONE = "none"

MATCH_RANK = {MATCH_VERBATIM: 4, MATCH_VALUES: 3, MATCH_PARTIAL: 2, MATCH_NAMED: 1}


@dataclass
class ToolObservation:
    sequence: int
    tool: str
    arguments: dict[str, Any]
    facts: dict[str, Any]
    result_excerpt: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "sequence": self.sequence,
            "tool": self.tool,
            "arguments": self.arguments,
            "facts": self.facts,
            "result_excerpt": self.result_excerpt,
        }


@dataclass
class EvidenceLink:
    claim: str
    tool: str | None
    arguments: dict[str, Any]
    match: str
    facts: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "claim": self.claim,
            "tool": self.tool,
            "arguments": self.arguments,
            "match": self.match,
            "facts": self.facts,
        }


def content_words(text: str) -> set[str]:
    return set(CONTENT_WORD.findall(text.lower()))


def fact_match_kind(claim: str, value: str) -> str | None:
    claim_normalized = claim.lower()
    value_normalized = value.lower().strip()
    if not value_normalized:
        return None
    if len(value_normalized) >= VERBATIM_MIN_LENGTH and value_normalized in claim_normalized:
        return MATCH_VERBATIM
    value_words = content_words(value_normalized)
    if len(value_words) < PARTIAL_MIN_OVERLAP:
        return None
    claim_words = content_words(claim)
    overlap = value_words & claim_words
    if len(overlap) < PARTIAL_MIN_OVERLAP:
        return None
    if len(overlap) / len(value_words) >= PARTIAL_MIN_COVERAGE:
        return MATCH_PARTIAL
    return None


def _fact_strings(facts: dict[str, Any]) -> list[str]:
    values: list[str] = []
    for value in facts.values():
        if isinstance(value, str):
            values.append(value)
        elif isinstance(value, list):
            values.extend(item for item in value if isinstance(item, str))
    return values


def _fact_lists(facts: dict[str, Any]) -> list[list[str]]:
    return [
        [item for item in value if isinstance(item, str) and item.strip()]
        for value in facts.values()
        if isinstance(value, list)
    ]


def _fact_numbers(facts: dict[str, Any]) -> list[tuple[str, float]]:
    numbers: list[tuple[str, float]] = []
    for key, value in facts.items():
        if isinstance(value, bool):
            continue
        if isinstance(value, int | float):
            numbers.append((str(key), float(value)))
        elif isinstance(value, dict):
            numbers.extend(_fact_numbers(value))
    return numbers


def claim_numbers(claim: str) -> set[float]:
    numbers: set[float] = set()
    for digits, percent in CLAIM_NUMBER.findall(claim):
        value = float(digits)
        numbers.add(value / 100 if percent else value)
    for word in re.findall(r"[a-z]+", claim.lower()):
        if word in NUMBER_WORDS:
            numbers.add(float(NUMBER_WORDS[word]))
    return numbers


def _claim_names_word(claim_words: set[str], word: str) -> bool:
    return any(candidate.rstrip("s") == word.rstrip("s") for candidate in claim_words)


def _claim_names_field(claim_words: set[str], key: str) -> bool:
    field_words = [
        word
        for word in re.split(r"[^a-z0-9]+", key.lower())
        if len(word) >= FIELD_WORD_MIN_LENGTH
    ]
    return any(_claim_names_word(claim_words, word) for word in field_words)


def _list_items_named(claim: str, items: list[str]) -> int:
    claim_normalized = claim.lower()
    named = 0
    for item in items:
        pattern = rf"(?<![a-z0-9]){re.escape(item.lower().strip())}(?![a-z0-9])"
        if re.search(pattern, claim_normalized):
            named += 1
    return named


def values_match(claim: str, facts: dict[str, Any]) -> bool:
    for items in _fact_lists(facts):
        named = _list_items_named(claim, items)
        if named >= VALUES_MIN_LIST_ITEMS and named / len(items) >= VALUES_MIN_LIST_COVERAGE:
            return True
    stated = claim_numbers(claim)
    if not stated:
        return False
    claim_words = set(re.findall(r"[a-z0-9]+", claim.lower()))
    return any(
        value in stated and _claim_names_field(claim_words, key)
        for key, value in _fact_numbers(facts)
    )


class ObservationLog:
    def __init__(self) -> None:
        self._observations: list[ToolObservation] = []

    def record(
        self,
        tool: str,
        arguments: dict[str, Any],
        facts: dict[str, Any],
        result_excerpt: str,
    ) -> ToolObservation:
        observation = ToolObservation(
            sequence=len(self._observations) + 1,
            tool=tool,
            arguments=arguments,
            facts=facts,
            result_excerpt=result_excerpt,
        )
        self._observations.append(observation)
        return observation

    @property
    def observations(self) -> list[ToolObservation]:
        return list(self._observations)

    @property
    def tool_names(self) -> list[str]:
        return [observation.tool for observation in self._observations]

    def link_claim(self, claim: str) -> EvidenceLink:
        best: EvidenceLink | None = None
        best_rank = -1
        for observation in self._observations:
            kind = self._best_kind(claim, observation)
            if kind is None:
                continue
            rank = MATCH_RANK[kind]
            if rank <= best_rank:
                continue
            best_rank = rank
            best = EvidenceLink(
                claim=claim,
                tool=observation.tool,
                arguments=observation.arguments,
                match=kind,
                facts=observation.facts,
            )
        if best is None:
            return EvidenceLink(claim=claim, tool=None, arguments={}, match=MATCH_NONE)
        return best

    def link_claims(self, claims: Iterable[str]) -> list[EvidenceLink]:
        return [self.link_claim(claim) for claim in claims]

    @staticmethod
    def _best_kind(claim: str, observation: ToolObservation) -> str | None:
        kinds = {
            fact_match_kind(claim, value) for value in _fact_strings(observation.facts)
        }
        if MATCH_VERBATIM in kinds:
            return MATCH_VERBATIM
        if values_match(claim, observation.facts):
            return MATCH_VALUES
        if MATCH_PARTIAL in kinds:
            return MATCH_PARTIAL
        if observation.tool.lower() in claim.lower():
            return MATCH_NAMED
        return None
