"""Deterministic market-regime classifier.

Four independent signals vote Risk-On / Neutral / Risk-Off. The verdict is
the majority; conflicting signals produce Neutral with low confidence
instead of a forced directional call. Every number in the output traces to
a CoinMarketCap response field — the classifier adds no data of its own.

Rule table (also in README.md):

  Signal                Risk-On            Neutral          Risk-Off
  --------------------  -----------------  ---------------  -----------------
  BTC dominance         < 48%              48-55%           > 55%
  Total mcap 24h Δ      > +2%              -2%..+2%         < -2%
  Stablecoin share      < 10%              10-15%           > 15%
  Breadth (% advancers) > 60%              40-60%           < 40%

Confidence: 4/4 signals agree -> high; 3/4 -> medium; otherwise low.
A tie between Risk-On and Risk-Off votes resolves to Neutral.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from typing import Any, Literal

from .cmc import GlobalMetrics, Listing

Vote = Literal["risk_on", "neutral", "risk_off"]
Regime = Literal["Risk-On", "Neutral", "Risk-Off"]


@dataclass(frozen=True)
class SignalVote:
    signal: str
    value: float
    unit: str
    vote: Vote
    reading: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "signal": self.signal,
            "value": round(self.value, 3),
            "unit": self.unit,
            "vote": self.vote,
            "reading": self.reading,
        }


@dataclass(frozen=True)
class Breadth:
    sample_size: int
    advancers_pct: float
    median_change_24h_pct: float
    top_gainers: tuple[dict[str, Any], ...]
    top_losers: tuple[dict[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "sample_size": self.sample_size,
            "advancers_pct": round(self.advancers_pct, 1),
            "median_change_24h_pct": round(self.median_change_24h_pct, 3),
            "top_gainers": list(self.top_gainers),
            "top_losers": list(self.top_losers),
        }


@dataclass(frozen=True)
class RegimeVerdict:
    regime: Regime
    confidence: Literal["high", "medium", "low"]
    votes: tuple[SignalVote, ...]
    summary: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "regime": self.regime,
            "confidence": self.confidence,
            "votes": [v.to_dict() for v in self.votes],
            "summary": self.summary,
        }


def compute_breadth(listings: list[Listing], *, movers: int = 5) -> Breadth:
    if not listings:
        raise ValueError("breadth needs at least one listing")
    changes = [item.percent_change_24h for item in listings]
    advancers = sum(1 for change in changes if change > 0)
    ranked = sorted(listings, key=lambda item: item.percent_change_24h, reverse=True)

    def mover(item: Listing) -> dict[str, Any]:
        return {
            "symbol": item.symbol,
            "percent_change_24h": round(item.percent_change_24h, 2),
            "percent_change_7d": round(item.percent_change_7d, 2),
        }

    gainers = tuple(mover(item) for item in ranked[:movers])
    losers = tuple(mover(item) for item in ranked[-movers:][::-1])
    return Breadth(
        sample_size=len(listings),
        advancers_pct=100.0 * advancers / len(listings),
        median_change_24h_pct=statistics.median(changes),
        top_gainers=gainers,
        top_losers=losers,
    )


def _dominance_vote(metrics: GlobalMetrics) -> SignalVote:
    value = metrics.btc_dominance
    if value > 55.0:
        vote: Vote = "risk_off"
        reading = "capital hiding in BTC; alts out of favour"
    elif value < 48.0:
        vote = "risk_on"
        reading = "capital rotating into alts; risk appetite broad"
    else:
        vote = "neutral"
        reading = "dominance in the balanced band"
    return SignalVote("btc_dominance", value, "%", vote, reading)


def _momentum_vote(metrics: GlobalMetrics) -> SignalVote:
    value = metrics.market_cap_change_24h_pct
    if value > 2.0:
        vote: Vote = "risk_on"
        reading = "total market cap expanding on the day"
    elif value < -2.0:
        vote = "risk_off"
        reading = "total market cap contracting on the day"
    else:
        vote = "neutral"
        reading = "market cap roughly flat on the day"
    return SignalVote("market_cap_change_24h", value, "%", vote, reading)


def _stablecoin_vote(metrics: GlobalMetrics) -> SignalVote:
    value = metrics.stablecoin_share_pct
    if value > 15.0:
        vote: Vote = "risk_off"
        reading = "large stablecoin share: cash parked defensively"
    elif value < 10.0:
        vote = "risk_on"
        reading = "small stablecoin share: capital deployed"
    else:
        vote = "neutral"
        reading = "stablecoin share in the normal band"
    return SignalVote("stablecoin_share", value, "%", vote, reading)


def _breadth_vote(breadth: Breadth) -> SignalVote:
    value = breadth.advancers_pct
    if value > 60.0:
        vote: Vote = "risk_on"
        reading = "broad participation: most top assets advancing"
    elif value < 40.0:
        vote = "risk_off"
        reading = "narrow participation: most top assets declining"
    else:
        vote = "neutral"
        reading = "mixed participation across top assets"
    return SignalVote("breadth_advancers", value, "%", vote, reading)


def classify(metrics: GlobalMetrics, breadth: Breadth) -> RegimeVerdict:
    votes = (
        _dominance_vote(metrics),
        _momentum_vote(metrics),
        _stablecoin_vote(metrics),
        _breadth_vote(breadth),
    )
    counts = {"risk_on": 0, "neutral": 0, "risk_off": 0}
    for vote in votes:
        counts[vote.vote] += 1

    if counts["risk_on"] > counts["risk_off"] and counts["risk_on"] >= counts["neutral"]:
        regime: Regime = "Risk-On"
        agree = counts["risk_on"]
    elif counts["risk_off"] > counts["risk_on"] and counts["risk_off"] >= counts["neutral"]:
        regime = "Risk-Off"
        agree = counts["risk_off"]
    else:
        regime = "Neutral"
        agree = counts["neutral"]

    if agree == len(votes):
        confidence: Literal["high", "medium", "low"] = "high"
    elif agree == len(votes) - 1:
        confidence = "medium"
    else:
        confidence = "low"

    vote_line = ", ".join(
        f"{v.signal}={v.value:.2f}{v.unit} ({v.vote.replace('_', '-')})" for v in votes
    )
    summary = (
        f"{regime} ({confidence} confidence): {counts['risk_on']} risk-on / "
        f"{counts['neutral']} neutral / {counts['risk_off']} risk-off votes. {vote_line}."
    )
    return RegimeVerdict(
        regime=regime, confidence=confidence, votes=votes, summary=summary
    )
