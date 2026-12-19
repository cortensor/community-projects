"""One canonical form for job input, so both machines compute the same digest."""

from __future__ import annotations

import hashlib
import json
from typing import Any


def canonical_json(value: Any) -> str:
    """The text both machines hash. The value goes through JSON once before its keys are
    sorted: JSON turns every key into a string (and a tuple into a list), and the worker only
    ever sees that form. Sorting the original keys would order {3: .., 10: ..} as 3, 10 here
    and as "10", "3" there."""
    as_sent = json.loads(json.dumps(value, ensure_ascii=False, allow_nan=False))
    return json.dumps(
        as_sent, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def input_sha256(method: str, input: dict) -> str:
    text = canonical_json({"input": input, "method": method})
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
