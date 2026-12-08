"""Classifier + breadth tests (deterministic, no network)."""

from __future__ import annotations

import unittest

from regimedesk.cmc import GlobalMetrics, Listing
from regimedesk.regime import Breadth, classify, compute_breadth


def metrics(
    *,
    btc_dominance: float = 52.0,
    mcap_change: float = 0.0,
    stablecoin_share: float = 12.0,
) -> GlobalMetrics:
    total = 1_700_000_000_000.0
    return GlobalMetrics(
        btc_dominance=btc_dominance,
        eth_dominance=10.0,
        total_market_cap_usd=total,
        market_cap_change_24h_pct=mcap_change,
        stablecoin_market_cap_usd=total * stablecoin_share / 100.0,
        total_volume_24h_usd=90_000_000_000.0,
        volume_change_24h_pct=1.0,
        last_updated="2026-12-08T00:00:00.000Z",
    )


def breadth(advancers_pct: float = 50.0) -> Breadth:
    return Breadth(
        sample_size=100,
        advancers_pct=advancers_pct,
        median_change_24h_pct=0.0,
        top_gainers=(),
        top_losers=(),
    )


def listing(symbol: str, change: float) -> Listing:
    return Listing(
        rank=1,
        symbol=symbol,
        name=symbol,
        price_usd=1.0,
        percent_change_24h=change,
        percent_change_7d=0.0,
        volume_24h_usd=0.0,
        market_cap_usd=0.0,
    )


class TestBreadth(unittest.TestCase):
    def test_advancers_and_median(self) -> None:
        result = compute_breadth(
            [listing("A", 5.0), listing("B", -1.0), listing("C", 2.0), listing("D", -3.0)]
        )
        self.assertEqual(result.sample_size, 4)
        self.assertEqual(result.advancers_pct, 50.0)
        self.assertEqual(result.median_change_24h_pct, 0.5)

    def test_movers_ranked(self) -> None:
        result = compute_breadth(
            [listing("A", 5.0), listing("B", -9.0), listing("C", 2.0)], movers=2
        )
        self.assertEqual([g["symbol"] for g in result.top_gainers], ["A", "C"])
        self.assertEqual(result.top_losers[0]["symbol"], "B")

    def test_empty_listings_rejected(self) -> None:
        with self.assertRaises(ValueError):
            compute_breadth([])


class TestClassify(unittest.TestCase):
    def test_all_risk_off_high_confidence(self) -> None:
        verdict = classify(
            metrics(btc_dominance=58.0, mcap_change=-3.5, stablecoin_share=17.0),
            breadth(30.0),
        )
        self.assertEqual(verdict.regime, "Risk-Off")
        self.assertEqual(verdict.confidence, "high")
        self.assertTrue(all(v.vote == "risk_off" for v in verdict.votes))

    def test_all_risk_on_high_confidence(self) -> None:
        verdict = classify(
            metrics(btc_dominance=45.0, mcap_change=3.5, stablecoin_share=8.0),
            breadth(72.0),
        )
        self.assertEqual(verdict.regime, "Risk-On")
        self.assertEqual(verdict.confidence, "high")

    def test_three_of_four_medium(self) -> None:
        verdict = classify(
            metrics(btc_dominance=58.0, mcap_change=-3.5, stablecoin_share=17.0),
            breadth(50.0),
        )
        self.assertEqual(verdict.regime, "Risk-Off")
        self.assertEqual(verdict.confidence, "medium")

    def test_two_two_split_low(self) -> None:
        verdict = classify(
            metrics(btc_dominance=55.3, mcap_change=0.1, stablecoin_share=15.4),
            breadth(46.0),
        )
        self.assertEqual(verdict.regime, "Risk-Off")
        self.assertEqual(verdict.confidence, "low")

    def test_directional_tie_resolves_neutral(self) -> None:
        # 2 risk-on (dominance, momentum) vs 2 risk-off (stablecoin, breadth)
        verdict = classify(
            metrics(btc_dominance=45.0, mcap_change=3.5, stablecoin_share=17.0),
            breadth(30.0),
        )
        self.assertEqual(verdict.regime, "Neutral")
        self.assertEqual(verdict.confidence, "low")

    def test_all_neutral(self) -> None:
        verdict = classify(metrics(), breadth())
        self.assertEqual(verdict.regime, "Neutral")
        self.assertEqual(verdict.confidence, "high")

    def test_band_edges_are_neutral(self) -> None:
        # Exactly on an edge is neutral, not directional (strict inequalities).
        verdict = classify(
            metrics(btc_dominance=55.0, mcap_change=2.0, stablecoin_share=15.0),
            breadth(60.0),
        )
        self.assertTrue(all(v.vote == "neutral" for v in verdict.votes))

    def test_verdict_dict_shape(self) -> None:
        verdict = classify(metrics(), breadth()).to_dict()
        self.assertEqual(
            set(verdict), {"regime", "confidence", "votes", "summary"}
        )
        self.assertEqual(len(verdict["votes"]), 4)
        for vote in verdict["votes"]:
            self.assertEqual(
                set(vote), {"signal", "value", "unit", "vote", "reading"}
            )


if __name__ == "__main__":
    unittest.main()
