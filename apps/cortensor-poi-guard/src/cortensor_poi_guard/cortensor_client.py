"""Multi-session Cortensor probe runner built directly on OpenMinion's CortensorProvider."""

from __future__ import annotations

import os
import time
from typing import Any

from openminion.modules.llm.errors import LLMCtlError
from openminion.modules.llm.providers.cortensor.adapter import CortensorProvider
from openminion.modules.llm.schemas import LLMRequest, Message

from .schemas import NodeInferenceSample

# Indicative decentralized inference rates ($ per 1M tokens) for telemetry estimation
_INPUT_RATE_PER_1M_USD = 0.15
_OUTPUT_RATE_PER_1M_USD = 0.60


def _estimate_cost_usd(input_tokens: int, output_tokens: int) -> float:
    return round(
        (input_tokens / 1_000_000.0) * _INPUT_RATE_PER_1M_USD
        + (output_tokens / 1_000_000.0) * _OUTPUT_RATE_PER_1M_USD,
        6,
    )


def probe_cortensor_session_pool(
    *,
    prompt: str,
    session_ids: list[int],
    base_url: str,
    model: str = "gpt-oss-20b",
    api_mode: str = "cortensor_completion",
    api_key: str = "",
    backup_session_id: int | None = 104,
    result_wait_attempts: int = 3,
    result_wait_interval_seconds: float = 0.05,
    max_tokens: int = 1024,
) -> list[NodeInferenceSample]:
    """Fan out a prompt across Cortensor sessions via OpenMinion's real CortensorProvider.

    For each target session, invokes `CortensorProvider.complete(...)` directly over HTTP.
    When `backup_session_id` is supplied and the primary session errors, OpenMinion's
    built-in session-pool failover (`session_ids=[primary, backup]`) automatically falls
    back to the healthy backup session, capturing authentic failover telemetry.
    """
    existing = os.environ.get("NO_PROXY") or os.environ.get("no_proxy") or ""
    tokens = [t.strip() for t in existing.split(",") if t.strip()]
    for host in ("127.0.0.1", "localhost", "::1"):
        if host not in tokens:
            tokens.append(host)
    os.environ["NO_PROXY"] = ",".join(tokens)
    os.environ["no_proxy"] = ",".join(tokens)

    provider = CortensorProvider()
    samples: list[NodeInferenceSample] = []

    try:
        for primary_sid in session_ids:
            candidate_pool = [primary_sid]
            if backup_session_id and backup_session_id not in candidate_pool:
                candidate_pool.append(backup_session_id)

            provider_cfg: dict[str, Any] = {
                "base_url": base_url,
                "api_mode": api_mode,
                "model": model,
                "api_key": api_key,
                "session_id": primary_sid,
                "session_ids": candidate_pool,
                "session_pool": "explicit",
                "session_retry_rounds": 1,
                "result_wait_attempts": result_wait_attempts,
                "result_wait_interval_seconds": result_wait_interval_seconds,
                "empty_result_max_attempts": 3,
                "empty_result_backoff_ms": 40,
                "empty_result_max_backoff_ms": 120,
                "timeout_seconds": 30,
                "precommit_timeout_seconds": 15,
                "http_connection_reuse_enabled": True,
                "max_tokens": max_tokens,
                "temperature": 0.2,
            }

            request = LLMRequest(
                model=model,
                messages=[
                    Message(
                        role="system",
                        content=(
                            "You are a Cortensor decentralized inference miner performing "
                            "a strict production release verification audit. Return valid JSON."
                        ),
                    ),
                    Message(role="user", content=prompt),
                ],
                temperature=0.2,
                metadata={
                    "client_reference": f"poi-guard-session-{primary_sid}",
                    "result_wait_attempts": result_wait_attempts,
                    "result_wait_interval_seconds": result_wait_interval_seconds,
                },
            )

            started = time.perf_counter()
            try:
                response = provider.complete(request, provider_cfg)
                raw = response.provider_raw if isinstance(response.provider_raw, dict) else {}
                resp_telemetry = (
                    dict(response.telemetry)
                    if isinstance(response.telemetry, dict)
                    else {}
                )
                resolved_sid = int(raw.get("session_id") or primary_sid)
                miner_id = str(
                    raw.get("miner_id") or f"miner-cortensor-node-{resolved_sid}"
                )
                failover_used = resolved_sid != primary_sid
                urn_present = bool(
                    resp_telemetry.get("urn_present")
                    or raw.get("urn")
                    or raw.get("urn_resolved_on_attempt")
                )
                attempts = max(
                    int(resp_telemetry.get("attempt") or 1),
                    int(raw.get("urn_resolved_on_attempt") or 1),
                )
                in_tok = int(getattr(response.usage, "input_tokens", 0) or 0)
                out_tok = int(getattr(response.usage, "output_tokens", 0) or 0)
                latency_ms = max(
                    1,
                    int(response.latency_ms or (time.perf_counter() - started) * 1000),
                )
                cost_usd = (
                    float(response.cost_usd)
                    if getattr(response, "cost_usd", None) is not None
                    else _estimate_cost_usd(in_tok, out_tok)
                )

                samples.append(
                    NodeInferenceSample(
                        session_id=resolved_sid,
                        miner_id=miner_id,
                        model=response.model or model,
                        api_mode=api_mode,
                        output_text=response.output_text or "",
                        latency_ms=latency_ms,
                        input_tokens=in_tok,
                        output_tokens=out_tok,
                        estimated_cost_usd=round(cost_usd, 6),
                        attempts=attempts,
                        urn_present=urn_present,
                        failover_used=failover_used,
                        status="ok" if (response.output_text or "").strip() else "empty",
                        telemetry={
                            **resp_telemetry,
                            "empty_payload_recovered": bool(
                                getattr(response, "empty_payload_recovered", False)
                            ),
                            "requested_session_id": primary_sid,
                            "resolved_session_id": resolved_sid,
                        },
                    )
                )
            except LLMCtlError as exc:
                elapsed_ms = max(1, int((time.perf_counter() - started) * 1000))
                samples.append(
                    NodeInferenceSample(
                        session_id=primary_sid,
                        miner_id=f"miner-cortensor-node-{primary_sid}",
                        model=model,
                        api_mode=api_mode,
                        output_text="",
                        latency_ms=elapsed_ms,
                        status="error",
                        error_code=exc.code,
                        error_message=exc.message,
                        telemetry=dict(exc.details or {}),
                    )
                )
    finally:
        provider.close()

    return samples
