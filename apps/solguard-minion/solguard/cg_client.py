from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx


class CoinGeckoClient:
    BASE_URL = "https://pro-api.coingecko.com/api/v3"

    def __init__(
        self,
        api_key: str | None = None,
        cache_path: str = "cache.sqlite",
        max_rpm: int | None = None,
        timeout: float = 20.0,
    ) -> None:
        self.api_key = api_key or os.getenv("COINGECKO_API_KEY", "").strip()
        self.max_rpm = max_rpm or int(os.getenv("CG_MAX_RPM", "25"))
        self.cache_path = Path(cache_path)
        self._req_times: deque[float] = deque()
        self.stats = {"live_calls": 0, "cache_hits": 0, "errors": 0}

        self._init_cache()
        self._http = httpx.Client(
            base_url=self.BASE_URL,
            timeout=timeout,
            headers={
                "accept": "application/json",
                "x-cg-pro-api-key": self.api_key,
            },
        )

    def _init_cache(self) -> None:
        with sqlite3.connect(self.cache_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS http_cache (
                    cache_key TEXT PRIMARY KEY,
                    endpoint TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    fetched_at REAL NOT NULL,
                    fetched_at_iso TEXT NOT NULL
                )
                """
            )
            conn.commit()

    @staticmethod
    def _make_key(endpoint: str, params: dict[str, Any] | None) -> str:
        raw = json.dumps({"e": endpoint, "p": params or {}}, sort_keys=True)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _throttle(self) -> None:
        now = time.monotonic()
        while self._req_times and now - self._req_times[0] >= 60.0:
            self._req_times.popleft()
        if len(self._req_times) >= self.max_rpm:
            sleep_for = 60.0 - (now - self._req_times[0]) + 0.05
            if sleep_for > 0:
                time.sleep(sleep_for)
        self._req_times.append(time.monotonic())

    def get(
        self,
        endpoint: str,
        params: dict[str, Any] | None = None,
        ttl_seconds: int = 300,
    ) -> dict[str, Any]:
        cache_key = self._make_key(endpoint, params)
        now = time.time()

        with sqlite3.connect(self.cache_path) as conn:
            row = conn.execute(
                "SELECT payload, fetched_at, fetched_at_iso FROM http_cache WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
            if row and (now - row[1]) < ttl_seconds:
                self.stats["cache_hits"] += 1
                return {
                    "ok": True,
                    "status": 200,
                    "data": json.loads(row[0]),
                    "cached": True,
                    "endpoint": endpoint,
                    "fetched_at": row[2],
                    "error": None,
                }

        if not self.api_key:
            self.stats["errors"] += 1
            return {
                "ok": False,
                "status": 0,
                "data": None,
                "cached": False,
                "endpoint": endpoint,
                "fetched_at": datetime.now(timezone.utc).isoformat(),
                "error": "COINGECKO_API_KEY is missing",
            }

        self._throttle()
        fetched_at_iso = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        try:
            resp = self._http.get(endpoint, params=params)
            self.stats["live_calls"] += 1
            if resp.status_code == 200:
                payload = resp.json()
                with sqlite3.connect(self.cache_path) as conn:
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO http_cache
                        (cache_key, endpoint, payload, fetched_at, fetched_at_iso)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (cache_key, endpoint, json.dumps(payload), time.time(), fetched_at_iso),
                    )
                    conn.commit()
                return {
                    "ok": True,
                    "status": 200,
                    "data": payload,
                    "cached": False,
                    "endpoint": endpoint,
                    "fetched_at": fetched_at_iso,
                    "error": None,
                }

            self.stats["errors"] += 1
            return {
                "ok": False,
                "status": resp.status_code,
                "data": None,
                "cached": False,
                "endpoint": endpoint,
                "fetched_at": fetched_at_iso,
                "error": f"HTTP {resp.status_code}: {resp.text[:200]}",
            }
        except httpx.HTTPError as exc:
            self.stats["errors"] += 1
            return {
                "ok": False,
                "status": 0,
                "data": None,
                "cached": False,
                "endpoint": endpoint,
                "fetched_at": fetched_at_iso,
                "error": str(exc),
            }

    def close(self) -> None:
        self._http.close()
