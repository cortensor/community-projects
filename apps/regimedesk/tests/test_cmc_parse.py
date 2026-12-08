"""CoinMarketCap client tests against captured live fixtures (no network)."""

from __future__ import annotations

import io
import json
import unittest
import urllib.error
from pathlib import Path

from regimedesk import cmc

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class FakeResponse(io.BytesIO):
    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


def opener_returning(payloads: list[dict]):
    """Opener that serves payloads in order; records call count."""
    calls = {"count": 0}

    def opener(request: object, timeout: float = 0) -> FakeResponse:
        index = min(calls["count"], len(payloads) - 1)
        calls["count"] += 1
        return FakeResponse(json.dumps(payloads[index]).encode("utf-8"))

    return opener, calls


class TestParseGlobalMetrics(unittest.TestCase):
    def test_fixture_parses(self) -> None:
        metrics = cmc.parse_global_metrics(load_fixture("global_metrics.json"))
        self.assertGreater(metrics.btc_dominance, 40.0)
        self.assertLess(metrics.btc_dominance, 70.0)
        self.assertGreater(metrics.total_market_cap_usd, 1e11)
        self.assertGreater(metrics.stablecoin_share_pct, 0.0)
        as_dict = metrics.to_dict()
        for key in (
            "btc_dominance_pct",
            "total_market_cap_usd",
            "market_cap_change_24h_pct",
            "stablecoin_share_pct",
        ):
            self.assertIn(key, as_dict)

    def test_bad_shape_raises(self) -> None:
        with self.assertRaises(cmc.CMCError):
            cmc.parse_global_metrics({"data": {}})


class TestParseListings(unittest.TestCase):
    def test_fixture_parses_v3_list_quote(self) -> None:
        listings = cmc.parse_listings(load_fixture("listings_top100.json"))
        self.assertEqual(len(listings), 100)
        first = listings[0]
        self.assertTrue(first.symbol)
        self.assertGreater(first.price_usd, 0.0)

    def test_dict_quote_shape_also_parses(self) -> None:
        payload = {
            "data": [
                {
                    "cmc_rank": 1,
                    "symbol": "BTC",
                    "name": "Bitcoin",
                    "quote": {
                        "USD": {
                            "price": 100000.0,
                            "percent_change_24h": 1.5,
                            "percent_change_7d": -2.0,
                            "volume_24h": 1e9,
                            "market_cap": 2e12,
                        }
                    },
                }
            ]
        }
        listings = cmc.parse_listings(payload)
        self.assertEqual(len(listings), 1)
        self.assertEqual(listings[0].percent_change_24h, 1.5)


class TestFetchJson(unittest.TestCase):
    def test_string_error_code_zero_is_success(self) -> None:
        # Regression: the listings endpoint returns error_code as "0" (str)
        # while global-metrics returns 0 (int). Both must mean success.
        payload = load_fixture("listings_top100.json")
        self.assertEqual(payload["status"]["error_code"], "0")
        opener, _ = opener_returning([payload])
        result = cmc.fetch_json("/v3/test", opener=opener, sleep=lambda s: None)
        self.assertEqual(result["status"]["error_code"], "0")

    def test_rate_limit_retries_then_succeeds(self) -> None:
        limited = {
            "status": {"error_code": 1008, "error_message": "rate limit exceeded"},
            "data": None,
        }
        ok = {"status": {"error_code": 0, "error_message": None}, "data": {"x": 1}}
        opener, calls = opener_returning([limited, ok])
        sleeps: list[float] = []
        result = cmc.fetch_json("/v1/test", opener=opener, sleep=sleeps.append)
        self.assertEqual(result["data"], {"x": 1})
        self.assertEqual(calls["count"], 2)
        self.assertEqual(sleeps, [15.0])

    def test_http_429_retries(self) -> None:
        ok = {"status": {"error_code": 0}, "data": {}}
        calls = {"count": 0}

        def opener(request: object, timeout: float = 0) -> FakeResponse:
            calls["count"] += 1
            if calls["count"] == 1:
                raise urllib.error.HTTPError(
                    "https://example.invalid", 429, "Too Many Requests", None, None
                )
            return FakeResponse(json.dumps(ok).encode("utf-8"))

        result = cmc.fetch_json("/v1/test", opener=opener, sleep=lambda s: None)
        self.assertEqual(calls["count"], 2)
        self.assertIn("data", result)

    def test_rate_limit_exhaustion_raises(self) -> None:
        limited = {"status": {"error_code": 1010, "error_message": "rate limit"}}
        opener, _ = opener_returning([limited])
        with self.assertRaises(cmc.CMCError):
            cmc.fetch_json(
                "/v1/test", opener=opener, sleep=lambda s: None, max_attempts=2
            )

    def test_api_error_raises_without_retry(self) -> None:
        bad = {"status": {"error_code": 400, "error_message": "invalid parameter"}}
        opener, calls = opener_returning([bad])
        with self.assertRaises(cmc.CMCError):
            cmc.fetch_json("/v1/test", opener=opener, sleep=lambda s: None)
        self.assertEqual(calls["count"], 1)

    def test_listings_limit_validated(self) -> None:
        with self.assertRaises(cmc.CMCError):
            cmc.fetch_listings(limit=0)


if __name__ == "__main__":
    unittest.main()
