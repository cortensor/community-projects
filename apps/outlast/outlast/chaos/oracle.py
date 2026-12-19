"""Ground truth for the benchmark.

The oracle knows what was submitted, reads the ledger, and is told what each submitter
ended up believing. It never looks inside the system under test, so the same judgement is
applied to every arm.

Per business key, first match wins:

    duplicated      more than one ledger row
    wrong           a row holding input nobody submitted, or a submitter told "done" for
                    input that is not the input recorded
    completed       one row, and the submitter of that input was told "done"
    unacknowledged  one row, and the submitter of that input was not told "done"
    lost            no row, and a submitter believes it is done
    stuck           no row, and a submitter is still trying (or has no answer) at the end
    failed          no row, and every submitter was told it failed or conflicted
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping

CLASSES = ("completed", "duplicated", "wrong", "lost", "failed", "stuck", "unacknowledged")
BELIEFS = ("done", "conflict", "gave_up", "trying")


class Oracle:
    def __init__(self) -> None:
        self._submitted: dict[str, list[str]] = defaultdict(list)

    def submitted(self, business_key: str, input_sha256: str) -> None:
        """Record that this input was submitted under this key (by anyone, at any time)."""
        if input_sha256 not in self._submitted[business_key]:
            self._submitted[business_key].append(input_sha256)

    def classify(
        self,
        ledger_rows: Iterable[tuple[str, str]],
        beliefs: Mapping[tuple[str, str], str],
    ) -> dict[str, str]:
        """ledger_rows: (business_key, input_sha256) per row.
        beliefs: (business_key, input_sha256) -> what the submitter of that input believes."""
        rows: dict[str, list[str]] = defaultdict(list)
        for key, sha in ledger_rows:
            rows[key].append(sha)
        result = {}
        for key in list(self._submitted) + [k for k in rows if k not in self._submitted]:
            result[key] = self._one(rows.get(key, []), self._submitted.get(key, []),
                                    {sha: belief for (k, sha), belief in beliefs.items() if k == key})
        return result

    @staticmethod
    def _one(rows: list[str], submitted: list[str], beliefs: dict[str, str]) -> str:
        if len(rows) > 1:
            return "duplicated"
        if len(rows) == 1:
            recorded = rows[0]
            told_done_for_other_input = any(b == "done" and sha != recorded for sha, b in beliefs.items())
            if recorded not in submitted or told_done_for_other_input:
                return "wrong"
            return "completed" if beliefs.get(recorded) == "done" else "unacknowledged"
        if any(b == "done" for b in beliefs.values()):
            return "lost"
        if any(b == "trying" for b in beliefs.values()) or len(beliefs) < len(submitted):
            return "stuck"
        return "failed"


def summarize(classified: Mapping[str, str]) -> dict[str, int]:
    counts = Counter(classified.values())
    return {name: counts.get(name, 0) for name in CLASSES}


def merge_beliefs(rows: Iterable[tuple[str, str, str, str]]) -> dict[tuple[str, str], str]:
    """rows: (submitter, business_key, input_sha256, belief). Two submitters can send the
    same input under one key; that input counts as "done" only if every one of them was
    told so. Otherwise the least settled belief stands."""
    rank = {"trying": 0, "gave_up": 1, "conflict": 2, "done": 3}
    merged: dict[tuple[str, str], str] = {}
    for _submitter, key, sha, belief in rows:
        held = merged.get((key, sha))
        if held is None or rank[belief] < rank[held]:
            merged[(key, sha)] = belief
    return merged
