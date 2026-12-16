"""Example toolset under test, with a trajectory recorder.

Each tool records (name, args, result) into a module-level registry
before returning, so the runner can diff the real trajectory against
the case expectations. Tools are deliberately deterministic and
offline: arithmetic, a fixture price lookup, and text counting.
"""
from __future__ import annotations

from typing import Any

from openminion import tool

from .trajectory import ToolCall

_RECORDED: list[ToolCall] = []

PRICE_FIXTURE = {
    "widget-pro": 1299,
    "gadget-mini": 249,
    "sensor-kit": 499,
}


def reset_recorder() -> None:
    _RECORDED.clear()


def recorded_calls() -> list[ToolCall]:
    return list(_RECORDED)


def _record(name: str, args: dict[str, Any], result: Any) -> Any:
    _RECORDED.append(ToolCall(tool=name, args=args, result=result))
    return result


@tool(min_scope="READ_ONLY", idempotent=True)
def add(a: int, b: int) -> int:
    """Add two integers and return the sum."""
    return _record("add", {"a": a, "b": b}, a + b)


@tool(min_scope="READ_ONLY", idempotent=True)
def multiply(a: int, b: int) -> int:
    """Multiply two integers and return the product."""
    return _record("multiply", {"a": a, "b": b}, a * b)


@tool(min_scope="READ_ONLY", idempotent=True)
def lookup_price(item: str) -> int:
    """Look up the catalog price (USD) of an item by its SKU name."""
    if item not in PRICE_FIXTURE:
        _RECORDED.append(
            ToolCall(tool="lookup_price", args={"item": item},
                     error=f"unknown item: {item}")
        )
        raise ValueError(f"unknown item: {item}")
    return _record("lookup_price", {"item": item}, PRICE_FIXTURE[item])


@tool(min_scope="READ_ONLY", idempotent=True)
def apply_discount(price: float, percent: float) -> float:
    """Apply a percentage discount to a price and return the final price."""
    result = round(price * (1 - percent / 100.0), 2)
    return _record(
        "apply_discount", {"price": price, "percent": percent}, result
    )


@tool(min_scope="READ_ONLY", idempotent=True)
def count_words(text: str) -> int:
    """Count the number of whitespace-separated words in a text."""
    return _record("count_words", {"text": text}, len(text.split()))


EXAMPLE_TOOLS = [add, multiply, lookup_price, apply_discount, count_words]
