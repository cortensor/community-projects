"""The benchmark's job: a "brief" made of K model calls in a row, then one ledger write.

The same work is offered two ways. `run_one_shot` is the body of a stock A2A job handler:
all K calls inside one job, so a failure anywhere throws away the calls before it.
`register_brief` is the Outlast workflow: one checkpointed step per call. Both make each
call through `model_call_retrying` with the same inner attempts, so the only difference
between the arms is what surrounds the calls.

The ledger has no UNIQUE constraint: a duplicate write must be visible, not prevented.
"""

from __future__ import annotations

import httpx

from outlast.clock import Clock
from outlast.errors import Transient
from outlast.hashing import input_sha256
from outlast.workflow import Registry, step, workflow

METHOD = "chaos.brief"
LEDGER_SQL = (
    "CREATE TABLE IF NOT EXISTS chaos_ledger "
    "(id INTEGER PRIMARY KEY, business_key TEXT, input_sha256 TEXT, written_at REAL)"
)
INSERT_SQL = "INSERT INTO chaos_ledger (business_key, input_sha256, written_at) VALUES (?,?,?)"


def inner_attempts() -> int:
    """Tries per model call inside one turn: OpenMinion's own default (one try plus
    RetryConfig.max_retries), read from the installed package."""
    from openminion.modules.llm.config import RetryConfig

    return 1 + int(RetryConfig().max_retries)


def model_call(provider_url: str, prompt: str, timeout: float) -> str:
    """One POST /chat/completions. `timeout` is in real seconds. Any failure is Transient."""
    body = {"model": "sim", "messages": [{"role": "user", "content": prompt}]}
    try:
        response = httpx.post(f"{provider_url}/chat/completions", json=body, timeout=timeout)
    except httpx.HTTPError as exc:
        raise Transient(f"provider unreachable: {type(exc).__name__}") from exc
    if response.status_code >= 400:
        raise Transient(f"provider HTTP {response.status_code}")
    try:
        return str(response.json()["choices"][0]["message"]["content"])
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise Transient("provider sent an unreadable reply") from exc


def model_call_retrying(provider_url: str, prompt: str, timeout: float, attempts: int) -> str:
    for attempt in range(1, attempts + 1):
        try:
            return model_call(provider_url, prompt, timeout)
        except Transient:
            if attempt == attempts:
                raise
    raise AssertionError("unreachable")


def prompt_for(input: dict, index: int) -> str:
    return f"brief part {index} for {input}"


def run_one_shot(provider_url: str, input: dict, *, steps: int, attempts: int, timeout: float) -> list[str]:
    """All K calls in one go. Raises Transient as soon as one call runs out of attempts."""
    return [
        model_call_retrying(provider_url, prompt_for(input, index), timeout, attempts)
        for index in range(1, steps + 1)
    ]


def register_brief(
    registry: Registry, *, provider_url: str, steps: int, attempts: int, timeout: float,
    clock: Clock | None = None,
) -> None:
    """Register `chaos.brief`: steps s1..sK (one model call each), then `commit`."""
    clock = clock or Clock()

    def make(index: int):
        def call(ctx):
            return model_call_retrying(provider_url, prompt_for(ctx.input, index), timeout, attempts)

        return step(call, kind="model")

    def commit(ctx):
        row = (ctx.job_key, input_sha256(ctx.method, ctx.input), clock.now())
        return ctx.effect(f"ledger:{ctx.job_key}", lambda conn: conn.execute(INSERT_SQL, row).rowcount)

    members = {f"s{index}": make(index) for index in range(1, steps + 1)}
    members["commit"] = step(commit)
    workflow(METHOD, registry=registry)(type("Brief", (), members))
