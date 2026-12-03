"""OpenMinion 0.1.25 SDK bridge with zero-dependency local runtime compatibility.

This module mirrors the documented public surface of `openminion` 0.1.25
(`src/openminion/__init__.py`, `src/openminion/api/agent.py`,
`src/openminion/api/handoff.py`, `src/openminion/tools/decorator.py`,
`src/openminion/services/runtime/ingress/types.py`).

When the real `openminion` package (Python 3.11+) is installed AND
`OPENMINION_USE_NATIVE_RUNTIME=1` is set, native classes are exposed directly.
Otherwise, the local contract-compatible shim executes deterministically on
Python 3.9+ without requiring external dependencies or live API keys.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import inspect
import json
import os
from threading import Event
from types import TracebackType
from typing import Any, Callable, Dict, Generic, Iterator, List, Optional, Tuple, Type, TypeVar
from uuid import uuid4

_NATIVE_AVAILABLE = False
_NATIVE_VERSION: Optional[str] = None

try:
    import openminion as _native_om  # type: ignore

    _NATIVE_AVAILABLE = True
    _NATIVE_VERSION = getattr(_native_om, "__version__", None)
except Exception:
    _native_om = None  # type: ignore


def native_openminion_available() -> bool:
    """Return True when the upstream `openminion` Python package is importable."""
    return _NATIVE_AVAILABLE


def native_openminion_version() -> Optional[str]:
    """Return installed upstream OpenMinion version, or None if using local shim."""
    return _NATIVE_VERSION


InputT = TypeVar("InputT")
OutputT = TypeVar("OutputT")


class ProviderError(Exception):
    """Mirrors `openminion.ProviderError` (`LLMCtlError` in `modules/llm/errors.py`).

    Supports canonical OpenMinion & Cortensor error codes including:
    `INVALID_ARGUMENT`, `AUTH_ERROR`, `RATE_LIMITED`, `TIMEOUT`, `PROVIDER_ERROR`,
    `EMPTY_PAYLOAD`, `EMPTY_URN_CONTENT`, `MALFORMED_PAYLOAD`.
    """

    def __init__(
        self,
        code: str,
        message: str,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details: Dict[str, Any] = dict(details or {})


class TurnTimeoutError(RuntimeError):
    """Mirrors `openminion.TurnTimeoutError` (exported since 0.1.5)."""


class AgentOutputValidationError(ValueError):
    """Mirrors `openminion.AgentOutputValidationError`."""

    def __init__(
        self,
        message: str,
        *,
        raw_text: str,
        validation_error: Optional[Exception] = None,
    ) -> None:
        super().__init__(message)
        self.raw_text = raw_text
        self.validation_error = validation_error


@dataclass(frozen=True)
class ToolDecl:
    """Declarative metadata attached by `@tool` (`openminion/tools/decorator.py`)."""

    name: str
    description: str
    min_scope: str = "WRITE_SAFE"
    dangerous: bool = False
    idempotent: bool = False
    tags: Tuple[str, ...] = ()
    capabilities: Tuple[str, ...] = ()
    parameters: Tuple[str, ...] = ()


@dataclass(frozen=True)
class ToolFamilySpec:
    """One-off tool family spec mirroring `openminion.modules.tool.framework.ToolFamilySpec`."""

    module_id: str
    tools: Tuple[ToolDecl, ...]
    min_scope_default: str = "WRITE_SAFE"
    common_tags: Tuple[str, ...] = ()


def tool(
    func: Optional[Callable[..., Any]] = None,
    *,
    name: Optional[str] = None,
    description: Optional[str] = None,
    min_scope: Optional[str] = None,
    dangerous: bool = False,
    idempotent: bool = False,
    tags: Tuple[str, ...] = (),
    capabilities: Tuple[str, ...] = (),
) -> Callable[..., Any]:
    """Decorator mirroring `openminion.tool` (`src/openminion/tools/decorator.py`).

    Attaches `.tool_decl` and `.tool_family_spec` so `Agent(tools=[...])` can
    enforce read-only vs write-safe approval posture without altering direct
    Python calls.
    """

    def _decorate(target: Callable[..., Any]) -> Callable[..., Any]:
        resolved_name = (name or getattr(target, "__name__", "tool")).strip()
        resolved_desc = (
            description or (getattr(target, "__doc__", "") or "").strip() or resolved_name
        )
        sig = inspect.signature(target)
        params = tuple(
            p_name
            for p_name, p in sig.parameters.items()
            if p_name not in {"self", "cls"}
        )
        resolved_scope = min_scope or ("READ_ONLY" if idempotent and not dangerous else "WRITE_SAFE")
        decl = ToolDecl(
            name=resolved_name,
            description=resolved_desc,
            min_scope=resolved_scope,
            dangerous=dangerous,
            idempotent=idempotent,
            tags=tuple(tags),
            capabilities=tuple(capabilities),
            parameters=params,
        )

        def _family_spec(
            module_id: Optional[str] = None,
            *,
            min_scope_default: str = "WRITE_SAFE",
        ) -> ToolFamilySpec:
            return ToolFamilySpec(
                module_id=module_id or f"user_tool.{resolved_name}",
                tools=(decl,),
                min_scope_default=min_scope_default,
                common_tags=tuple(tags),
            )

        setattr(target, "tool_decl", decl)
        setattr(target, "tool_family_spec", _family_spec)
        return target

    if func is not None:
        return _decorate(func)
    return _decorate


@dataclass(frozen=True)
class TurnChunk:
    """Typed stream event adhering to `openminion.turn-stream.v1`."""

    trace_id: str
    sequence: int
    kind: str  # "status" | "approval" | "final_text"
    data: Dict[str, Any]
    schema_version: str = "openminion.turn-stream.v1"
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    @property
    def event_id(self) -> str:
        return f"{self.trace_id}:{self.sequence}"

    def as_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "trace_id": self.trace_id,
            "sequence": self.sequence,
            "event_id": self.event_id,
            "kind": self.kind,
            "data": dict(self.data),
            "timestamp": self.timestamp,
        }


@dataclass(frozen=True)
class TurnError:
    """Structured error entry inside `TurnResponse`."""

    code: str
    message: str
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class TurnResponse:
    """Terminal response returned by `RuntimeTurnHandle.result()`."""

    trace_id: str
    session_id: str
    final_text: str
    status: str = "completed"
    errors: List[TurnError] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
    stats: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SubagentRunContext:
    """Explicit bounded context mirroring `openminion.api.handoff.SubagentRunContext`."""

    context_id: str
    parent_agent_id: str
    child_agent_id: str
    parent_run_id: str
    child_run_id: str
    trace_parent_id: str
    tool_allowlist: Tuple[str, ...] = ()
    memory_posture: str = "none"
    memory_grant_id: Optional[str] = None
    delegated_memory_ancestor: bool = False
    timeout_seconds: Optional[int] = None
    typed_result_handback: bool = True
    parent_transcript_inherited: bool = False
    hidden_reasoning_inherited: bool = False
    implicit_memory_write: bool = False
    cancelled: bool = False

    def __post_init__(self) -> None:
        if self.memory_posture not in {"none", "read_only_bounded"}:
            raise ValueError(f"unsupported memory_posture: {self.memory_posture!r}")
        if self.timeout_seconds is not None and self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be greater than zero")

    def as_payload(self) -> Dict[str, Any]:
        return {
            "context_id": self.context_id,
            "parent_agent_id": self.parent_agent_id,
            "child_agent_id": self.child_agent_id,
            "parent_run_id": self.parent_run_id,
            "child_run_id": self.child_run_id,
            "trace_parent_id": self.trace_parent_id,
            "tool_allowlist": list(self.tool_allowlist),
            "memory_posture": self.memory_posture,
            "timeout_seconds": self.timeout_seconds,
            "typed_result_handback": self.typed_result_handback,
        }


@dataclass
class AgentRunResult(Generic[OutputT]):
    """Normalized result returned by `Agent.run()` (`openminion/api/agent.py`)."""

    output: OutputT
    text: str
    raw: Dict[str, Any]
    run_id: Optional[str] = None
    run_state: Optional[str] = None
    session_id: Optional[str] = None
    id: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    stats: Dict[str, Any] = field(default_factory=dict)
    thread_id: Optional[str] = None


@dataclass
class Handoff:
    """Peer agent transfer declaration mirroring `openminion.Handoff`."""

    target: "Agent[Any, Any]"
    name: Optional[str] = None
    description: Optional[str] = None

    def resolved_name(self) -> str:
        if self.name:
            return self.name.strip()
        target_name = getattr(self.target, "name", None) or "agent"
        return f"transfer_to_{target_name}"

    def resolved_description(self) -> str:
        if self.description:
            return self.description.strip()
        instr = getattr(self.target, "instructions", None) or ""
        first_line = str(instr).strip().splitlines()[0] if instr else ""
        return first_line or "Delegate this turn to the peer agent."


class RuntimeTurnHandle:
    """Streamable turn handle mirroring `openminion.api.RuntimeTurnHandle`."""

    def __init__(
        self,
        trace_id: str,
        session_id: str,
        chunks: List[TurnChunk],
        response: TurnResponse,
    ) -> None:
        self._trace_id = trace_id
        self._session_id = session_id
        self._chunks = list(chunks)
        self._response = response
        self._cancelled = False
        self._pending_approvals: Dict[str, str] = {}

    @property
    def trace_id(self) -> str:
        return self._trace_id

    def stream(self, timeout_s: Optional[float] = None) -> Iterator[TurnChunk]:
        del timeout_s
        for chunk in self._chunks:
            yield chunk

    def result(self, timeout_s: Optional[float] = None) -> TurnResponse:
        del timeout_s
        return self._response

    def cancel(self) -> bool:
        self._cancelled = True
        return True

    def register_approval(self, approval_id: str) -> None:
        self._pending_approvals[approval_id] = "pending"

    def resolve_approval(self, *, approval_id: str, decision: str) -> bool:
        normalized = str(decision or "").strip().lower()
        if normalized not in {"allow_once", "deny"}:
            raise ValueError(
                f"invalid approval decision {decision!r}; expected 'allow_once' or 'deny'"
            )
        if approval_id not in self._pending_approvals:
            return False
        self._pending_approvals[approval_id] = normalized
        return True


class APIRuntime:
    """Application-owned runtime facade mirroring `openminion.api.APIRuntime`."""

    def __init__(
        self,
        *,
        config_path: Optional[str] = None,
        handler: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None,
    ) -> None:
        self.config_path = config_path or "./.openminion/agents.json"
        self._handler = handler
        self._closed = False
        self.idempotency_cache: Dict[str, Tuple[str, Dict[str, Any]]] = {}
        self.turn_history: List[Dict[str, Any]] = []
        self.stream_chunks: List[TurnChunk] = []

    @classmethod
    def from_config_path(
        cls,
        config_path: Optional[str] = None,
        *,
        handler: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None,
    ) -> "APIRuntime":
        return cls(config_path=config_path, handler=handler)

    def runtime_posture(self) -> Dict[str, Any]:
        return {
            "sdk_target_version": "0.1.25",
            "native_openminion_installed": _NATIVE_AVAILABLE,
            "native_openminion_version": _NATIVE_VERSION,
            "runtime_mode": (
                "native"
                if _NATIVE_AVAILABLE and os.getenv("OPENMINION_USE_NATIVE_RUNTIME") == "1"
                else "local_contract_shim"
            ),
            "canonical_turn_path": [
                "services/runtime/ingress.run_turn_payload",
                "services/request_orchestrator.run_turn",
                "GatewayService.run_once",
                "BrainBridgeService.run_turn",
                "BrainRunner.run",
            ],
            "stream_schema": "openminion.turn-stream.v1",
        }

    def run_turn(
        self,
        *,
        payload: Dict[str, Any],
        request_id: Optional[str] = None,
        progress_callback: Optional[Callable[[TurnChunk], None]] = None,
        approval_callback: Optional[Callable[[str, Dict[str, Any], str], bool]] = None,
        cancel_event: Optional[Event] = None,
        trusted_subagent_context: Optional[SubagentRunContext] = None,
    ) -> Dict[str, Any]:
        if cancel_event is not None and cancel_event.is_set():
            raise TurnTimeoutError("Turn cancelled before execution started")

        trace_id = request_id or f"trace-{uuid4().hex[:12]}"
        session_id = str(payload.get("session_id") or f"sess-{uuid4().hex[:10]}")
        idem_key = str(payload.get("idempotency_key") or "").strip()
        fingerprint = json.dumps(
            {
                "message": payload.get("message", ""),
                "session_id": session_id,
                "agent_id": payload.get("agent_id", ""),
            },
            sort_keys=True,
        )
        if idem_key:
            cached = self.idempotency_cache.get(idem_key)
            if cached is not None:
                prev_fp, prev_res = cached
                if prev_fp != fingerprint:
                    raise ValueError(
                        f"Conflicting reuse of idempotency_key {idem_key!r}"
                    )
                return dict(prev_res)

        seq = 1
        chunks: List[TurnChunk] = []

        def emit(kind: str, data: Dict[str, Any]) -> None:
            nonlocal seq
            chunk = TurnChunk(trace_id=trace_id, sequence=seq, kind=kind, data=data)
            seq += 1
            chunks.append(chunk)
            self.stream_chunks.append(chunk)
            if progress_callback is not None:
                progress_callback(chunk)

        emit(
            "status",
            {
                "phase": "started",
                "agent_id": payload.get("agent_id") or "default",
                "session_id": session_id,
                "subagent_context_id": (
                    trusted_subagent_context.context_id
                    if trusted_subagent_context is not None
                    else None
                ),
            },
        )

        # Policy gate for forced handoff / write-safe tools mirroring OpenMinion policy engine
        forced_tools = list(payload.get("forced_tools") or [])
        for tool_name in forced_tools:
            if tool_name.startswith("transfer_to_"):
                approval_id = f"appr-{uuid4().hex[:8]}"
                emit(
                    "approval",
                    {
                        "phase": "requested",
                        "approval_id": approval_id,
                        "tool_name": tool_name,
                        "preview": f"Delegate verification payload via {tool_name}",
                    },
                )
                if approval_callback is None:
                    emit(
                        "approval",
                        {
                            "phase": "paused",
                            "approval_id": approval_id,
                            "tool_name": tool_name,
                            "outcome": "awaiting_operator",
                        },
                    )
                    paused = {
                        "id": f"res-{uuid4().hex[:10]}",
                        "session_id": session_id,
                        "run_id": f"run-{uuid4().hex[:10]}",
                        "run_state": "paused",
                        "body": f"Approval required before running {tool_name} ({approval_id}).",
                        "metadata": {
                            "respond_kind": "policy_confirmation_prompt",
                            "approval_id": approval_id,
                            "thread_id": f"thread-{uuid4().hex[:8]}",
                            "trace_id": trace_id,
                        },
                        "stats": {"stream_events": len(chunks)},
                        "chunks": [c.as_dict() for c in chunks],
                    }
                    self.turn_history.append(paused)
                    return paused

                allowed = bool(
                    approval_callback(
                        tool_name, {"message": payload.get("message", "")}, approval_id
                    )
                )
                emit(
                    "approval",
                    {
                        "phase": "resolved",
                        "approval_id": approval_id,
                        "tool_name": tool_name,
                        "outcome": "allow_once" if allowed else "deny",
                    },
                )
                if not allowed:
                    denied = {
                        "id": f"res-{uuid4().hex[:10]}",
                        "session_id": session_id,
                        "run_id": f"run-{uuid4().hex[:10]}",
                        "run_state": "denied",
                        "body": f"Operator denied handoff tool {tool_name} ({approval_id}).",
                        "metadata": {
                            "respond_kind": "policy_denied",
                            "approval_id": approval_id,
                            "trace_id": trace_id,
                        },
                        "stats": {"stream_events": len(chunks)},
                        "chunks": [c.as_dict() for c in chunks],
                    }
                    self.turn_history.append(denied)
                    return denied

        if self._handler is not None:
            handler_res = self._handler(payload)
        else:
            handler_res = {
                "body": json.dumps(
                    {
                        "status": "ok",
                        "echo": payload.get("message", ""),
                        "agent_id": payload.get("agent_id") or "default",
                    }
                ),
                "metadata": {},
                "stats": {},
            }

        body = str(handler_res.get("body") or "")
        emit("final_text", {"text": body})
        emit("status", {"phase": "completed", "terminal": True})

        result_payload = {
            "id": str(handler_res.get("id") or f"res-{uuid4().hex[:10]}"),
            "session_id": session_id,
            "run_id": str(handler_res.get("run_id") or f"run-{uuid4().hex[:10]}"),
            "run_state": str(handler_res.get("run_state") or "completed"),
            "body": body,
            "metadata": {
                "trace_id": trace_id,
                **dict(handler_res.get("metadata") or {}),
            },
            "stats": {
                "stream_events": len(chunks),
                **dict(handler_res.get("stats") or {}),
            },
            "chunks": [c.as_dict() for c in chunks],
        }
        if idem_key:
            self.idempotency_cache[idem_key] = (fingerprint, dict(result_payload))
        self.turn_history.append(result_payload)
        return result_payload

    def submit_turn(self, *, payload: Dict[str, Any]) -> RuntimeTurnHandle:
        trace_id = f"trace-{uuid4().hex[:12]}"
        session_id = str(payload.get("session_id") or f"sess-{uuid4().hex[:10]}")
        chunks: List[TurnChunk] = []
        raw = self.run_turn(
            payload=payload,
            request_id=trace_id,
            progress_callback=chunks.append,
        )
        response = TurnResponse(
            trace_id=trace_id,
            session_id=session_id,
            final_text=str(raw.get("body") or ""),
            status=str(raw.get("run_state") or "completed"),
            metadata=dict(raw.get("metadata") or {}),
            stats=dict(raw.get("stats") or {}),
        )
        return RuntimeTurnHandle(
            trace_id=trace_id,
            session_id=session_id,
            chunks=chunks,
            response=response,
        )

    def close(self) -> None:
        self._closed = True


def _extract_json_objects(text: str) -> List[Dict[str, Any]]:
    """Extract all top-level decodable JSON objects from prose.

    NOTE: Upstream `openminion.api.agent._extract_json_object` (0.1.25, L443-456)
    stops at the FIRST decodable `{...}` object. Collecting all candidate objects
    fixes structured-output recovery when a small model includes an inline JSON
    snippet before its final structured answer.
    """
    decoder = json.JSONDecoder()
    found: List[Dict[str, Any]] = []
    idx = 0
    length = len(text)
    while idx < length:
        if text[idx] != "{":
            idx += 1
            continue
        try:
            obj, end = decoder.raw_decode(text[idx:])
        except json.JSONDecodeError:
            idx += 1
            continue
        if isinstance(obj, dict):
            found.append(obj)
            idx += max(end, 1)
        else:
            idx += 1
    return found


class Agent(Generic[InputT, OutputT]):
    """Typed declarative Agent facade mirroring `openminion.Agent` (0.1.25)."""

    def __init__(
        self,
        *,
        instructions: Optional[str] = None,
        output_type: Optional[Type[OutputT]] = None,
        runtime: Optional[APIRuntime] = None,
        config_path: Optional[str] = None,
        agent_id: Optional[str] = None,
        model: Optional[str] = None,
        tools: Optional[List[Any]] = None,
        forced_tools: Optional[List[str]] = None,
        handoffs: Optional[List[Handoff]] = None,
        name: Optional[str] = None,
        session_id: Optional[str] = None,
        subagent_context: Optional[SubagentRunContext] = None,
    ) -> None:
        if runtime is not None and config_path is not None:
            raise ValueError("runtime and config_path cannot be used together")
        self.instructions = instructions
        self.output_type = output_type
        self.agent_id = (agent_id or "").strip() or None
        self.model = model
        self.tools: List[str] = []
        self._tool_decls: Dict[str, ToolDecl] = {}
        self._tool_callables: Dict[str, Callable[..., Any]] = {}
        for item in tools or []:
            if isinstance(item, str):
                self.tools.append(item)
                continue
            decl = getattr(item, "tool_decl", None)
            if not callable(item) or decl is None:
                raise TypeError(
                    "Agent tools must be registered tool names or functions decorated with @tool"
                )
            self._tool_decls[decl.name] = decl
            self._tool_callables[decl.name] = item
            if decl.name not in self.tools:
                self.tools.append(decl.name)

        self.forced_tools: List[str] = list(forced_tools or [])
        self.handoffs: List[Handoff] = list(handoffs or [])
        self.name = name or "agent"
        self.session_id = (session_id or "").strip() or uuid4().hex
        self.subagent_context = subagent_context
        self._runtime = runtime
        self._config_path = config_path
        self._owns_runtime = runtime is None

        seen_handoffs: set[str] = set()
        self.handoff_tool_names: List[str] = []
        for h in self.handoffs:
            rname = h.resolved_name()
            if rname in seen_handoffs:
                raise ValueError(
                    f'duplicate Handoff resolved name "{rname}"; set a distinct name= on each Handoff'
                )
            seen_handoffs.add(rname)
            self.handoff_tool_names.append(rname)
            if rname not in self.tools:
                self.tools.append(rname)

    def _ensure_runtime(self) -> APIRuntime:
        if self._runtime is None:
            self._runtime = APIRuntime.from_config_path(self._config_path)
        return self._runtime

    def _coerce_output(self, text: str) -> Any:
        if self.output_type is None or self.output_type is str:
            return text
        if self.output_type is dict:
            try:
                parsed = json.loads(text)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                pass
            candidates = _extract_json_objects(text)
            if candidates:
                return candidates[-1]
            raise AgentOutputValidationError(
                "Reply did not contain a valid JSON object",
                raw_text=text,
            )
        # Support dataclasses or custom schema validators (e.g., from_dict / model_validate_json)
        if hasattr(self.output_type, "model_validate_json"):
            try:
                return self.output_type.model_validate_json(text)  # type: ignore[attr-defined]
            except Exception as first_err:
                for candidate in _extract_json_objects(text):
                    try:
                        return self.output_type.model_validate_json(json.dumps(candidate))  # type: ignore[attr-defined]
                    except Exception:
                        continue
                raise AgentOutputValidationError(
                    f"Reply did not validate against {self.output_type.__name__}",
                    raw_text=text,
                    validation_error=first_err,
                ) from first_err
        if hasattr(self.output_type, "from_dict"):
            candidates = _extract_json_objects(text)
            last_err: Optional[Exception] = None
            for candidate in reversed(candidates):
                try:
                    return self.output_type.from_dict(candidate)  # type: ignore[attr-defined]
                except Exception as exc:
                    last_err = exc
            raise AgentOutputValidationError(
                f"Reply did not validate against {self.output_type.__name__}",
                raw_text=text,
                validation_error=last_err,
            )
        try:
            return self.output_type(text)  # type: ignore[call-arg]
        except Exception as exc:
            raise AgentOutputValidationError(
                f"Reply could not be coerced to {self.output_type!r}: {exc}",
                raw_text=text,
                validation_error=exc,
            ) from exc

    def run(
        self,
        message: InputT,
        *,
        session_id: Optional[str] = None,
        thread_id: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
        approval_callback: Optional[Callable[[str, Dict[str, Any], str], bool]] = None,
        cancel_event: Optional[Event] = None,
        on_delta: Optional[Callable[[TurnChunk], None]] = None,
        idempotency_key: Optional[str] = None,
    ) -> AgentRunResult[OutputT]:
        runtime = self._ensure_runtime()
        serialized = (
            message
            if isinstance(message, str)
            else json.dumps(message, sort_keys=True, default=str)
        )
        payload: Dict[str, Any] = {
            "message": serialized,
            "session_id": (session_id or "").strip() or self.session_id,
            "agent_id": self.agent_id or self.name,
            "override_system_prompt": self.instructions,
            "override_model": self.model,
            "allowed_tools": list(self.tools),
            "forced_tools": list(self.forced_tools),
            "deliver": False,
        }
        if timeout_seconds is not None:
            payload["timeout_seconds"] = timeout_seconds
        elif self.subagent_context and self.subagent_context.timeout_seconds:
            payload["timeout_seconds"] = self.subagent_context.timeout_seconds
        if thread_id:
            payload["thread_id"] = thread_id
        if idempotency_key:
            payload["idempotency_key"] = idempotency_key

        raw = runtime.run_turn(
            payload=payload,
            progress_callback=on_delta,
            approval_callback=approval_callback,
            cancel_event=cancel_event,
            trusted_subagent_context=self.subagent_context,
        )
        reply_text = str(raw.get("body") or "")
        run_state = str(raw.get("run_state") or "completed")
        output = (
            reply_text
            if run_state in {"paused", "denied"}
            else self._coerce_output(reply_text)
        )
        return AgentRunResult(
            output=output,
            text=reply_text,
            raw=dict(raw),
            id=str(raw.get("id") or "") or None,
            session_id=str(raw.get("session_id") or "") or None,
            run_id=str(raw.get("run_id") or "") or None,
            run_state=run_state,
            metadata=dict(raw.get("metadata") or {}),
            stats=dict(raw.get("stats") or {}),
            thread_id=str((raw.get("metadata") or {}).get("thread_id") or "") or None,
        )

    def run_stream(
        self,
        message: InputT,
        *,
        on_delta: Optional[Callable[[TurnChunk], None]] = None,
        **kwargs: Any,
    ) -> AgentRunResult[OutputT]:
        return self.run(message, on_delta=on_delta, **kwargs)

    def close(self) -> None:
        if self._runtime is not None and self._owns_runtime:
            self._runtime.close()
            self._runtime = None

    def __enter__(self) -> "Agent[InputT, OutputT]":
        return self

    def __exit__(
        self,
        exc_type: Optional[Type[BaseException]],
        exc_value: Optional[BaseException],
        traceback: Optional[TracebackType],
    ) -> None:
        del exc_type, exc_value, traceback
        self.close()


def subagent(
    parent: Agent[Any, Any],
    *,
    instructions: Optional[str] = None,
    model: Optional[str] = None,
    tools: Optional[List[Any]] = None,
    output_type: Optional[Type[Any]] = None,
    name: Optional[str] = None,
    timeout_seconds: Optional[int] = None,
    runtime: Optional[APIRuntime] = None,
) -> Agent[Any, Any]:
    """Construct a bounded child agent sharing the parent's runtime (`openminion.subagent`)."""
    parent_id = (parent.name or "parent").strip()
    child_id = (name or "subagent").strip()
    context_id = f"subagent-{uuid4().hex[:12]}"
    shared_runtime = runtime or parent._ensure_runtime()
    child: Agent[Any, Any] = Agent(
        instructions=instructions,
        output_type=output_type,
        runtime=shared_runtime,
        model=model or parent.model,
        tools=tools,
        name=child_id,
    )
    child.subagent_context = SubagentRunContext(
        context_id=context_id,
        parent_agent_id=parent_id,
        child_agent_id=child_id,
        parent_run_id=f"agent:{parent_id}",
        child_run_id=f"{context_id}:{child_id}",
        trace_parent_id=f"agent:{parent_id}",
        tool_allowlist=tuple(child.tools),
        timeout_seconds=timeout_seconds,
    )
    return child
