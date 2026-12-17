"""Deterministic offline analysis primitives for Minion X-Ray."""

from minion_xray.analyzer.cache_diff import (
    canonicalize_request_sections,
    compute_cache_bust_diff,
)
from minion_xray.analyzer.context import parse_context_segments
from minion_xray.analyzer.demo_traces import (
    BLOAT_RUN_ID,
    CACHE_RUN_ID,
    load_demo_traces,
)
from minion_xray.analyzer.rules import (
    BLOAT_SHARE_THRESHOLD,
    BLOAT_TOKEN_THRESHOLD,
    CACHE_DROP_THRESHOLD,
    DEAD_WEIGHT_MIN_ROUNDS,
    DEAD_WEIGHT_MIN_TOKENS,
    LOOP_MIN_ROUNDS,
    analyze_run_findings,
)
from minion_xray.analyzer.tokenizer import estimate_cost_usd, estimate_tokens

__all__ = [
    "BLOAT_RUN_ID",
    "BLOAT_SHARE_THRESHOLD",
    "BLOAT_TOKEN_THRESHOLD",
    "CACHE_DROP_THRESHOLD",
    "CACHE_RUN_ID",
    "DEAD_WEIGHT_MIN_ROUNDS",
    "DEAD_WEIGHT_MIN_TOKENS",
    "LOOP_MIN_ROUNDS",
    "analyze_run_findings",
    "canonicalize_request_sections",
    "compute_cache_bust_diff",
    "estimate_cost_usd",
    "estimate_tokens",
    "load_demo_traces",
    "parse_context_segments",
]
