"""Andal gateway: an OpenAI-compatible reliability proxy for open models.

OpenMinion (or any OpenAI-compatible client) points at this gateway. The
gateway forwards to Cortensor Portal / OpenRouter / any upstream, then:

* retries transient upstream failures (429, 5xx, timeouts, empty bodies),
* escalates ``max_tokens`` when an answer comes back empty and truncated,
* repairs tool calls and JSON content (see ``repairs.py``),
* writes one JSONL ledger line per request so every claim is measurable.

A model alias prefixed with ``raw/`` gets the same forwarding and logging but
no retries, escalation or repairs. That is the baseline the bench compares
against, so both arms share identical transport and accounting.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import random
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx

from . import repairs as R

MAX_TOKENS_ESCALATED = "max_tokens_escalated"
MAX_BODY_BYTES = 32 * 1024 * 1024  # an agent turn with long history; anything bigger is refused
REFUSAL_DRAIN_BYTES = 64 * 1024  # a refused request is drained up to this, else the connection is closed
BODY_DEADLINE_SECONDS = 60  # the whole request body must arrive within this
CLIENT_SOCKET_TIMEOUT = 60  # seconds a client may stall mid-request before the gateway drops it
PROFILE_KEYS = ("max_retries", "max_tokens_floor", "max_tokens_ceiling", "hedge_after_seconds", "consensus_samples",
                "strict")
QUOTA_GUARD = "andal_quota_guard"
TRANSIENT_STATUS = {408, 409, 425, 429, 500, 502, 503, 504, 520, 522, 524}
# Upstreams that validate tool calls server-side (Groq behind OpenRouter, for
# example) reject a sampled call with HTTP 400. Resampling usually succeeds.
TOOL_VALIDATION_MARKERS = ("tool call validation failed", "tool_use_failed",
                           "failed to call a function", "failed_generation")


def retry_reason(status: int, body: dict | None, text: str) -> str:
    """Why a failed upstream call is worth retrying, or "" if it is not."""
    if status == 599:
        return "network"
    if "model_tool_contract_violation" in text:  # Cortensor Portal validates tool args, then 502s
        return "upstream_tool_contract"
    if status in TRANSIENT_STATUS:
        return f"http_{status}"
    if status == 402 and "in-flight" in text.lower():
        # OpenRouter reserves credit for requests still running and 402s the rest, with
        # "retry after in-flight requests settle". Measured: 200s arrive between these 402s.
        # A plain out-of-credit 402 stays final.
        return "payment_402_inflight"
    if status == 400 and any(m in text.lower() for m in TOOL_VALIDATION_MARKERS):
        return "upstream_tool_validation_400"
    if status == 200 and not (isinstance(body, dict) and body.get("choices")):
        return "malformed_200"
    return ""

DEFAULT_CONFIG: dict[str, Any] = {
    "listen": "127.0.0.1:8787",
    "gateway_key": "",  # set (or ANDAL_GATEWAY_KEY) to require "Authorization: Bearer <key>"
    "ledger": "runs/ledger.jsonl",
    "trace_dir": "",  # set (or ANDAL_TRACE_DIR) to keep full request/response bodies
    "timeout_seconds": 300,  # Portal cold starts measured at ~160 s
    "max_retries": 2,
    # chaos: share of upstream attempts replaced by a fault Portal really produced (see CHAOS_FAULTS),
    # to test an agent before the provider has a bad night. 0 = off. Seeded, so a run can be repeated.
    "chaos": 0.0,
    "chaos_seed": 0,
    # chaos_slow: share of attempts that still go out but only after chaos_slow_seconds, the cold start
    # Portal showed (~160 s). Errors test retries and failover; this tests hedging and the agent's timeouts.
    "chaos_slow": 0.0,
    "chaos_slow_seconds": 20,
    "max_tokens_floor": 0,
    "max_tokens_ceiling": 8192,
    # failover: a model's "fallbacks" are tried when its upstream fails (network, 5xx, 429).
    # hedging: after this many seconds without an answer, also ask the first fallback and
    # take whichever usable answer arrives first ("The Tail at Scale"). 0 = off.
    "hedge_after_seconds": 0,
    "retry_sleep": True,
    # circuit breaker: after this many upstream failures in a row (network, 5xx, 429) a model
    # is moved to the back of every fallback chain for cooldown_seconds. 0 = off.
    "breaker_failures": 2,
    "cooldown_seconds": 60,  # doubles on each consecutive trip (60, 120, 240 ...), capped at 600
    # retry budget (Envoy-style): transport retries (5xx, 429, network) may not exceed
    # retry_budget x requests in the last minute (but at least retry_budget_min). During a
    # router saturation, retries only add load; the budget stops the storm.
    "retry_budget": 1.0,
    "retry_budget_min": 3,
    # load-aware hedging: no backup request while capacity errors are this share of recent answers
    "hedge_suppress_capacity_share": 0.5,
    # forced tool calls (classifier, closure judge): sample this many times and deliver the
    # majority call. Costs N times the tokens, so off by default. 0/1 = off.
    "consensus_samples": 0,
    # strict: lossless repairs only. Never reinterpret what the model said (null -> omitted,
    # dropped keys, task_update rewrites); resample instead and let OpenMinion validate.
    "strict": False,
    "upstreams": {
        "openrouter": {"base_url": "https://openrouter.ai/api/v1", "api_key_env": "OPENROUTER_API_KEY"},
        "hf": {"base_url": "https://router.huggingface.co/v1", "api_key_env": "HF_TOKEN",
               "api_key_file": "~/.cache/huggingface/token"},  # written by `hf auth login`
        # quota guard: the free plan allows 200k tokens per rolling 2 h, failed calls included.
        # The gateway refuses locally before the account is exhausted mid-run.
        "portal": {"base_url": "https://api.cortensor.app/v1", "api_key_env": "CORTENSOR_API_KEY",
                   "quota_tokens": 190000, "quota_window_seconds": 7200},
        # control arm: a frontier model on the same tasks (not a Cortensor model)
        "claude": {"kind": "anthropic", "base_url": "", "api_key_env": "ANTHROPIC_API_KEY"},
    },
    # Aliases named after the Cortensor Portal models; the default route uses the
    # same open-weight models on OpenRouter so the bench runs without a Portal key.
    "models": {
        "gpt-oss-20b": {"upstream": "openrouter", "model": "openai/gpt-oss-20b"},
        "gpt-oss-120b": {"upstream": "openrouter", "model": "openai/gpt-oss-120b"},
        "gemma4": {"upstream": "openrouter", "model": "google/gemma-4-26b-a4b-it"},
        "qwen3.5-9b": {"upstream": "openrouter", "model": "qwen/qwen3.5-9b"},
        # same models on Hugging Face Inference Providers, pinned to one serving stack
        "hf/gpt-oss-20b": {"upstream": "hf", "model": "openai/gpt-oss-20b:deepinfra"},
        "hf/gpt-oss-120b": {"upstream": "hf", "model": "openai/gpt-oss-120b:deepinfra"},
        "hf/gemma4": {"upstream": "hf", "model": "google/gemma-4-26B-A4B-it:deepinfra"},
        "hf/qwen3.5-9b": {"upstream": "hf", "model": "Qwen/Qwen3.5-9B:deepinfra"},
        "portal/oss-20b": {"upstream": "portal", "model": "oss-20b", "fallbacks": ["portal/qwen", "portal/gemma4"]},
        "portal/gemma4": {"upstream": "portal", "model": "gemma4", "fallbacks": ["portal/oss-20b", "portal/qwen"]},
        "portal/qwen": {"upstream": "portal", "model": "qwen", "fallbacks": ["portal/oss-20b", "portal/gemma4"]},
        "claude-haiku": {"upstream": "claude", "model": "claude-haiku-5-5"},
    },
}


def prune_models(cfg: dict) -> None:
    """Drop models that are not objects or name an upstream that is not configured, and fallbacks to them."""
    cfg["models"] = {a: m for a, m in cfg["models"].items()
                     if isinstance(m, dict) and m.get("upstream") in cfg["upstreams"]}
    for m in cfg["models"].values():
        if "fallbacks" in m:
            m["fallbacks"] = [f for f in m["fallbacks"] if f in cfg["models"]]


def load_config(path: str | None) -> dict:
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    if path and Path(path).exists():
        # utf-8-sig: tolerate a BOM written by Windows PowerShell 5 (OpenMinion #1055)
        user = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        for key, value in user.items():
            if isinstance(value, dict) and isinstance(cfg.get(key), dict):
                cfg[key].update(value)
                for name in [n for n, v in value.items() if v is None]:  # "openrouter": null removes a default
                    del cfg[key][name]
            else:
                cfg[key] = value
    if not cfg["upstreams"]:
        raise SystemExit(f"{path}: every upstream was removed; keep at least one")
    prune_models(cfg)
    cfg["gateway_key"] = os.environ.get("ANDAL_GATEWAY_KEY", cfg.get("gateway_key", ""))
    return cfg


@dataclass
class Route:
    alias: str
    raw: bool
    base_url: str
    api_key: str
    model: str
    kind: str = "openai"  # openai-compatible HTTP, or "anthropic" (Messages API via the SDK)


@dataclass
class Outcome:
    status: int
    body: dict | None
    text: str
    attempts: int = 0
    repairs: list[str] = field(default_factory=list)
    would_repair: list[str] = field(default_factory=list)
    error: str = ""
    served_by: str = ""
    trail: list[dict] = field(default_factory=list)  # every upstream attempt, in completion order


CHAOS_FAULTS = [  # (status, body, text): shapes recorded on Cortensor Portal, 2026-12-17/18
    (503, {"error": {"message": "router_capacity_full (andal chaos)"}}, "router_capacity_full (andal chaos)"),
    (502, {"error": {"message": "model_tool_contract_violation (andal chaos)"}},
     "model_tool_contract_violation (andal chaos)"),
    (599, None, "ReadTimeout: andal chaos"),
]


class Gateway:
    def __init__(self, config: dict, transport: httpx.BaseTransport | None = None):
        self.config = config
        self.client = httpx.Client(timeout=config["timeout_seconds"], transport=transport)
        self._lock = threading.Lock()
        ledger = Path(config["ledger"])
        ledger.parent.mkdir(parents=True, exist_ok=True)
        self.ledger_path = ledger
        self._last_hash = _last_ledger_hash(ledger)
        self.replay_hedges: list[str] | None = None  # set by replay: recorded hedge winners
        self.replay_cooled: set[str] | None = None  # set by replay: models the breaker had skipped
        self._fails: dict[str, int] = {}
        self._cool_until: dict[str, float] = {}
        self._trips: dict[str, int] = {}
        self._window: deque = deque()  # (monotonic time, kind): "req" | "retry" | "cap" | "ok"
        self.replay_budget: int | None = None  # replay: transport retries the live call was allowed
        self._shared_at, self._shared = 0.0, {}
        self._quota = {u["base_url"].rstrip("/"): (u["quota_tokens"], u.get("quota_window_seconds", 7200))
                       for u in config["upstreams"].values() if u.get("quota_tokens")}
        self._usage: dict[str, deque] = {base: deque() for base in self._quota}
        self._chaos = random.Random(config.get("chaos_seed", 0))
        self._seed_usage(ledger)

    # ---- circuit breaker and quota ------------------------------------
    def cooling(self, alias: str) -> bool:
        if self.replay_cooled is not None:
            return alias in self.replay_cooled
        return self._cool_until.get(alias, 0) > time.monotonic()

    def _breaker(self, alias: str, status: int, text: str) -> None:
        limit = self.config.get("breaker_failures", 0)
        if not limit or self.replay_cooled is not None:
            return
        reason = retry_reason(status, None, text) if status != 200 else ""
        with self._lock:
            if status == 200 or reason in ("", "upstream_tool_contract", "upstream_tool_validation_400"):
                self._fails[alias] = 0  # the model answered; content problems are not outages
                self._trips[alias] = 0
                return
            self._fails[alias] = self._fails.get(alias, 0) + 1
            if self._fails[alias] >= limit:
                self._fails[alias] = 0
                self._trips[alias] = self._trips.get(alias, 0) + 1
                cool = min(600, self.config.get("cooldown_seconds", 60) * 2 ** (self._trips[alias] - 1))
                self._cool_until[alias] = time.monotonic() + cool

    # ---- retry budget and load-aware hedging --------------------------
    def _note(self, kind: str) -> None:
        now = time.monotonic()
        with self._lock:
            self._window.append((now, kind))
            while self._window and now - self._window[0][0] > 60:
                self._window.popleft()

    def _count(self, kind: str) -> int:
        with self._lock:
            return sum(k == kind for _, k in self._window)

    def retry_allowed(self, transport_retries_so_far: int) -> bool:
        if self.replay_budget is not None:
            return transport_retries_so_far < self.replay_budget
        ratio = self.config.get("retry_budget")
        if not ratio:
            return True
        return self._count("retry") < max(self.config.get("retry_budget_min", 3), ratio * self._count("req"))

    def saturated(self) -> bool:
        share = self.config.get("hedge_suppress_capacity_share")
        answers = self._count("cap") + self._count("ok")
        return bool(share) and answers >= 4 and self._count("cap") / answers >= share

    def _seed_usage(self, ledger: Path) -> None:
        """Count tokens already spent in the window, so a restarted gateway still knows."""
        if not self._quota or not ledger.exists():
            return
        now = time.time()
        for raw in ledger.read_text(encoding="utf-8").splitlines():
            try:
                line = json.loads(raw)
            except ValueError:
                continue
            base = line.get("upstream")
            if base in self._quota and now - line.get("t", 0) < self._quota[base][1]:
                tokens = (line.get("prompt_tokens") or 0) + (line.get("completion_tokens") or 0)
                self._usage[base].append((line["t"], tokens))

    def _spend(self, base: str, payload: dict, body) -> None:
        if base not in self._usage:
            return
        usage = (body or {}).get("usage") or {} if isinstance(body, dict) else {}
        tokens = usage.get("total_tokens") or (usage.get("prompt_tokens") or 0) + (usage.get("completion_tokens") or 0)
        if not tokens:  # failed calls still count on Portal: estimate the prompt (~4 chars/token)
            tokens = len(json.dumps(payload.get("messages") or [])) // 4
        with self._lock:
            self._usage[base].append((time.time(), tokens))

    def _shared_usage(self, base: str, window: float) -> int:
        """Tokens other gateways spent on the same upstream (their ledgers sit next to ours).

        One account, several gateways: each must see the whole spend. Re-read at most once a minute."""
        now = time.time()
        if now - self._shared_at > 60:
            spent: dict[str, list] = {}
            for path in self.ledger_path.parent.glob("ledger*.jsonl"):
                if path.resolve() == self.ledger_path.resolve():
                    continue
                try:
                    lines = path.read_text(encoding="utf-8").splitlines()
                except OSError:
                    continue
                for raw in lines[-2000:]:
                    try:
                        line = json.loads(raw)
                    except ValueError:
                        continue
                    if line.get("upstream") in self._quota:
                        tokens = (line.get("prompt_tokens") or 0) + (line.get("completion_tokens") or 0)
                        spent.setdefault(line["upstream"], []).append((line.get("t", 0), tokens))
            self._shared, self._shared_at = spent, now
        return sum(t for ts, t in self._shared.get(base, []) if now - ts < window)

    def quota_left(self, base: str) -> int | None:
        if base not in self._quota:
            return None
        limit, window = self._quota[base]
        others = self._shared_usage(base, window)
        with self._lock:
            q = self._usage[base]
            while q and time.time() - q[0][0] >= window:
                q.popleft()
            return limit - sum(t for _, t in q) - others

    # ---- routing -------------------------------------------------------
    def unknown_model(self, alias: str) -> str:
        """Why this model name is refused, or "". An unknown name goes to the first upstream unchanged
        (an OpenRouter id like ``openai/gpt-oss-20b``), except one that starts with the name of another
        upstream: ``portal/os-20b`` is a typo, and sending it to a different provider would hand the prompt
        to a service the caller did not pick."""
        name = alias[4:] if alias.startswith("raw/") else alias
        head = name.split("/", 1)[0]
        if name in self.config["models"] or "/" not in name or head not in self.config["upstreams"]:
            return ""
        if head == next(iter(self.config["upstreams"])):
            return ""
        return f"unknown model {alias!r}: not an alias of upstream {head!r} (GET /v1/models lists them)"

    def resolve(self, alias: str) -> Route:
        raw = alias.startswith("raw/")
        name = alias[4:] if raw else alias
        spec = self.config["models"].get(name)
        if spec is None:  # unknown alias: pass the model id unchanged to the first upstream (see unknown_model)
            spec = {"upstream": next(iter(self.config["upstreams"])), "model": name}
        up = self.config["upstreams"][spec["upstream"]]
        key = os.environ.get(up.get("api_key_env", ""), up.get("api_key", ""))
        if not key and up.get("api_key_file"):
            f = Path(up["api_key_file"]).expanduser()
            key = f.read_text(encoding="utf-8").strip() if f.exists() else ""
        # a trailing CR/LF (Windows .env files) made httpx reject the header and print the key in the
        # error, which went to the client and the ledger; strip it here and redact keys in _post
        key = key.strip().lstrip("\ufeff").strip()  # PowerShell 5 writes key files with a BOM
        return Route(alias, raw, up["base_url"].rstrip("/"), key, spec["model"], up.get("kind", "openai"))

    # ---- upstream ------------------------------------------------------
    def _post(self, route: Route, payload: dict) -> tuple[int, dict | None, str]:
        if self.config.get("chaos"):
            with self._lock:
                fault = self._chaos.random() < self.config["chaos"] and self._chaos.choice(CHAOS_FAULTS)
            if fault:
                return fault
        if self.config.get("chaos_slow"):
            with self._lock:
                slow = self._chaos.random() < self.config["chaos_slow"]
            if slow:
                time.sleep(self.config.get("chaos_slow_seconds", 20))
        if route.api_key and not (route.api_key.isascii() and route.api_key.isprintable()):
            # refused before httpx sees it: httpx would raise outside HTTPError, or quote the key in its error
            return 599, None, (f"the API key for {route.alias} has characters an HTTP header cannot carry "
                               "(a line break or a byte-order mark?): check how the key was saved")
        if route.kind == "anthropic":
            from . import claude
            status, body, text = claude.post(payload, route.model, route.alias, route.api_key,
                                             self.config["timeout_seconds"])
            return status, body, _redact(text, route.api_key)
        headers = {"Content-Type": "application/json"}
        if route.api_key:
            headers["Authorization"] = f"Bearer {route.api_key}"
        try:
            r = self.client.post(f"{route.base_url}/chat/completions", json=payload, headers=headers)
        except httpx.HTTPError as exc:
            return 599, None, _redact(f"{type(exc).__name__}: {exc}", route.api_key)
        try:
            body = r.json()
        except ValueError:
            body = None
        # an upstream that echoes the key back (8+ characters: shorter strings occur in ordinary text, and
        # no provider issues keys that short)
        if len(route.api_key) >= 8 and any(f in r.text for f in _secret_forms(route.api_key)):
            return r.status_code, None, _redact(r.text, route.api_key)
        return r.status_code, body, r.text

    def candidates(self, route: Route) -> list[Route]:
        """The primary route, then its fallbacks (andal arm only; raw never fails over)."""
        if route.raw:
            return [route]
        spec = self.config["models"].get(route.alias) or {}
        return [route] + [self.resolve(a) for a in spec.get("fallbacks", []) if not a.startswith("raw/")]

    def _attempt(self, route: Route, payload: dict, out: Outcome, hedge: str = "") -> tuple[int, dict | None, str]:
        started = time.monotonic()
        status, body, text = self._post(route, dict(payload, model=route.model))
        self._breaker(route.alias, status, text)
        self._spend(route.base_url, payload, body)
        if status == 200:
            self._note("ok")
        elif status in (429, 503) or "capacity" in text:
            self._note("cap")
        entry = {"alias": route.alias, "upstream": route.base_url, "model": route.model, "status": status,
                 "ms": round((time.monotonic() - started) * 1000), "body": body, "text": text[:4000]}
        if hedge:
            entry["hedge"] = hedge
        with self._lock:
            out.trail.append(entry)
        return status, body, text

    def _hedged(self, primary: Route, backup: Route, payload: dict, out: Outcome, after: float = 0):
        """Ask the primary; if it is still silent after hedge_after_seconds, ask the backup too.

        The first usable answer wins. Returns ((status, body, text), route)."""
        good = lambda r: r[0] == 200 and isinstance(r[1], dict) and bool(r[1].get("choices"))
        if self.replay_hedges is not None:  # replay: same calls, recorded outcome
            # "" = the backup never started; "*" = it started and neither won; else the winner's alias
            winner = self.replay_hedges.pop(0) if self.replay_hedges else ""
            first = self._attempt(primary, payload, out, "primary")
            if not winner:
                return first, primary
            second = self._attempt(backup, payload, out, "backup")
            return (second, backup) if winner == backup.alias else (first, primary)
        results: dict[str, tuple] = {}
        settled = threading.Event()

        def run(route: Route, tag: str):
            results[tag] = self._attempt(route, payload, out, tag)
            if good(results[tag]) or len(results) == 2 or (tag == "primary" and "backup" not in started):
                settled.set()

        started: set[str] = {"primary"}
        threading.Thread(target=run, args=(primary, "primary"), daemon=True).start()
        if not settled.wait(after):
            started.add("backup")
            threading.Thread(target=run, args=(backup, "backup"), daemon=True).start()
            settled.wait()
        for tag, route in (("primary", primary), ("backup", backup)):
            if tag in results and good(results[tag]):
                self._mark_winner(out, route.alias)
                return results[tag], route
        if "primary" not in results:  # backup failed first; still wait for the primary
            while "primary" not in results:
                time.sleep(0.05)
        return results["primary"], primary

    @staticmethod
    def _mark_winner(out: Outcome, alias: str) -> None:
        for entry in out.trail:
            if entry.get("hedge") and entry["alias"] == alias:
                entry["won"] = True

    def complete(self, request: dict) -> tuple[Outcome, Route]:
        """Forward one request; on the andal arm, repair, fail over and retry until usable.

        Each attempt is: call upstream -> classify failure -> repair content ->
        check the result is usable for the agent runtime. A dead upstream is
        swapped for the model's next fallback; a malformed answer is repaired or
        resampled on the same route. Retries are bounded and every reason is
        recorded. Retrying a completion has no side effects (tools run in the
        agent, not here), so it is always safe.
        """
        route = self.resolve(str(request.get("model", "")))
        opts = request.get("andal") if isinstance(request.get("andal"), dict) else {}
        payload = {k: v for k, v in request.items() if k not in ("stream", "stream_options", "andal")}
        # per-model profile (written by `andal doctor --apply`) overrides the global knobs
        spec = self.config["models"].get(route.alias) or {}
        cfg = {**self.config, **{k: spec[k] for k in PROFILE_KEYS if k in spec}}
        out = Outcome(status=0, body=None, text="")
        if not route.raw and cfg["max_tokens_floor"] and payload.get("max_tokens"):
            payload["max_tokens"] = max(payload["max_tokens"], cfg["max_tokens_floor"])
        cands = [route] if opts.get("pin") else self.candidates(route)  # pinned: this model or nothing
        if len(cands) > 1 and self.cooling(route.alias):
            # breaker open: models that just failed go to the back (still tried if all else fails)
            cands = sorted(cands, key=lambda c: self.cooling(c.alias))
            out.repairs.append(f"cooldown_skip:{route.alias}")
        left = self.quota_left(route.base_url)
        if left is not None and left <= 0:
            out.status, out.error = 429, f"{QUOTA_GUARD}: upstream token quota for this window is used up"
            out.text = json.dumps({"error": {"message": out.error, "code": QUOTA_GUARD}})
            return out, route
        current = cands[0]
        retries_left = 0 if route.raw else cfg["max_retries"] + len(cands) - 1
        hedge_after = cfg.get("hedge_after_seconds") or 0
        hedge = len(cands) > 1 and (hedge_after or self.replay_hedges is not None)
        if hedge and self.replay_hedges is None and self.saturated():
            hedge = False  # a backup request would only add load to a saturated router
            out.repairs.append("hedge_suppressed")
        if not route.raw:
            self._note("req")
        transport_retries = 0

        while True:
            out.attempts += 1
            if hedge and out.attempts == 1:
                (status, body, text), current = self._hedged(cands[0], cands[1], payload, out, hedge_after)
            else:
                status, body, text = self._attempt(current, payload, out)
            out.status, out.body, out.text, out.served_by = status, body, text, current.alias
            if not (status == 200 and isinstance(body, dict) and body.get("choices")):
                reason = retry_reason(status, body, text)
                if route.raw:
                    if reason:
                        out.would_repair.append(f"retry:{reason}")
                elif reason and retries_left > 0:
                    content = reason in ("upstream_tool_contract", "upstream_tool_validation_400")
                    if not content and not self.retry_allowed(transport_retries):
                        out.repairs.append("retry_budget_exhausted")
                        out.error = text[:500]
                        return out, route
                    retries_left -= 1
                    out.repairs.append(f"retry:{reason}")
                    if not content:
                        transport_retries += 1
                        self._note("retry")
                    if content:
                        emulated = R.emulate_forced_tool(payload)
                        if emulated is not None:
                            payload = emulated
                            out.repairs.append(R.FORCED_EMULATED)
                        else:
                            again = R.reask(payload, "upstream_tool_contract", _error_message(body, text), request)
                            if again is not None:
                                payload = again
                                out.repairs.append(R.REASK)
                    elif len(cands) > 1:  # the upstream itself failed: move to the next model
                        current = cands[(cands.index(current) + 1) % len(cands)]
                        out.repairs.append(f"failover:{current.alias}")
                    if cfg.get("retry_sleep", True):
                        time.sleep(min(8.0, 1.0 * out.attempts))
                    continue
                out.error = text[:500]
                return out, route

            if R.is_empty_truncation(body):
                current_max = int(payload.get("max_tokens") or 1024)
                if route.raw:
                    out.would_repair.append(MAX_TOKENS_ESCALATED)
                elif current_max < cfg["max_tokens_ceiling"] and retries_left > 0:
                    retries_left -= 1
                    payload["max_tokens"] = min(cfg["max_tokens_ceiling"], current_max * 2)
                    out.repairs.append(MAX_TOKENS_ESCALATED)
                    continue

            fixed, applied = R.repair_response(request, body, bool(cfg.get("strict")))
            ok, why = R.is_usable(request, fixed)
            if route.raw:
                out.would_repair += applied
                if not ok:
                    out.would_repair.append(f"retry:{why}")
                return out, route
            out.body = fixed
            out.repairs += applied
            if not ok and retries_left > 0:
                retries_left -= 1
                out.repairs.append(f"retry:{why}")
                again = R.reask(payload, why, "", request)
                if again is not None:
                    payload = again
                    out.repairs.append(R.REASK)
                continue
            if ok and (cfg.get("consensus_samples") or 0) > 1 and R.forced_function(request):
                self._consensus(request, payload, current, out, int(cfg["consensus_samples"]), bool(cfg.get("strict")))
            return out, route

    def _consensus(self, request: dict, payload: dict, route: Route, out: Outcome, n: int, strict: bool = False) -> None:
        """Sample the forced call n times in total; deliver the call most samples agree on."""
        votes: dict[str, list] = {}
        first = R.tool_vote_key(out.body)
        if first:
            votes[first] = [1, out.body]
        for _ in range(n - 1):
            status, body, _text = self._attempt(route, payload, out)
            if status != 200 or not isinstance(body, dict) or not body.get("choices"):
                continue
            fixed, _ = R.repair_response(request, body, strict)
            key = R.tool_vote_key(fixed) if R.is_usable(request, fixed)[0] else None
            if key:
                votes.setdefault(key, [0, fixed])[0] += 1
        if votes:
            top = max(votes.values(), key=lambda v: v[0])  # ties keep the earliest (dicts are ordered)
            out.body = top[1]
            out.repairs.append(f"consensus:{top[0]}/{sum(v[0] for v in votes.values())}")

    # ---- ledger --------------------------------------------------------
    def record(self, request: dict, out: Outcome, route: Route, started: float) -> None:
        body = out.body or {}
        choice = ((body.get("choices") or [{}])[0]) or {}
        msg = choice.get("message") or {}
        usage = body.get("usage") or {}
        line = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "t": round(time.time(), 3),
            "id": uuid.uuid4().hex[:12],
            "alias": route.alias,
            "arm": "raw" if route.raw else "andal",
            "upstream_model": route.model,
            "upstream": route.base_url,
            "status": out.status,
            "latency_ms": round((time.monotonic() - started) * 1000),
            "attempts": out.attempts,
            "repairs": out.repairs,
            "would_repair": out.would_repair,
            "finish_reason": choice.get("finish_reason"),
            "tools_offered": len(request.get("tools") or []),
            "tool_calls": [c.get("function", {}).get("name") for c in msg.get("tool_calls") or []],
            "content_chars": len(msg.get("content") or ""),
            "empty": R.is_empty(body) if body else True,
            "json_requested": R.wants_json(request),
            "max_tokens": request.get("max_tokens"),
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
            "error": out.error,
            "served_by": out.served_by,
            "trail": [[t["alias"], t["status"], t["ms"]] for t in out.trail],
            # what the upstream last said vs what the agent got: a repair is visible as two hashes
            "upstream_sha": content_sha(out.trail[-1]["body"]) if out.trail else None,
            "delivered_sha": content_sha(out.body),
        }
        with self._lock:
            line["prev"] = self._last_hash
            line["hash"] = _sha({k: v for k, v in line.items() if k != "hash"})
            self._last_hash = line["hash"]
            with self.ledger_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(line) + "\n")
        trace_dir = os.environ.get("ANDAL_TRACE_DIR") or self.config.get("trace_dir")
        if trace_dir:
            Path(trace_dir).mkdir(parents=True, exist_ok=True)
            trace = {"ledger": line, "request": request, "response": out.body, "raw_text": out.text[:4000],
                     "trail": out.trail, "gateway": replay_config(self.config)}
            (Path(trace_dir) / f"{line['id']}.json").write_text(json.dumps(trace, indent=1), encoding="utf-8")


def _error_message(body, text: str) -> str:
    err = (body or {}).get("error") if isinstance(body, dict) else None
    return str((err or {}).get("message") or text)[:200] if isinstance(err, dict) or text else ""


def _sha(obj: Any) -> str | None:
    if obj is None:
        return None
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def content_sha(body: Any) -> str | None:
    """Hash of what a response says, ignoring per-call random ids (response id, tool-call ids)."""
    if not isinstance(body, dict):
        return _sha(body)
    clean = json.loads(json.dumps(body))
    for key in ("id", "created", "system_fingerprint"):
        clean.pop(key, None)
    for choice in clean.get("choices") or []:
        for call in ((choice or {}).get("message") or {}).get("tool_calls") or []:
            call.pop("id", None)
    return _sha(clean)


def _last_ledger_hash(path: Path) -> str:
    """Continue the hash chain across gateway restarts. Older lines have no hash: start fresh."""
    if not path.exists() or path.stat().st_size == 0:
        return ""
    with path.open("rb") as fh:
        fh.seek(max(0, path.stat().st_size - 65536))
        tail = fh.read().decode("utf-8", "replace").strip().splitlines()
    try:
        return json.loads(tail[-1]).get("hash", "")
    except (ValueError, IndexError):
        return ""


def _error_body(text: str) -> bytes:
    """Upstream JSON errors pass through; a network error or plain text becomes an OpenAI-style error object."""
    try:
        if isinstance(json.loads(text), dict):
            return text.encode()
    except ValueError:
        pass
    return json.dumps({"error": {"message": text or "upstream failed", "type": "upstream_error"}}).encode()


def _secret_forms(secret: str) -> set[str]:
    """The key as it may appear in error text: plain, JSON-escaped (``\\/``, ``\\n``) or repr-escaped."""
    return {f for f in (secret, json.dumps(secret)[1:-1], repr(secret)[1:-1], secret.replace("/", "\\/")) if f}


def _redact(text: str, secret: str) -> str:
    for form in sorted(_secret_forms(secret), key=len, reverse=True) if secret else ():
        text = text.replace(form, "***")
    return text


def verify_ledger(path: str | Path, anchors: list[tuple[int, str]] = ()) -> tuple[int, int, list[str]]:
    """Check the ledger hash chain. Returns (chained lines, unchained legacy lines, problems).

    The chain catches an edited, deleted or reordered line. It cannot by itself catch a ledger
    rewritten end to end with fresh hashes, or cut short at the tail: for that, pass anchors,
    (chained line count, head hash) pairs published earlier (evidence/ANCHORS.md, a git commit),
    and each must still be in the chain at that position.
    """
    chained = legacy = 0
    problems: list[str] = []
    prev = None
    heads: dict[int, str] = {}
    unhashed: list[int] = []
    for n, raw in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip():
            continue
        try:
            line = json.loads(raw)
        except ValueError:
            problems.append(f"line {n}: not JSON")
            continue
        if not isinstance(line, dict) or "hash" not in line:
            legacy += 1
            unhashed.append(n)
            continue
        if line["hash"] != _sha({k: v for k, v in line.items() if k != "hash"}):
            problems.append(f"line {n}: content does not match its hash")
        # the first line may point before itself: a bench keeps the slice of a longer gateway ledger.
        # `andal verify-ledger` says so, and anchors (counted from the real start) catch a cut head.
        if prev is not None and line.get("prev") != prev:
            problems.append(f"line {n}: chain broken (prev does not match line {n - 1})")
        prev = line["hash"]
        chained += 1
        heads[chained] = prev
    if chained and unhashed:  # only a ledger written entirely before 0.2 may lack hashes; else it is a forgery
        problems.append(f"{len(unhashed)} line(s) without a hash in a hash-chained ledger (first: line {unhashed[0]})")
    for count, head in anchors:
        if heads.get(count) != head:
            problems.append(f"anchor {head[:12]}... at line {count} is not in the chain: rewritten or truncated")
    return chained, legacy, problems


def replay_config(config: dict) -> dict:
    """The parts of the config a replay needs. No keys, no paths."""
    keep = ("max_retries", "max_tokens_floor", "max_tokens_ceiling", "hedge_after_seconds", "timeout_seconds",
            "consensus_samples", "strict")
    return {**{k: config.get(k) for k in keep},
            "upstreams": {n: {"base_url": u.get("base_url", ""), "kind": u.get("kind", "openai")}
                          for n, u in config["upstreams"].items()},
            "models": config["models"]}


def sse_chunks(body: dict) -> list[bytes]:
    """Re-emit a complete response as an OpenAI streaming sequence."""
    choice = ((body.get("choices") or [{}])[0]) or {}
    msg = choice.get("message") or {}
    base = {"id": body.get("id", f"chatcmpl-{uuid.uuid4().hex}"), "object": "chat.completion.chunk",
            "created": body.get("created", int(time.time())), "model": body.get("model", "")}

    def chunk(delta: dict, finish: str | None = None) -> bytes:
        data = dict(base, choices=[{"index": 0, "delta": delta, "finish_reason": finish}])
        return f"data: {json.dumps(data)}\n\n".encode()

    out = [chunk({"role": "assistant", "content": msg.get("content") or ""})]
    for i, call in enumerate(msg.get("tool_calls") or []):
        out.append(chunk({"tool_calls": [dict(call, index=i)]}))
    out.append(chunk({}, choice.get("finish_reason") or "stop"))
    if body.get("usage"):
        out.append(f"data: {json.dumps(dict(base, choices=[], usage=body['usage']))}\n\n".encode())
    out.append(b"data: [DONE]\n\n")
    return out


def make_handler(gw: Gateway):
    class Handler(BaseHTTPRequestHandler):
        timeout = CLIENT_SOCKET_TIMEOUT  # a client that stops sending (slowloris) is dropped, not held

        def log_message(self, *args):  # keep the console quiet; the ledger is the log
            pass

        def _send(self, status: int, payload: bytes, ctype="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            if self.path.rstrip("/") in ("", "/health"):  # liveness only, no data: bench and overnight probe it
                return self._send(200, b'{"ok":true}')
            refusal = self._refusal(check_type=False)
            if refusal:
                return self._send(*refusal)
            if self.path.rstrip("/").endswith("/models"):
                names = list(gw.config["models"]) + [f"raw/{m}" for m in gw.config["models"]]
                data = {"object": "list", "data": [{"id": n, "object": "model"} for n in names]}
                return self._send(200, json.dumps(data).encode())
            self._send(404, b'{"error":"not found"}')

        def _read_body(self, length: int) -> bytes | None:
            """Read the body within BODY_DEADLINE_SECONDS in total: a client trickling one byte at a time
            resets a per-read timeout forever, so the deadline is for the whole body."""
            deadline = time.monotonic() + BODY_DEADLINE_SECONDS
            chunks, left = [], length
            while left:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                self.connection.settimeout(min(remaining, CLIENT_SOCKET_TIMEOUT))
                try:
                    chunk = self.rfile.read1(min(left, 65536))
                except OSError:
                    return None
                if not chunk:
                    return None
                chunks.append(chunk)
                left -= len(chunk)
            self.connection.settimeout(CLIENT_SOCKET_TIMEOUT)
            return b"".join(chunks)

        def _refusal(self, check_type: bool = True) -> tuple[int, bytes] | None:
            """Block browser-driven requests (CSRF, DNS rebinding) to this credentialed proxy."""
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
            if host not in ("127.0.0.1", "localhost", "::1") and not gw.config.get("gateway_key"):
                return 403, b'{"error":"non-loopback Host; set gateway_key to serve remotely"}'
            if self.headers.get("Origin"):  # browsers send Origin; agent HTTP clients do not
                return 403, b'{"error":"browser-origin requests are not accepted"}'
            ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if check_type and ctype != "application/json":
                return 415, b'{"error":"Content-Type must be application/json"}'
            key = gw.config.get("gateway_key")
            given = (self.headers.get("Authorization") or "").encode()
            if key and not hmac.compare_digest(given, f"Bearer {key}".encode()):
                return 401, b'{"error":"bad gateway key"}'
            return None

        def do_POST(self):
            if not self.path.rstrip("/").endswith("/chat/completions"):
                return self._send(404, b'{"error":"only /v1/chat/completions is proxied"}')
            try:
                length = int(self.headers.get("Content-Length", 0))
            except ValueError:
                length = -1
            if not 0 <= length <= MAX_BODY_BYTES:
                self.close_connection = True
                return self._send(413, b'{"error":"body too large or bad Content-Length"}')
            refusal = self._refusal()
            if refusal:
                # refuse on the headers alone, so an unauthenticated client cannot make the gateway
                # buffer 32 MiB. A small body is still drained: closing a socket with unread data sends
                # a TCP reset on Windows, and the client would see a connection error instead of the 4xx
                if length <= REFUSAL_DRAIN_BYTES:
                    self.rfile.read(length)
                else:
                    self.close_connection = True
                return self._send(*refusal)
            raw_body = self._read_body(length)
            if raw_body is None:
                self.close_connection = True
                return None
            started = time.monotonic()
            try:
                request = json.loads(raw_body)
            except ValueError:
                return self._send(400, b'{"error":"invalid JSON"}')
            if not isinstance(request, dict):
                return self._send(400, b'{"error":"the body must be a JSON object"}')
            why = gw.unknown_model(str(request.get("model", "")))
            if why:
                return self._send(404, json.dumps({"error": {"message": why, "type": "invalid_request_error",
                                                             "code": "model_not_found"}}).encode())
            out, route = gw.complete(request)
            gw.record(request, out, route, started)
            if out.body is None or out.status != 200:
                return self._send(out.status if out.status != 599 else 502, _error_body(out.text))
            if request.get("stream"):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                for part in sse_chunks(out.body):
                    self.wfile.write(part)
                return None
            return self._send(200, json.dumps(out.body).encode())

    return Handler


def serve(config: dict) -> ThreadingHTTPServer:
    host, port = config["listen"].rsplit(":", 1)
    if host not in ("127.0.0.1", "localhost", "::1") and not config.get("gateway_key"):
        raise SystemExit("refusing to listen on a non-loopback address without gateway_key / ANDAL_GATEWAY_KEY")
    gw = Gateway(config)
    server = ThreadingHTTPServer((host, int(port)), make_handler(gw))
    server.gateway = gw  # type: ignore[attr-defined]
    return server
