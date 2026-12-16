"""Probe registry and the context each probe runs with."""

from __future__ import annotations

import json
import random
import string
import subprocess
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

BLOCKS = [
    "execution",
    "models",
    "tools",
    "permissions",
    "sessions",
    "memory",
    "skills",
    "tasks",
    "delegation",
    "diagnostics",
]


@dataclass(frozen=True)
class ProbeSpec:
    id: str
    block: str
    title: str
    expect: str
    fn: Callable[["ProbeContext"], "Outcome"]
    needs_model: bool = True
    related_issues: tuple[int, ...] = ()


@dataclass
class Outcome:
    status: str  # pass | fail | error | skip
    detail: str
    expected: str = ""
    actual: str = ""
    evidence: dict[str, Any] = field(default_factory=dict)


REGISTRY: dict[str, ProbeSpec] = {}


def probe(
    id: str,
    *,
    block: str,
    title: str,
    expect: str,
    needs_model: bool = True,
    related_issues: tuple[int, ...] = (),
):
    if block not in BLOCKS:
        raise ValueError(f"unknown block {block}")

    def decorate(fn):
        if id in REGISTRY:
            raise ValueError(f"duplicate probe id {id}")
        REGISTRY[id] = ProbeSpec(
            id=id,
            block=block,
            title=title,
            expect=expect,
            fn=fn,
            needs_model=needs_model,
            related_issues=related_issues,
        )
        return fn

    return decorate


_DASHES = dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013\u2014\u2015\u2212\ufe63\uff0d"), "-")


def seen(token: str, text: str | None) -> bool:
    """True if token appears in text, ignoring Unicode dash variants.

    gpt-oss often writes 'ENG-230658' with U+2011 (non-breaking hyphen), which
    is the same token to a reader but not to `in`.
    """
    return token in (text or "").translate(_DASHES).replace("\u00a0", " ")


def canary(prefix: str = "GX") -> str:
    digits = "".join(random.choices(string.digits, k=6))
    return f"{prefix}-{digits}"


class ProbeContext:
    """What a probe needs: config, a scratch workspace, and run telemetry."""

    def __init__(
        self,
        *,
        target_id: str,
        model: str,
        config_path: Path,
        workspace: Path,
        run_id: str,
        has_model: bool,
        turn_timeout: float,
        env: dict[str, str],
    ) -> None:
        self.target_id = target_id
        self.model = model
        self.config_path = config_path
        self.workspace = workspace
        self.run_id = run_id
        self.has_model = has_model
        self.turn_timeout = turn_timeout
        self.env = env
        self.telemetry: dict[str, Any] = {}
        self._probe_id = ""

    # --- helpers -------------------------------------------------------
    def begin(self, probe_id: str) -> None:
        self._probe_id = probe_id
        self.telemetry = {
            "turns": 0,
            "tokens": 0,
            "llm_calls": 0,
            "tool_calls": 0,
            "tool_errors": 0,
            "turn_ms": [],
            "request_ids": [],
            "run_ids": [],
        }

    def session(self, suffix: str = "") -> str:
        base = f"g-{self.run_id[:8]}-{self._probe_id.replace('.', '-')}"
        return f"{base}-{suffix}" if suffix else base

    def agent(self, **kwargs):
        """Build an Agent. Tool-less agents get one tiny read-only tool.

        OpenMinion 0.1.26 sends its full entry router (8 control tools, ~45 KB)
        on a turn with no SDK tools, but ~11 KB once any tool is attached. The
        lean tool keeps every probe under an 8k tokens-per-minute free tier and
        is applied identically on every target. See probe execution.prompt_budget.
        """
        from openminion import Agent

        kwargs.setdefault("config_path", str(self.config_path))
        if not kwargs.get("tools") and not kwargs.get("handoffs"):
            kwargs["tools"] = [lean_tool()]
        return Agent(**kwargs)

    def run(self, agent, message: str, **kwargs):
        """agent.run with telemetry capture; errors propagate to the probe."""
        kwargs.setdefault("timeout_seconds", self.turn_timeout)
        started = time.perf_counter()
        try:
            result = agent.run(message, **kwargs)
        finally:
            self.telemetry["turn_ms"].append(round((time.perf_counter() - started) * 1000))
        self.observe(result)
        return result

    def observe(self, result) -> None:
        meta = getattr(result, "metadata", {}) or {}
        stats = getattr(result, "stats", {}) or {}
        t = self.telemetry
        t["turns"] += 1
        t["tokens"] += int(meta.get("total_tokens_used") or 0)
        t["llm_calls"] += int(stats.get("llm_calls") or meta.get("llm_calls_count") or 0)
        t["tool_calls"] += int(stats.get("tool_calls") or 0)
        t["tool_errors"] += int(stats.get("tool_errors") or 0)
        if meta.get("request_id"):
            t["request_ids"].append(str(meta["request_id"]))
        if getattr(result, "run_id", None):
            t["run_ids"].append(str(result.run_id))

    def cli(self, *args: str, timeout: float = 90) -> subprocess.CompletedProcess:
        from ..targets import openminion_bin

        cmd = [openminion_bin(), "--config", str(self.config_path), *args]
        return subprocess.run(
            cmd, env=self.env, capture_output=True, text=True, timeout=timeout
        )

    # --- outcomes ------------------------------------------------------
    @staticmethod
    def passed(detail: str, **evidence) -> Outcome:
        return Outcome("pass", detail, evidence=evidence)

    @staticmethod
    def failed(detail: str, *, expected: str, actual: str, **evidence) -> Outcome:
        return Outcome("fail", detail, expected=expected, actual=actual, evidence=evidence)

    @staticmethod
    def blocked_by_provider(errors) -> Outcome | None:
        """An APIRuntime turn that failed on a provider quota or outage is an error, not a fail."""
        for err in errors or []:
            message = str(getattr(err, "message", err))
            for code in ("RATE_LIMITED", "PROVIDER_ERROR", "AUTH_ERROR", "PROVIDER_TIMEOUT"):
                if message.startswith(code):
                    return Outcome("error", f"Provider error {code}: {snippet(message, 120)}", evidence={"error_code": code})
        return None

    @staticmethod
    def check(ok: bool, detail: str, *, expected: str, actual: str, **evidence) -> Outcome:
        if ok:
            return Outcome("pass", detail, expected=expected, actual=actual, evidence=evidence)
        return Outcome("fail", detail, expected=expected, actual=actual, evidence=evidence)


def lean_tool():
    from openminion import tool

    @tool(min_scope="READ_ONLY", idempotent=True)
    def utc_date() -> str:
        """Return today's UTC date as YYYY-MM-DD."""
        return time.strftime("%Y-%m-%d", time.gmtime())

    return utc_date


def snippet(text: Any, limit: int = 280) -> str:
    value = str(text if text is not None else "")
    value = value.replace("\r", " ")
    return value if len(value) <= limit else value[: limit - 1] + "…"


RUNTIME_FALLBACKS = (
    ("could not safely update the task conditions", "task-update rejection", "#927"),
    ("closure judgment unavailable", "closure judge failure", "#1021"),
    ("couldn't provide a grounded", "freshness guard", "#726"),
)


def runtime_fallback(text: str) -> tuple[str, str] | None:
    """Name the OpenMinion fallback that replaced a model's answer, if any."""
    low = (text or "").lower()
    for phrase, name, issues in RUNTIME_FALLBACKS:
        if phrase in low:
            return name, issues
    return None


def execute(spec: ProbeSpec, ctx: ProbeContext) -> dict[str, Any]:
    """Run one probe and return a JSON-safe record."""
    from openminion import ProviderError, TurnTimeoutError

    ctx.begin(spec.id)
    started = time.perf_counter()
    if spec.needs_model and not ctx.has_model:
        outcome = Outcome("skip", "Needs a real model; this target has none.")
    else:
        try:
            outcome = spec.fn(ctx)
        except ProviderError as exc:
            outcome = Outcome(
                "error",
                f"Provider error {getattr(exc, 'code', '')}: {snippet(getattr(exc, 'message', exc), 400)}",
                evidence={
                    "error_type": "ProviderError",
                    "error_code": str(getattr(exc, "code", "")),
                    "details": _safe_json(getattr(exc, "details", {})),
                },
            )
        except TurnTimeoutError as exc:
            outcome = Outcome(
                "error",
                f"Turn deadline exceeded: {snippet(exc, 300)}",
                evidence={"error_type": "TurnTimeoutError"},
            )
        except Exception as exc:  # an unexpected SDK exception is a finding
            outcome = Outcome(
                "fail",
                f"Unexpected {type(exc).__name__}: {snippet(exc, 400)}",
                expected="The SDK call completes or raises a documented public error",
                actual=f"{type(exc).__name__}: {snippet(exc, 400)}",
                evidence={"traceback": traceback.format_exc()[-3000:]},
            )
    fallback = runtime_fallback(f"{outcome.actual} {outcome.detail}")
    if outcome.status == "fail" and fallback:
        name, issues = fallback
        outcome.detail = f"{outcome.detail} (OpenMinion replaced the answer: {name}, {issues})"
        outcome.evidence = {**(outcome.evidence or {}), "runtime_fallback": name}
    elapsed = round((time.perf_counter() - started) * 1000)
    return {
        "probe_id": spec.id,
        "block": spec.block,
        "title": spec.title,
        "expect": spec.expect,
        "status": outcome.status,
        "detail": outcome.detail,
        "expected": outcome.expected,
        "actual": outcome.actual,
        "evidence": _safe_json(outcome.evidence),
        "telemetry": _safe_json(ctx.telemetry),
        "latency_ms": elapsed,
        "related_issues": list(spec.related_issues),
    }


def _safe_json(value: Any) -> Any:
    try:
        json.dumps(value)
        return value
    except TypeError:
        return json.loads(json.dumps(value, default=str))
