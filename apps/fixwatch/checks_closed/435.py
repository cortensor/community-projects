"""#435 @tool arguments typed as a Pydantic model or dataclass reach the function as plain dicts.

Bug signal: the handler, given the validated args model, calls the function with dicts, so `f.chain`
raises AttributeError.
Fixed: the function gets a Filter and a Window instance and returns "solana >= 3 over 7d".
Fix PR: #436 (merged 2026-10-28).
Source: written from fix PR 436 tests (issue repro).
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

from dataclasses import dataclass
from enum import Enum

from pydantic import BaseModel

from openminion import tool


class Chain(str, Enum):
    solana = "solana"


class Filter(BaseModel):
    chain: Chain
    min_score: int = 0


@dataclass
class Window:
    days: int


@tool
def scan_campaigns(f: Filter, window: Window) -> str:
    """Scan campaigns."""
    return f"{f.chain.value} >= {f.min_score} over {window.days}d"


raw = {"f": {"chain": "solana", "min_score": 3}, "window": {"days": 7}}
results = {}
for label, payload in (("model", scan_campaigns.tool_args_model.model_validate(raw)), ("mapping", raw)):
    try:
        results[label] = scan_campaigns.tool_decl.handler(payload)
    except AttributeError as exc:
        results[label] = f"AttributeError: {exc}"
bad = {k: v for k, v in results.items() if v != "solana >= 3 over 7d"}
if bad:
    print(f"BUG: structured args not passed as instances: {bad}")
    sys.exit(1)
print(f"FIXED: {results}")
sys.exit(0)
