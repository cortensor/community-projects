"""Surface 1: non-blocking GUI workbench runner backed by OpenMinion."""

from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from openminion.api import APIRuntime, ProviderError, RuntimeTurnHandle, TurnTimeoutError
from openminion.modules.runtime.contracts import TurnChunk

from minion_xray.models import (
    ApprovalDecision,
    WorkbenchTurnRequest,
    WorkbenchTurnResponse,
    WSEvent,
    WSEventType,
)
from minion_xray.runtime.approval_hub import ApprovalHub, ApprovalRequestPayload, utc_now_iso
from minion_xray.runtime.config_bridge import (
    ManagedConfigBridge,
    ManagedRunConfig,
    SettingsStore,
)
from minion_xray.storage.db import TraceStore

logger = logging.getLogger(__name__)

_PAYLOAD_PERMISSION_MODE: dict[str, str] = {
    "ask": "default",
    "read_only": "readonly",
    "workspace_auto": "auto",
}
_FORWARDED_CHUNK_KINDS = frozenset({"status", "approval", "final_text"})


@dataclass(slots=True)
class _ActiveTurn:
    turn_id: str
    run_id: str
    session_id: str
    handle: RuntimeTurnHandle | None = None
    cancel_requested: bool = False


class WorkbenchRunner:
    """Run OpenMinion turns on daemon worker threads and stream them to the GUI."""

    def __init__(
        self,
        *,
        store: TraceStore,
        settings_store: SettingsStore,
        config_bridge: ManagedConfigBridge,
        approval_hub: ApprovalHub,
        emit_event: Callable[[WSEvent], None] | None = None,
        provider_override: str | None = None,
    ) -> None:
        self.store = store
        self.settings_store = settings_store
        self.config_bridge = config_bridge
        self.approval_hub = approval_hub
        self.provider_override = provider_override
        self._emit_event = emit_event
        self._lock = threading.RLock()
        self._active: dict[str, _ActiveTurn] = {}
        self._threads: dict[str, threading.Thread] = {}

    def _emit(self, event_type: WSEventType, run_id: str, payload: dict[str, object]) -> None:
        if self._emit_event is None:
            return
        try:
            event = WSEvent(type=event_type, ts=utc_now_iso(), run_id=run_id, payload=payload)
            self._emit_event(event)
        except Exception:  # noqa: BLE001 - UI callback failure must not kill workers
            logger.warning("Failed to emit %s event", event_type, exc_info=True)

    def _create_runtime(self, cfg: ManagedRunConfig) -> APIRuntime:
        return APIRuntime.from_config_path(
            str(cfg.config_path),
            home_root=str(cfg.home_dir),
            data_root=str(cfg.data_root),
            logging_mode="interactive",
        )

    def start_turn(self, request: WorkbenchTurnRequest) -> WorkbenchTurnResponse:
        """Create the run if needed and launch a turn on a daemon worker thread."""

        requested_run_id = (request.run_id or "").strip() or None
        if requested_run_id and self.store.run_exists(requested_run_id):
            run_id = requested_run_id
            detail = self.store.get_run_detail(run_id)
            existing_session = detail.session_id if detail is not None else ""
            session_id = (
                (request.session_id or "").strip()
                or existing_session
                or f"sess_{uuid.uuid4().hex[:12]}"
            )
        else:
            summary = self.store.create_run(
                title=(request.message.strip()[:80] or "New Session"),
                session_id=(request.session_id or "").strip() or None,
                source="live",
            )
            run_id = summary.run_id
            session_id = summary.session_id
        turn_id = f"turn_{uuid.uuid4().hex[:12]}"
        active = _ActiveTurn(turn_id=turn_id, run_id=run_id, session_id=session_id)
        thread = threading.Thread(
            target=self._run_turn,
            args=(active, request),
            name=f"minion-xray-turn-{turn_id}",
            daemon=True,
        )
        with self._lock:
            self._active[turn_id] = active
            self._threads[turn_id] = thread
        thread.start()
        return WorkbenchTurnResponse(
            turn_id=turn_id, run_id=run_id, session_id=session_id, status="accepted"
        )

    def _build_payload(
        self, active: _ActiveTurn, request: WorkbenchTurnRequest
    ) -> dict[str, object]:
        payload: dict[str, object] = {
            "message": request.message,
            "session_id": active.session_id,
            "idempotency_key": active.turn_id,
            "deliver": False,
            "permission_mode": _PAYLOAD_PERMISSION_MODE[request.permission_mode],
        }
        if request.agent_id:
            payload["agent_id"] = request.agent_id
        if request.resume:
            payload["resume"] = True
        if request.thread_id:
            payload["thread_id"] = request.thread_id
        return payload

    @staticmethod
    def _close_runtime(runtime: APIRuntime | None, turn_id: str) -> None:
        if runtime is not None:
            try:
                runtime.close()
            except Exception:  # noqa: BLE001 - close failures are logged, never fatal
                logger.warning("Failed to close runtime for turn %s", turn_id, exc_info=True)

    def _execute_turn(
        self, active: _ActiveTurn, request: WorkbenchTurnRequest, errors: list[str]
    ) -> tuple[str, str]:
        settings = self.settings_store.get_settings().model_copy(
            update={"permission_mode": request.permission_mode}
        )
        cfg = self.config_bridge.write_run_config(
            active.run_id, settings, provider_override=self.provider_override
        )
        runtime = self._create_runtime(cfg)
        try:
            handle = runtime.submit_turn(payload=self._build_payload(active, request))
            with self._lock:
                active.handle = handle
                cancel_early = active.cancel_requested
            if cancel_early:
                handle.cancel()
            final_text = self._consume_stream(active, handle, errors)
            response = handle.result()
            if response.final_text and not final_text:
                final_text = response.final_text
            metadata = response.metadata if isinstance(response.metadata, dict) else {}
            thread_id = str(metadata.get("thread_id") or request.thread_id or "")
            for err in response.errors:
                code = getattr(err, "code", "ERROR")
                message = getattr(err, "message", str(err))
                errors.append(f"{code}: {message}")
            return final_text, thread_id
        finally:
            self._close_runtime(runtime, active.turn_id)

    def _run_turn(self, active: _ActiveTurn, request: WorkbenchTurnRequest) -> None:
        final_text, thread_id = "", request.thread_id or ""
        errors: list[str] = []
        try:
            final_text, thread_id = self._execute_turn(active, request, errors)
        except ProviderError as exc:
            errors.append(f"PROVIDER_ERROR: {exc}")
        except (TurnTimeoutError, TimeoutError) as exc:
            errors.append(f"TURN_TIMEOUT: {exc}")
        except Exception as exc:  # noqa: BLE001 - surfaced via WORKBENCH_COMPLETED
            logger.exception("Workbench turn %s failed", active.turn_id)
            errors.append(f"RUNTIME_ERROR: {type(exc).__name__}: {exc}")
        finally:
            with self._lock:
                self._active.pop(active.turn_id, None)
                self._threads.pop(active.turn_id, None)
            try:
                self.store.update_run_status(active.run_id, "failed" if errors else "completed")
            except KeyError:
                logger.warning("Run %s vanished before turn completion", active.run_id)
            self._emit(
                WSEventType.WORKBENCH_COMPLETED,
                active.run_id,
                {
                    "turn_id": active.turn_id,
                    "session_id": active.session_id,
                    "thread_id": thread_id,
                    "final_text": final_text,
                    "errors": list(errors),
                },
            )

    def _emit_chunk(self, active: _ActiveTurn, chunk: TurnChunk, data: dict[str, Any]) -> None:
        self._emit(
            WSEventType.WORKBENCH_CHUNK,
            active.run_id,
            {
                "turn_id": active.turn_id,
                "sequence": int(getattr(chunk, "sequence", 0) or 0),
                "kind": str(getattr(chunk, "kind", "")),
                "data": data,
            },
        )

    def _request_decision(self, active: _ActiveTurn, data: dict[str, Any]) -> ApprovalDecision:
        approval_id = str(data.get("approval_id") or "")
        if not approval_id:
            return "deny"
        tool_name = str(data.get("tool_name") or "unknown")
        raw_args = data.get("args")
        risk_summary = str(
            data.get("risk_summary")
            or data.get("consent_preview")
            or f"Tool {tool_name} requires confirmation"
        )
        payload = ApprovalRequestPayload(
            approval_id=approval_id,
            run_id=active.run_id,
            turn_id=active.turn_id,
            source="workbench",
            tool_name=tool_name,
            args=dict(raw_args) if isinstance(raw_args, dict) else {},
            risk_summary=risk_summary,
        )
        return self.approval_hub.request_approval(payload)

    def _consume_stream(
        self, active: _ActiveTurn, handle: RuntimeTurnHandle, errors: list[str]
    ) -> str:
        final_text = ""
        for chunk in handle.stream():
            kind = chunk.kind
            data = dict(chunk.data) if isinstance(chunk.data, dict) else {}
            if kind not in _FORWARDED_CHUNK_KINDS:
                logger.debug("Ignoring unknown chunk kind %r for %s", kind, active.turn_id)
                continue
            self._emit_chunk(active, chunk, data)
            if kind == "final_text":
                text = str(data.get("text") or "")
                if text:
                    final_text = text
                continue
            if kind == "approval" and str(data.get("phase") or "") == "requested":
                decision = self._request_decision(active, data)
                approval_id = str(data.get("approval_id") or "")
                if approval_id:
                    try:
                        resolved = handle.resolve_approval(
                            approval_id=approval_id, decision=decision
                        )
                    except Exception:  # noqa: BLE001 - recorded as a turn error
                        logger.warning("resolve_approval failed for %s", approval_id, exc_info=True)
                        resolved = False
                    if not resolved:
                        errors.append(f"APPROVAL_RESOLVE_FAILED: {approval_id}")
        return final_text

    def cancel_turn(self, turn_id: str) -> bool:
        """Cancel an active turn and deny its pending approvals."""

        with self._lock:
            active = self._active.get(turn_id)
            handle = active.handle if active is not None else None
            if active is not None:
                active.cancel_requested = True
        if active is None:
            return False
        for pending in self.approval_hub.pending_approvals(active.run_id):
            if pending.turn_id == turn_id:
                self.approval_hub.resolve(pending.approval_id, "deny")
        if handle is not None:
            try:
                handle.cancel()
            except Exception:  # noqa: BLE001 - cancellation is best-effort
                logger.warning("handle.cancel failed for %s", turn_id, exc_info=True)
        return True

    def get_runtime_diagnostics(self, run_id: str | None = None) -> dict[str, Any]:
        """Build a managed runtime and return posture plus tool inventory."""

        suffix = re.sub(r"[^A-Za-z0-9_.-]", "_", run_id) if run_id else ""
        diag_id = f"diagnostics-{suffix}" if suffix else f"diagnostics-{uuid.uuid4().hex[:8]}"
        runtime: APIRuntime | None = None
        try:
            settings = self.settings_store.get_settings()
            cfg = self.config_bridge.write_run_config(
                diag_id, settings, provider_override=self.provider_override
            )
            runtime = self._create_runtime(cfg)
            try:
                posture: Any = runtime.runtime_posture()
            except Exception as exc:  # noqa: BLE001 - degrade gracefully
                logger.warning("runtime_posture failed", exc_info=True)
                posture = {"error": f"{type(exc).__name__}: {exc}"}
            try:
                inventory: Any = runtime.tool_inventory_report()
            except Exception as exc:  # noqa: BLE001 - degrade gracefully
                logger.warning("tool_inventory_report failed", exc_info=True)
                inventory = {"error": f"{type(exc).__name__}: {exc}"}
            return {"runtime_posture": posture, "tool_inventory_report": inventory}
        except Exception as exc:  # noqa: BLE001 - diagnostics must never crash callers
            logger.warning("Runtime diagnostics failed", exc_info=True)
            message = f"{type(exc).__name__}: {exc}"
            return {
                "runtime_posture": {"error": message},
                "tool_inventory_report": {"error": message},
            }
        finally:
            self._close_runtime(runtime, diag_id)

    def shutdown(self) -> None:
        """Cancel all active turns and pending approvals and wait for workers."""

        with self._lock:
            active_ids = list(self._active)
            threads = list(self._threads.values())
        for turn_id in active_ids:
            self.cancel_turn(turn_id)
        self.approval_hub.cancel_all()
        deadline = time.monotonic() + 10.0
        for thread in threads:
            if thread.is_alive():
                remaining = max(0.0, deadline - time.monotonic())
                thread.join(timeout=remaining)
