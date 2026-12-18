"""Daily Cortensor Portal health probe: the same short request to every Portal model.

One probe a day per model (four requests), so the status page can show how each Portal model
answers over the week: latency, success or timeout, and whether the answer kept the numbers it
was given. The prompt is fixed so day-to-day results are comparable.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from night_shift.config import NightShiftConfig
from night_shift.observability import capture_handled, capture_problem

PROBE_MODELS = ("gemma4", "oss-20b", "oss-120b", "qwen")
PROBE_TIMEOUT_SECONDS = 150.0
# Reasoning models spend completion tokens on reasoning first: on 9 Dec 2026 oss-20b and gemma4
# stopped at 300 with finish_reason "length" and no answer, while the same request answered
# minutes later with 163 tokens. The probe measures whether a model answers, not the budget.
PROBE_MAX_TOKENS = 1000
PROBE_FILE = "portal-probes.jsonl"

# Fixed facts; an answer is grounded when it repeats all three numbers unchanged.
PROBE_FACTS = {"active_nodes": "61", "block_time_s": "2.1", "transactions_today": "1234"}
PROBE_PROMPT = (
    "You are a network monitor. In one sentence, summarise these readings without changing any "
    f"number: active nodes {PROBE_FACTS['active_nodes']}, average block time "
    f"{PROBE_FACTS['block_time_s']} s, transactions today {PROBE_FACTS['transactions_today']}."
)


@dataclass(frozen=True)
class PortalProbeResult:
    at: str
    model: str
    ok: bool
    timed_out: bool
    latency_ms: float
    status_code: int | None
    grounded: bool
    answer_chars: int
    error: str | None = None
    finish_reason: str | None = None


def answer_is_grounded(text: str) -> bool:
    flat = text.replace(",", "")
    return all(value in flat for value in PROBE_FACTS.values())


def _answer(payload: Any) -> tuple[str, str | None]:
    try:
        choice = payload["choices"][0]
        return str(choice["message"]["content"] or ""), choice.get("finish_reason")
    except (KeyError, IndexError, TypeError, AttributeError):
        return "", None


def probe_model(
    config: NightShiftConfig,
    model: str,
    *,
    client: httpx.Client,
    clock: Any = time.perf_counter,
) -> PortalProbeResult:
    at = datetime.now(timezone.utc).isoformat()
    url = config.cortensor_base_url.rstrip("/") + "/chat/completions"
    body = {
        "model": model,
        "messages": [{"role": "user", "content": PROBE_PROMPT}],
        "max_tokens": PROBE_MAX_TOKENS,
    }
    headers = {"Authorization": f"Bearer {config.cortensor_api_key}"}
    t0 = clock()
    try:
        resp = client.post(url, json=body, headers=headers, timeout=PROBE_TIMEOUT_SECONDS)
    except httpx.TimeoutException:
        # A slow model is the measurement, not a fault in Night Shift.
        return PortalProbeResult(at, model, False, True, round((clock() - t0) * 1000.0, 2), None, False, 0, "timeout")
    except httpx.HTTPError as exc:
        capture_handled(exc, "portal_probe.py:network")
        return PortalProbeResult(
            at, model, False, False, round((clock() - t0) * 1000.0, 2), None, False, 0, f"{type(exc).__name__}"
        )
    latency_ms = round((clock() - t0) * 1000.0, 2)
    if resp.status_code != 200:
        if resp.status_code in (401, 403):
            capture_problem(f"Portal probe refused the key (HTTP {resp.status_code}) for {model}", "portal_probe.py:auth")
        return PortalProbeResult(at, model, False, False, latency_ms, resp.status_code, False, 0, f"HTTP {resp.status_code}")
    try:
        text, finish = _answer(resp.json())
    except ValueError as exc:
        capture_handled(exc, "portal_probe.py:json")
        text, finish = "", None
    if not text.strip():
        return PortalProbeResult(at, model, False, False, latency_ms, 200, False, 0, "empty answer", finish)
    return PortalProbeResult(
        at, model, True, False, latency_ms, 200, answer_is_grounded(text), len(text), None, finish
    )


def run_portal_probe(
    config: NightShiftConfig,
    *,
    models: tuple[str, ...] = PROBE_MODELS,
    client: httpx.Client | None = None,
) -> list[PortalProbeResult]:
    """Probe every model once and append the results to runs/portal-probes.jsonl."""
    if not config.cortensor_api_key.strip():
        return []
    own = client is None
    http = client or httpx.Client()
    try:
        results = [probe_model(config, model, client=http) for model in models]
    finally:
        if own:
            http.close()
    config.runs_dir.mkdir(parents=True, exist_ok=True)
    with (config.runs_dir / PROBE_FILE).open("a", encoding="utf-8") as fh:
        for res in results:
            fh.write(json.dumps(asdict(res), ensure_ascii=True) + "\n")
    return results


def load_probe_history(runs_dir: Path, *, days: int = 7) -> dict[str, Any]:
    """Per day and model, the latest probe of the last `days` days (oldest day first)."""
    path = runs_dir / PROBE_FILE
    by_day: dict[str, dict[str, dict[str, Any]]] = {}
    sent_per_day: dict[str, int] = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except ValueError as exc:
                capture_handled(exc, "portal_probe.py:history")
                continue
            day = str(rec.get("at") or "")[:10]
            model = str(rec.get("model") or "")
            if day and model:
                by_day.setdefault(day, {})[model] = rec
                sent_per_day[day] = sent_per_day.get(day, 0) + 1
    kept = sorted(by_day)[-days:]
    return {
        "models": list(PROBE_MODELS),
        "days": [{"date": day, "results": by_day[day]} for day in kept],
        "prompt": PROBE_PROMPT,
        "requests_sent": sum(sent_per_day[day] for day in kept),
    }
