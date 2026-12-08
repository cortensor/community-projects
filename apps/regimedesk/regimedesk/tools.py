"""OpenMinion tools for RegimeDesk.

Four read-only tools gather and classify live CoinMarketCap data; one
write tool persists the finished briefing and is approval-gated by the
OpenMinion action policy (WRITE_SAFE + non-idempotent => confirmation).

All tools return compact JSON strings so a model can pass outputs between
steps verbatim. Validation failures raise ``ValueError`` with an
instructive message the model can act on.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from openminion import tool

from . import cmc, regime, store
from .schemas import RegimeBriefing

_STORE_DIR: Path = Path("briefings")


def configure(store_dir: Path | str) -> None:
    """Point the briefing tools at a store directory (called by the CLI)."""
    global _STORE_DIR
    _STORE_DIR = Path(store_dir)


def store_dir() -> Path:
    return _STORE_DIR


def _parse_json_arg(raw: str, *, arg_name: str, producer: str) -> dict[str, Any]:
    try:
        parsed = json.loads(raw)
    except (json.JSONDecodeError, TypeError) as exc:
        raise ValueError(
            f"{arg_name} is not valid JSON ({exc}). Call {producer} again and "
            f"pass its output unchanged."
        ) from exc
    if not isinstance(parsed, dict):
        raise ValueError(f"{arg_name} must be a JSON object from {producer}.")
    return parsed


@tool(min_scope="READ_ONLY", idempotent=True)
def fetch_global_metrics() -> str:
    """Fetch live global crypto market metrics from CoinMarketCap (keyless).

    Returns JSON with BTC/ETH dominance, total market cap, 24h market-cap
    change, stablecoin market cap and share, and 24h volume.
    """
    metrics = cmc.fetch_global_metrics()
    return json.dumps(metrics.to_dict())


@tool(min_scope="READ_ONLY", idempotent=True)
def fetch_breadth(limit: int = 100) -> str:
    """Fetch market breadth from the top CoinMarketCap listings.

    Returns JSON with the share of advancing assets, the median 24h change,
    and the top gainers/losers among the top ``limit`` listings.
    """
    listings = cmc.fetch_listings(limit=limit)
    breadth = regime.compute_breadth(listings)
    return json.dumps(breadth.to_dict())


@tool(min_scope="READ_ONLY", idempotent=True)
def classify_regime(global_metrics_json: str, breadth_json: str) -> str:
    """Classify the market regime from fetched metrics and breadth.

    Pass the exact JSON strings returned by fetch_global_metrics and
    fetch_breadth. Returns JSON with the regime verdict (Risk-On / Neutral /
    Risk-Off), confidence, and the four signal votes.
    """
    global_data = _parse_json_arg(
        global_metrics_json, arg_name="global_metrics_json", producer="fetch_global_metrics"
    )
    breadth_data = _parse_json_arg(
        breadth_json, arg_name="breadth_json", producer="fetch_breadth"
    )
    try:
        metrics = cmc.GlobalMetrics(
            btc_dominance=float(global_data["btc_dominance_pct"]),
            eth_dominance=float(global_data.get("eth_dominance_pct") or 0.0),
            total_market_cap_usd=float(global_data["total_market_cap_usd"]),
            market_cap_change_24h_pct=float(global_data["market_cap_change_24h_pct"]),
            stablecoin_market_cap_usd=float(global_data["stablecoin_market_cap_usd"]),
            total_volume_24h_usd=float(global_data.get("total_volume_24h_usd") or 0.0),
            volume_change_24h_pct=float(global_data.get("volume_change_24h_pct") or 0.0),
            last_updated=str(global_data.get("last_updated") or ""),
        )
        breadth = regime.Breadth(
            sample_size=int(breadth_data["sample_size"]),
            advancers_pct=float(breadth_data["advancers_pct"]),
            median_change_24h_pct=float(breadth_data["median_change_24h_pct"]),
            top_gainers=tuple(breadth_data.get("top_gainers") or ()),
            top_losers=tuple(breadth_data.get("top_losers") or ()),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(
            f"classify_regime inputs are missing required fields ({exc}). "
            "Pass the fetch_global_metrics and fetch_breadth outputs unchanged."
        ) from exc
    verdict = regime.classify(metrics, breadth)
    return json.dumps(verdict.to_dict())


@tool(min_scope="READ_ONLY", idempotent=True)
def recall_briefings(limit: int = 3) -> str:
    """Recall the most recent stored regime briefings (newest first).

    Returns JSON with prior verdicts so the new briefing can state what
    changed. An empty list means this is the first briefing on record.
    """
    records = store.read_briefings(limit=limit, store_dir=_STORE_DIR)
    slim = [
        {
            "saved_at": record.get("saved_at"),
            "regime": record.get("regime"),
            "confidence": record.get("confidence"),
            "headline": record.get("headline"),
        }
        for record in records
    ]
    return json.dumps({"previous_briefings": slim})


@tool(idempotent=False)
def save_briefing(briefing_json: str) -> str:
    """Persist a finished regime briefing to the briefing store.

    This is a WRITE: the operator must approve it. Pass the complete
    briefing as JSON matching the RegimeBriefing schema. Returns the store
    path on success.
    """
    data = _parse_json_arg(
        briefing_json, arg_name="briefing_json", producer="your final briefing draft"
    )
    try:
        briefing = RegimeBriefing.model_validate(data)
    except Exception as exc:  # pydantic ValidationError, surfaced instructively
        raise ValueError(
            f"briefing_json does not match the RegimeBriefing schema: {exc}"
        ) from exc
    record = briefing.model_dump()
    record["saved"] = True
    path = store.append_briefing(record, store_dir=_STORE_DIR)
    return json.dumps({"saved": True, "store_path": str(path), "regime": briefing.regime})


ALL_TOOLS = [
    fetch_global_metrics,
    fetch_breadth,
    classify_regime,
    recall_briefings,
    save_briefing,
]
