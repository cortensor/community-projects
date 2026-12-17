"""Deterministic token and USD cost estimation helpers."""

from __future__ import annotations

from minion_xray.models import MODEL_PRICING_PER_1M, ModelPricing

_FALLBACK_PRICING = ModelPricing(0.50, 1.50, 0.10)


def _is_cjk(char: str) -> bool:
    code = ord(char)
    return (
        0x3400 <= code <= 0x4DBF
        or 0x4E00 <= code <= 0x9FFF
        or 0xF900 <= code <= 0xFAFF
        or 0x20000 <= code <= 0x2CEAF
        or 0x2E80 <= code <= 0x30FF
        or 0xAC00 <= code <= 0xD7AF
        or 0x3000 <= code <= 0x303F
        or 0xFF00 <= code <= 0xFFEF
    )


def estimate_tokens(text: str) -> int:
    """Estimate token count deterministically (CJK ~1 token/char, ASCII ~4 chars/token)."""

    if not text:
        return 0
    cjk = sum(1 for char in text if _is_cjk(char))
    other = len(text) - cjk
    return max(1, cjk + (other + 3) // 4)


def estimate_cost_usd(
    model: str,
    input_tokens: int,
    output_tokens: int,
    cached_input_tokens: int = 0,
) -> float:
    """Estimate USD cost using ``MODEL_PRICING_PER_1M`` and round to 6 decimals."""

    pricing = MODEL_PRICING_PER_1M.get(model, _FALLBACK_PRICING)
    safe_input = max(0, input_tokens)
    safe_output = max(0, output_tokens)
    safe_cached = min(max(0, cached_input_tokens), safe_input)
    uncached = max(0, safe_input - safe_cached)
    cost = (
        uncached * pricing.input_per_1m_usd
        + safe_cached * pricing.cached_input_per_1m_usd
        + safe_output * pricing.output_per_1m_usd
    ) / 1_000_000
    return round(cost, 6)
