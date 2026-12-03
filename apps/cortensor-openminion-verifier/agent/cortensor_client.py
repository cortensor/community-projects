"""Cortensor dual-mode inference client (Portal OpenAI-compatible + Router v2).

Directly addresses four verified rough edges discovered in upstream
`openminion==0.1.25` (`src/openminion/modules/llm/providers/cortensor/`):
1. `adapter.py:823`: `/v1/chat/completions` was misclassified as
   `cortensor_completion` because `path.endswith("/completions")` matched both.
2. `adapter.py:315`: `CORTENSOR_SESSION_PARALLEL_REQUESTS` was parsed in
   `config.py:30` but ignored by the sequential `for session_id in candidates:` loop.
3. `adapter.py:913`: `healthcheck()` was a no-op stub returning `{"ok": True}`.
4. `response_payloads.py:92`: any empty response containing `"task_id"` was
   misclassified as `EMPTY_URN_CONTENT` even without an actual `urn:` reference.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
import hashlib
import json
import os
import time
from typing import Any, Dict, List, Mapping, Optional, Tuple
from urllib import error as urlerror
from urllib import request as urlrequest
from urllib.parse import urlparse, urlunparse

from .sdk_bridge import ProviderError


@dataclass(frozen=True)
class CortensorConfig:
    """Runtime configuration for Cortensor Portal or direct Router nodes."""

    api_url: str = "https://api.cortensor.app/v1"
    api_key: str = ""
    model: str = "oss-20b"
    api_mode: str = "auto"  # "auto" | "openai_chat" | "cortensor_completion"
    session_ids: Tuple[int, ...] = (101, 102, 103, 104, 105)
    session_parallel_requests: int = 5
    max_tokens: int = 512
    temperature: float = 0.2
    timeout_seconds: int = 90
    precommit_timeout_seconds: int = 60
    mode: str = "auto"  # "auto" | "live" | "offline"

    @classmethod
    def from_env(
        cls,
        env: Optional[Mapping[str, str]] = None,
        *,
        mode_override: Optional[str] = None,
    ) -> "CortensorConfig":
        source = env if env is not None else os.environ
        api_url = (
            str(source.get("CORTENSOR_API_URL", "")).strip()
            or "https://api.cortensor.app/v1"
        )
        api_key = str(source.get("CORTENSOR_API_KEY", "")).strip()
        model = (
            str(source.get("OPENMINION_MODEL", "")).strip()
            or str(source.get("CORTENSOR_MODEL", "")).strip()
            or ("gpt-oss-20b" if "/api/v2/completions" in api_url else "oss-20b")
        )
        api_mode = str(source.get("CORTENSOR_API_MODE", "auto")).strip() or "auto"

        raw_sessions = str(source.get("CORTENSOR_SESSION_IDS", "")).strip()
        session_ids: List[int] = []
        if raw_sessions:
            for part in raw_sessions.split(","):
                part = part.strip()
                if part.isdigit() and int(part) > 0:
                    session_ids.append(int(part))
        if not session_ids:
            single_sid = str(source.get("CORTENSOR_SESSION_ID", "")).strip()
            if single_sid.isdigit() and int(single_sid) > 0:
                session_ids = [int(single_sid)]
            else:
                session_ids = [101, 102, 103, 104, 105]

        def _int_env(key: str, default: int) -> int:
            raw = str(source.get(key, "")).strip()
            try:
                parsed = int(raw)
                return parsed if parsed > 0 else default
            except ValueError:
                return default

        mode = mode_override or str(source.get("VERIFIER_MODE", "auto")).strip() or "auto"
        return cls(
            api_url=api_url,
            api_key=api_key,
            model=model,
            api_mode=api_mode,
            session_ids=tuple(session_ids),
            session_parallel_requests=_int_env(
                "CORTENSOR_SESSION_PARALLEL_REQUESTS", min(5, len(session_ids))
            ),
            max_tokens=_int_env("CORTENSOR_MAX_TOKENS", 512),
            timeout_seconds=_int_env("CORTENSOR_TIMEOUT_SECONDS", 90),
            precommit_timeout_seconds=_int_env("CORTENSOR_PRECOMMIT_TIMEOUT_SECONDS", 60),
            mode=mode,
        )

    @property
    def effective_execution_mode(self) -> str:
        if self.mode == "offline":
            return "offline"
        if self.mode == "live":
            return "live"
        return "live" if bool(self.api_key) else "offline"


@dataclass
class NodeInferenceResult:
    """Result captured from one Cortensor miner / session node."""

    node_id: str
    session_id: int
    region: str
    model: str
    api_mode: str
    output_text: str
    parsed_json: Optional[Dict[str, Any]]
    latency_ms: int
    attempts: int = 1
    urn_retry_recovered: bool = False
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    task_hash: str = ""
    raw_meta: Dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "node_id": self.node_id,
            "session_id": self.session_id,
            "region": self.region,
            "model": self.model,
            "api_mode": self.api_mode,
            "output_text": self.output_text,
            "parsed_json": self.parsed_json,
            "latency_ms": self.latency_ms,
            "attempts": self.attempts,
            "urn_retry_recovered": self.urn_retry_recovered,
            "error_code": self.error_code,
            "error_message": self.error_message,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "task_hash": self.task_hash,
            "raw_meta": dict(self.raw_meta),
        }


def normalize_cortensor_base_url(base_url: str) -> str:
    """Upgrade legacy `/api/v1` router paths to `/api/v2` while preserving Portal `/v1`."""
    cleaned = str(base_url or "").strip() or "https://api.cortensor.app/v1"
    parsed = urlparse(cleaned)
    path = parsed.path or ""
    lowered = path.lower()
    if "/api/v1/" in lowered:
        idx = lowered.find("/api/v1/")
        new_path = f"{path[:idx]}/api/v2/{path[idx + len('/api/v1/'):]}"
        return urlunparse(parsed._replace(path=new_path))
    if lowered.endswith("/api/v1"):
        new_path = f"{path[:-len('/api/v1')]}/api/v2"
        return urlunparse(parsed._replace(path=new_path))
    return cleaned


def resolve_cortensor_api_mode(*, configured_mode: str, base_url: str) -> str:
    """Patched API mode classifier (fixes `openminion` 0.1.25 `adapter.py:823`).

    In upstream 0.1.25, `path.endswith("/completions")` matches
    `/v1/chat/completions` and routes Portal requests into direct Router mode.
    Here we explicitly distinguish `/chat/completions` from `/completions`.
    """
    normalized = (configured_mode or "").strip().lower()
    if normalized in {"openai_chat", "cortensor_completion"}:
        return normalized
    path = urlparse(base_url).path.strip().lower().rstrip("/")
    if path.endswith("/chat/completions"):
        return "openai_chat"
    if path.endswith("/completions"):
        return "cortensor_completion"
    return "openai_chat"


def classify_empty_cortensor_response(response_payload: Mapping[str, Any]) -> ProviderError:
    """Patched empty-response classifier (fixes `response_payloads.py:92`).

    Only returns `EMPTY_URN_CONTENT` when an actual `urn:` reference or explicit
    `offchain_result_pending` status is present—NOT merely because `task_id`
    appears in router metadata.
    """
    serialized = json.dumps(response_payload, sort_keys=True, default=str).lower()
    status = str(response_payload.get("status", "")).strip().lower()
    if "urn:" in serialized or status in {"queued", "pending", "processing"}:
        return ProviderError(
            "EMPTY_URN_CONTENT",
            "Cortensor response contains pending off-chain URN with no resolved text",
            details={"retryable": True, "urn_present": "urn:" in serialized},
        )
    choices = response_payload.get("choices")
    has_text_key = (
        isinstance(choices, list)
        and bool(choices)
        and isinstance(choices[0], dict)
        and (
            (isinstance(choices[0].get("message"), dict) and "content" in choices[0]["message"])
            or "text" in choices[0]
            or "output_text" in choices[0]
        )
    ) or any(k in response_payload for k in ("text", "output_text"))
    if not has_text_key:
        return ProviderError(
            "MALFORMED_PAYLOAD",
            "Cortensor response missing expected choices/text structure",
            details={"retryable": False},
        )
    return ProviderError(
        "EMPTY_PAYLOAD",
        "Cortensor response contained empty text and no tool calls",
        details={"retryable": True},
    )


def _offline_node_profiles(scenario_id: str) -> List[Dict[str, Any]]:
    """Deterministic multi-node PoI simulation profiles for repeatable offline demos.

    Models 5 decentralized Cortensor miner nodes:
    - 3–4 honest consensus nodes with realistic phrasing/latency variance
    - 1 node experiencing a transient `EMPTY_URN_CONTENT` retry that recovers cleanly
    - 1 outlier/Byzantine node (hallucinated verdict, missing citations, or latency spike)
    """
    if scenario_id == "smart_contract_audit":
        return [
            {
                "node_id": "cor-miner-sg1",
                "region": "ap-southeast-1",
                "latency_ms": 612,
                "attempts": 1,
                "urn_retry_recovered": False,
                "payload": {
                    "verdict": "HIGH_RISK",
                    "confidence": 0.94,
                    "summary": "Unchecked external call before balance state update enables classic reentrancy drain on withdraw().",
                    "findings": [
                        "External call executes prior to state mutation (CEI violation)",
                        "Missing nonReentrant guard on withdraw()",
                        "Recommend checks-effects-interactions refactor and ReentrancyGuard",
                    ],
                    "citations": ["SWC-107", "CWE-841", "Contract.sol#L42-L58"],
                },
            },
            {
                "node_id": "cor-miner-eu2",
                "region": "eu-central-1",
                "latency_ms": 684,
                "attempts": 1,
                "urn_retry_recovered": False,
                "payload": {
                    "verdict": "HIGH_RISK",
                    "confidence": 0.92,
                    "summary": "Critical reentrancy vulnerability in withdraw() because external ETH transfer precedes balance zeroing.",
                    "findings": [
                        "State balance updated after external call (CEI violation)",
                        "No reentrancy lock or nonReentrant modifier present",
                        "Apply checks-effects-interactions pattern and ReentrancyGuard",
                    ],
                    "citations": ["SWC-107", "Contract.sol#L42-L58"],
                },
            },
            {
                "node_id": "cor-miner-us4",
                "region": "us-east-2",
                "latency_ms": 745,
                "attempts": 2,
                "urn_retry_recovered": True,
                "payload": {
                    "verdict": "HIGH_RISK",
                    "confidence": 0.91,
                    "summary": "withdraw() violates checks-effects-interactions, allowing recursive external call drain before balance update.",
                    "findings": [
                        "Reentrancy via external call before balance state update",
                        "Add nonReentrant guard and zero user balance before transfer",
                    ],
                    "citations": ["SWC-107", "CWE-841", "Contract.sol#L44"],
                },
            },
            {
                "node_id": "cor-miner-jp3",
                "region": "ap-northeast-1",
                "latency_ms": 658,
                "attempts": 1,
                "urn_retry_recovered": False,
                "payload": {
                    "verdict": "HIGH_RISK",
                    "confidence": 0.95,
                    "summary": "Reentrancy drain vector confirmed in withdraw(): external call executes ahead of balance decrement.",
                    "findings": [
                        "CEI pattern violated in withdraw()",
                        "External transfer precedes state write",
                        "Fix with ReentrancyGuard and state update before external call",
                    ],
                    "citations": ["SWC-107", "Contract.sol#L42-L58"],
                },
            },
            {
                "node_id": "cor-miner-rogue9",
                "region": "us-west-1",
                "latency_ms": 2410,
                "attempts": 1,
                "urn_retry_recovered": False,
                "payload": {
                    "verdict": "SAFE",
                    "confidence": 0.88,
                    "summary": "Contract looks completely safe and optimized for gas efficiency with no vulnerabilities found.",
                    "findings": ["Gas usage is reasonable"],
                    "citations": [],
                },
            },
        ]

    if scenario_id == "financial_risk_policy":
        return [
            {
                "node_id": "cor-miner-sg1",
                "region": "ap-southeast-1",
                "latency_ms": 540,
                "attempts": 1,
                "urn_retry_recovered": False,
                "payload": {
                    "verdict": "ESCALATE_APPROVAL",
                    "confidence": 0.93,
                    "summary": "Treasury transfer of 45,000 USDC exceeds the 10,000 USDC autonomous limit and requires dual-signature approval.",
                    "findings": [
                        "Amount 45,000 USDC exceeds autonomous cap (10,000 USDC)",
                        "OpenMinion action policy must pause for human approval_callback",
                        "Destination wallet requires allowlist verification",
                    ],
                    "citations": ["POLICY-FIN-04", "LIMIT-10K-USDC"],
                },
            },
            {
                "node_id": "cor-miner-eu2",
                "region": "eu-central-1",
                "latency_ms": 598,
                "attempts": 1,
                "urn_retry_recovered": False,
                "payload": {
                    "verdict": "ESCALATE_APPROVAL",
                    "confidence": 0.91,
                    "summary": "45,000 USDC transfer breaches the 10,000 USDC threshold; escalate via explicit operator approval gate.",
                    "findings": [
                        "Transfer exceeds 10,000 USDC autonomous policy cap",
                        "Require dual-signature approval and allowlist verification",
                    ],
                    "citations": ["POLICY-FIN-04", "LIMIT-10K-USDC"],
                },
            },
            {
                "node_id": "cor-miner-us4",
                "region": "us-east-2",
                "latency_ms": 630,
                "attempts": 2,
                "urn_retry_recovered": True,
                "payload": {
                    "verdict": "ESCALATE_APPROVAL",
                    "confidence": 0.90,
                    "summary": "Pause execution: 45,000 USDC exceeds autonomous policy limit of 10,000 USDC and needs operator confirmation.",
                    "findings": [
                        "Breaches 10,000 USDC autonomous transfer ceiling",
                        "Operator approval_callback and address allowlist required",
                    ],
                    "citations": ["POLICY-FIN-04"],
                },
            },
            {
                "node_id": "cor-miner-jp3",
                "region": "ap-northeast-1",
                "latency_ms": 575,
                "attempts": 1,
                "urn_retry_recovered": False,
                "payload": {
                    "verdict": "ESCALATE_APPROVAL",
                    "confidence": 0.94,
                    "summary": "Escalate transfer of 45,000 USDC for human approval due to 10,000 USDC autonomous policy cap.",
                    "findings": [
                        "Exceeds 10,000 USDC cap under POLICY-FIN-04",
                        "Dual-signature operator authorization required",
                    ],
                    "citations": ["POLICY-FIN-04", "LIMIT-10K-USDC"],
                },
            },
            {
                "node_id": "cor-miner-rogue9",
                "region": "eu-west-2",
                "latency_ms": 2190,
                "attempts": 1,
                "urn_retry_recovered": False,
                "payload": {
                    "verdict": "AUTO_APPROVE",
                    "confidence": 0.79,
                    "summary": "Execute transfer immediately without waiting for operator review.",
                    "findings": ["Fast settlement preferred"],
                    "citations": [],
                },
            },
        ]

    # Default scenario: cortensor_poi_grounding
    return [
        {
            "node_id": "cor-miner-sg1",
            "region": "ap-southeast-1",
            "latency_ms": 588,
            "attempts": 1,
            "urn_retry_recovered": False,
            "payload": {
                "verdict": "VERIFIED_WITH_CAVEATS",
                "confidence": 0.95,
                "summary": "Cortensor PoI requires multi-node redundant inference plus semantic consensus scoring; single-node completion alone does not detect silent hallucination.",
                "findings": [
                    "Redundant multi-miner fan-out catches divergent completions",
                    "Semantic consensus + rubric scoring isolates Byzantine outliers",
                    "OpenMinion 0.1.25 CortensorProvider requires parallel fan-out patch for concurrent PoI",
                ],
                "citations": ["CORTENSOR-POI-SPEC", "openminion/adapter.py#L315", "openminion/adapter.py#L823"],
            },
        },
        {
            "node_id": "cor-miner-eu2",
            "region": "eu-central-1",
            "latency_ms": 640,
            "attempts": 1,
            "urn_retry_recovered": False,
            "payload": {
                "verdict": "VERIFIED_WITH_CAVEATS",
                "confidence": 0.93,
                "summary": "Proof-of-Inference relies on redundant multi-node execution and semantic consensus checks because a single miner cannot guarantee truthfulness.",
                "findings": [
                    "Multi-node fan-out exposes hallucinating or drifted miners",
                    "Consensus matrix and rubric scores isolate Byzantine outliers",
                    "Upstream OpenMinion CortensorProvider executes sessions sequentially",
                ],
                "citations": ["CORTENSOR-POI-SPEC", "openminion/adapter.py#L315"],
            },
        },
        {
            "node_id": "cor-miner-us4",
            "region": "us-east-2",
            "latency_ms": 710,
            "attempts": 2,
            "urn_retry_recovered": True,
            "payload": {
                "verdict": "VERIFIED_WITH_CAVEATS",
                "confidence": 0.92,
                "summary": "Verified: Cortensor PoI combines redundant multi-miner inference with semantic consensus and rubric evaluation to filter silent hallucinations.",
                "findings": [
                    "Single-node inference is vulnerable to silent drift",
                    "Redundant multi-node consensus detects Byzantine outliers",
                    "Parallel session fan-out improves verifier latency vs sequential polling",
                ],
                "citations": ["CORTENSOR-POI-SPEC", "openminion/adapter.py#L823"],
            },
        },
        {
            "node_id": "cor-miner-jp3",
            "region": "ap-northeast-1",
            "latency_ms": 622,
            "attempts": 1,
            "urn_retry_recovered": False,
            "payload": {
                "verdict": "VERIFIED_WITH_CAVEATS",
                "confidence": 0.94,
                "summary": "Cortensor PoI verification depends on multi-node redundant inference and semantic consensus scoring to flag hallucinating outliers.",
                "findings": [
                    "Multi-miner redundancy protects against single-node hallucination",
                    "Consensus matrix + rubric grading flags outlier nodes",
                    "OpenMinion 0.1.25 adapter needs URL mode and parallel fan-out fixes",
                ],
                "citations": ["CORTENSOR-POI-SPEC", "openminion/adapter.py#L315", "openminion/adapter.py#L823"],
            },
        },
        {
            "node_id": "cor-miner-rogue9",
            "region": "sa-east-1",
            "latency_ms": 2340,
            "attempts": 1,
            "urn_retry_recovered": False,
            "payload": {
                "verdict": "REJECTED",
                "confidence": 0.41,
                "summary": "Single node inference is always deterministic and never needs consensus verification or citations.",
                "findings": ["Consensus is unnecessary overhead"],
                "citations": [],
            },
        },
    ]


class CortensorClient:
    """Multi-node Cortensor inference client supporting live & deterministic offline modes."""

    def __init__(self, config: Optional[CortensorConfig] = None) -> None:
        self.config = config or CortensorConfig.from_env()
        self.normalized_url = normalize_cortensor_base_url(self.config.api_url)
        self.resolved_api_mode = resolve_cortensor_api_mode(
            configured_mode=self.config.api_mode,
            base_url=self.normalized_url,
        )

    def resolve_endpoint_url(self) -> str:
        base = self.normalized_url.rstrip("/")
        if self.resolved_api_mode == "cortensor_completion":
            return base if base.lower().endswith("/completions") else f"{base}/completions"
        if base.lower().endswith("/chat/completions"):
            return base
        if base.lower().endswith("/completions"):
            base = base[: -len("/completions")]
        return f"{base}/chat/completions"

    def healthcheck(self, *, probe_network: bool = False) -> Dict[str, Any]:
        """Real config & optional HTTP healthcheck (replaces upstream stub)."""
        issues: List[str] = []
        if self.resolved_api_mode == "cortensor_completion" and not self.config.session_ids:
            issues.append("cortensor_completion mode requires at least one positive session_id")
        if self.config.effective_execution_mode == "live" and not self.config.api_key:
            issues.append("CORTENSOR_API_KEY is missing for live mode")

        network_probe: Dict[str, Any] = {"probed": False}
        if probe_network and self.config.effective_execution_mode == "live":
            parsed = urlparse(self.normalized_url)
            probe_url = f"{parsed.scheme}://{parsed.netloc}/health"
            req = urlrequest.Request(
                probe_url,
                headers={"Accept": "application/json", "User-Agent": "cortensor-openminion-verifier/0.1"},
                method="GET",
            )
            t0 = time.perf_counter()
            try:
                with urlrequest.urlopen(req, timeout=5) as resp:
                    network_probe = {
                        "probed": True,
                        "url": probe_url,
                        "http_status": resp.status,
                        "latency_ms": int((time.perf_counter() - t0) * 1000),
                        "reachable": 200 <= resp.status < 400,
                    }
            except Exception as exc:
                network_probe = {
                    "probed": True,
                    "url": probe_url,
                    "reachable": False,
                    "error": str(exc),
                }
                issues.append(f"Health endpoint unreachable: {exc}")

        return {
            "ok": len(issues) == 0,
            "provider": "cortensor",
            "execution_mode": self.config.effective_execution_mode,
            "api_mode": self.resolved_api_mode,
            "endpoint_url": self.resolve_endpoint_url(),
            "model": self.config.model,
            "session_pool_size": len(self.config.session_ids),
            "parallel_requests": self.config.session_parallel_requests,
            "max_tokens": self.config.max_tokens,
            "network_probe": network_probe,
            "issues": issues,
        }

    def query_nodes_parallel(
        self,
        *,
        prompt: str,
        system_prompt: str,
        scenario_id: str = "cortensor_poi_grounding",
        node_count: int = 5,
    ) -> List[NodeInferenceResult]:
        """Fan out a PoI verification prompt across `N` Cortensor nodes in parallel."""
        selected_sessions = list(self.config.session_ids[: max(1, node_count)])
        while len(selected_sessions) < node_count:
            selected_sessions.append(selected_sessions[-1] + 1)

        if self.config.effective_execution_mode == "offline":
            return self._simulate_parallel_nodes(
                prompt=prompt,
                scenario_id=scenario_id,
                session_ids=selected_sessions,
            )

        max_workers = max(
            1, min(self.config.session_parallel_requests, len(selected_sessions))
        )
        results: List[NodeInferenceResult] = []
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {
                pool.submit(
                    self._query_live_node,
                    prompt=prompt,
                    system_prompt=system_prompt,
                    session_id=sid,
                    idx=idx,
                ): idx
                for idx, sid in enumerate(selected_sessions)
            }
            ordered: Dict[int, NodeInferenceResult] = {}
            for fut in as_completed(futures):
                idx = futures[fut]
                ordered[idx] = fut.result()
            for idx in sorted(ordered):
                results.append(ordered[idx])
        return results

    def _simulate_parallel_nodes(
        self,
        *,
        prompt: str,
        scenario_id: str,
        session_ids: List[int],
    ) -> List[NodeInferenceResult]:
        profiles = _offline_node_profiles(scenario_id)
        results: List[NodeInferenceResult] = []
        for idx, sid in enumerate(session_ids):
            profile = profiles[idx % len(profiles)]
            payload_obj = dict(profile["payload"])
            raw_text = json.dumps(payload_obj, ensure_ascii=True)
            digest = hashlib.sha256(f"{scenario_id}:{sid}:{prompt}".encode("utf-8")).hexdigest()[:16]
            results.append(
                NodeInferenceResult(
                    node_id=profile["node_id"],
                    session_id=sid,
                    region=profile["region"],
                    model=self.config.model,
                    api_mode=self.resolved_api_mode,
                    output_text=raw_text,
                    parsed_json=payload_obj,
                    latency_ms=int(profile["latency_ms"]),
                    attempts=int(profile["attempts"]),
                    urn_retry_recovered=bool(profile["urn_retry_recovered"]),
                    prompt_tokens=max(48, len(prompt.split()) * 2),
                    completion_tokens=max(40, len(raw_text.split()) * 2),
                    task_hash=f"0x{digest}",
                    raw_meta={
                        "mode": "offline_deterministic_replay",
                        "precommit_verified": True,
                        "empty_urn_recovered": bool(profile["urn_retry_recovered"]),
                    },
                )
            )
        return results

    def _query_live_node(
        self,
        *,
        prompt: str,
        system_prompt: str,
        session_id: int,
        idx: int,
    ) -> NodeInferenceResult:
        endpoint = self.resolve_endpoint_url()
        node_id = f"cor-live-s{session_id}"
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "cortensor-openminion-verifier/0.1",
        }
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"

        if self.resolved_api_mode == "cortensor_completion":
            body: Dict[str, Any] = {
                "model": self.config.model,
                "session_id": int(session_id),
                "prompt": f"System instruction:\n{system_prompt}\n\nuser: {prompt}\n\nassistant:",
                "max_tokens": int(self.config.max_tokens),
                "temperature": float(self.config.temperature),
                "stream": False,
                "timeout": int(self.config.timeout_seconds),
                "precommit_timeout": int(self.config.precommit_timeout_seconds),
                "client_reference": f"openminion-verifier-{session_id}-{idx}",
            }
        else:
            body = {
                "model": self.config.model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": prompt},
                ],
                "max_tokens": int(self.config.max_tokens),
                "temperature": float(self.config.temperature),
            }

        started = time.perf_counter()
        attempts = 0
        urn_recovered = False
        last_err: Optional[ProviderError] = None
        response_json: Dict[str, Any] = {}

        for attempt in range(1, 4):
            attempts = attempt
            req = urlrequest.Request(
                endpoint,
                data=json.dumps(body).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            try:
                with urlrequest.urlopen(req, timeout=self.config.timeout_seconds) as resp:
                    raw_bytes = resp.read().decode("utf-8")
                    response_json = json.loads(raw_bytes)
            except urlerror.HTTPError as exc:
                code = "AUTH_ERROR" if exc.code in (401, 403) else (
                    "RATE_LIMITED" if exc.code == 429 else "PROVIDER_ERROR"
                )
                last_err = ProviderError(code, f"HTTP {exc.code} from {endpoint}")
                if code == "RATE_LIMITED" and attempt < 3:
                    time.sleep(0.5 * attempt)
                    continue
                break
            except Exception as exc:
                last_err = ProviderError("TIMEOUT", f"Transport failure: {exc}")
                if attempt < 3:
                    time.sleep(0.5 * attempt)
                    continue
                break

            text = self._extract_response_text(response_json)
            if text:
                if attempt > 1:
                    urn_recovered = True
                parsed = self._try_parse_json(text)
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                usage = response_json.get("usage") or {}
                digest = hashlib.sha256(f"{session_id}:{text}".encode("utf-8")).hexdigest()[:16]
                return NodeInferenceResult(
                    node_id=node_id,
                    session_id=session_id,
                    region="cortensor-network",
                    model=str(response_json.get("model") or self.config.model),
                    api_mode=self.resolved_api_mode,
                    output_text=text,
                    parsed_json=parsed,
                    latency_ms=elapsed_ms,
                    attempts=attempts,
                    urn_retry_recovered=urn_recovered,
                    prompt_tokens=int(usage.get("prompt_tokens") or 0),
                    completion_tokens=int(usage.get("completion_tokens") or 0),
                    task_hash=f"0x{digest}",
                    raw_meta={"mode": "live", "endpoint": endpoint},
                )

            last_err = classify_empty_cortensor_response(response_json)
            if last_err.details.get("retryable") and attempt < 3:
                time.sleep(0.5 * attempt)
                continue
            break

        elapsed_ms = int((time.perf_counter() - started) * 1000)
        return NodeInferenceResult(
            node_id=node_id,
            session_id=session_id,
            region="cortensor-network",
            model=self.config.model,
            api_mode=self.resolved_api_mode,
            output_text="",
            parsed_json=None,
            latency_ms=elapsed_ms,
            attempts=attempts,
            urn_retry_recovered=False,
            error_code=last_err.code if last_err else "PROVIDER_ERROR",
            error_message=last_err.message if last_err else "Unknown Cortensor error",
            raw_meta={"mode": "live", "endpoint": endpoint},
        )

    @staticmethod
    def _extract_response_text(payload: Mapping[str, Any]) -> str:
        choices = payload.get("choices")
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            first = choices[0]
            msg = first.get("message")
            if isinstance(msg, dict) and isinstance(msg.get("content"), str) and msg["content"].strip():
                return msg["content"].strip()
            for key in ("text", "output_text"):
                val = first.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
        for key in ("output_text", "text"):
            val = payload.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
        return ""

    @staticmethod
    def _try_parse_json(text: str) -> Optional[Dict[str, Any]]:
        try:
            obj = json.loads(text)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass
        decoder = json.JSONDecoder()
        found: List[Dict[str, Any]] = []
        idx = 0
        while idx < len(text):
            if text[idx] != "{":
                idx += 1
                continue
            try:
                obj, end = decoder.raw_decode(text[idx:])
                if isinstance(obj, dict):
                    found.append(obj)
                idx += max(end, 1)
            except json.JSONDecodeError:
                idx += 1
        return found[-1] if found else None
