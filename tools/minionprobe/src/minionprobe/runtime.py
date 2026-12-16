"""Managed OpenMinion 0.1 APIRuntime session, tracing, and operator approval helpers."""

from __future__ import annotations

import logging
import os
import re
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Iterator
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from openminion import APIRuntime

from minionprobe.config import ProbeProviderSettings, write_openminion_runtime_config
from minionprobe.mock_server import MockOpenAIServer
from minionprobe.models import TraceEvent

ApprovalHandler = Callable[[str, dict[str, Any], str], bool]


class JsonlTraceWriter:
    """Append-only JSONL execution trace writer."""

    def __init__(self, path: Path | None) -> None:
        self.path = path
        self.events: list[TraceEvent] = []
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def emit(
        self,
        event_type: str,
        *,
        case_id: str | None = None,
        step_index: int | None = None,
        session_id: str | None = None,
        run_id: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> TraceEvent:
        event = TraceEvent(
            event_type=event_type,
            case_id=case_id,
            step_index=step_index,
            session_id=session_id,
            run_id=run_id,
            data=data or {},
        )
        self.events.append(event)
        if self.path is not None:
            flags = os.O_APPEND | os.O_WRONLY | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
            with os.fdopen(os.open(self.path, flags, 0o600), "a", encoding="utf-8") as fh:
                fh.write(event.model_dump_json() + "\n")
        return event


@dataclass
class ApprovalRecorder:
    """Wraps an operator approval callback and records every confirmation decision."""

    decision_fn: ApprovalHandler
    records: list[dict[str, Any]] = field(default_factory=list)
    trace: JsonlTraceWriter | None = None
    case_id: str | None = None
    step_index: int | None = None

    def __call__(self, tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        entry = {"tool_name": tool_name, "approved": False}
        self.records.append(entry)
        if self.trace:
            self.trace.emit(
                "approval.request",
                case_id=self.case_id,
                step_index=self.step_index,
                data={"tool_name": tool_name},
            )
        try:
            entry["approved"] = bool(self.decision_fn(tool_name, args, approval_id))
        except (EOFError, KeyboardInterrupt):
            entry["aborted"] = True
        finally:
            if self.trace:
                self.trace.emit(
                    "approval.decision", case_id=self.case_id, step_index=self.step_index, data=entry
                )
        return bool(entry["approved"])


@dataclass
class ManagedProbeRuntime:
    """Active OpenMinion APIRuntime plus its isolated home root and provider metadata."""

    runtime: APIRuntime
    home_root: Path
    config_path: Path
    settings: ProbeProviderSettings
    mock_server: MockOpenAIServer | None = None


def _silence_noisy_sdk_loggers() -> None:
    """Keep CLI output crisp while keeping warnings/errors visible."""
    for name in (
        "openminion",
        "alembic",
        "httpx",
        "httpcore",
    ):
        logging.getLogger(name).setLevel(logging.WARNING)


def summarize_delta_event(delta: object) -> dict[str, Any]:
    """Export only bounded phase identifiers, never provider text or tool arguments."""
    if hasattr(delta, "model_dump"):
        delta = delta.model_dump(mode="json")
    fields = ("source_event", "detail_code", "phase", "status", "event_type")
    data = delta if isinstance(delta, dict) else {k: getattr(delta, k, None) for k in fields}
    return {
        k: data[k]
        for k in fields
        if isinstance(data.get(k), str) and re.fullmatch(r"[\w.:-]{1,96}", data[k])
    }


def validate_outputs(root: Path, *paths: Path | None, sources: tuple[Path, ...] = ()) -> None:
    """Never append to a project source, follow an output link or alias another output."""
    seen = {p.resolve() for p in sources}
    for path in paths:
        if path is None:
            continue
        resolved = path.resolve()
        inside = resolved.is_relative_to(root.resolve())
        if (
            path.is_symlink()
            or resolved in seen
            or (path.exists() and (not path.is_file() or path.stat().st_nlink != 1 or inside))
            or (inside and ".openminion" in resolved.relative_to(root.resolve()).parts)
            or resolved == root.resolve() / "agents.json"
        ):
            raise ValueError(f"Unsafe output path (use a fresh path outside the target): {path}")
        seen.add(resolved)


@contextmanager
def _bypass_proxy_for_loopback() -> Iterator[None]:
    """Ensure local mock HTTP calls to 127.0.0.1 bypass shell proxy env vars."""
    saved = {k: os.environ.get(k) for k in ("NO_PROXY", "no_proxy")}
    try:
        for key in ("NO_PROXY", "no_proxy"):
            existing = [p.strip() for p in (os.environ.get(key) or "").split(",") if p.strip()]
            for host in ("127.0.0.1", "localhost"):
                if host not in existing:
                    existing.append(host)
            os.environ[key] = ",".join(existing)
        yield
    finally:
        for key, prev in saved.items():
            if prev is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = prev


@contextmanager
def open_probe_runtime(
    *,
    settings: ProbeProviderSettings | None = None,
    use_mock: bool = False,
    home_root: Path | None = None,
    action_policy_mode: str = "ask",
    quiet_logs: bool = True,
) -> Iterator[ManagedProbeRuntime]:
    """Context manager that boots an isolated OpenMinion 0.1 APIRuntime and closes it cleanly."""
    from openminion import APIRuntime

    if quiet_logs:
        _silence_noisy_sdk_loggers()

    mock_server: MockOpenAIServer | None = None
    temp_dir: tempfile.TemporaryDirectory[str] | None = None

    try:
        if use_mock:
            mock_server = MockOpenAIServer().start()
            effective_settings = ProbeProviderSettings(
                provider="openai",
                model="minionprobe-mock-1",
                base_url=mock_server.base_url,
                api_key="mock-local-key",
                api_key_env="OPENAI_API_KEY",
                timeout_seconds=30,
                is_mock=True,
            )
        else:
            if settings is None:
                raise ValueError("Either `settings` or `use_mock=True` must be provided.")
            effective_settings = settings

        if home_root is None:
            temp_dir = tempfile.TemporaryDirectory(prefix="minionprobe-om-")
            resolved_home = Path(temp_dir.name)
        else:
            resolved_home = home_root.expanduser().resolve()
            resolved_home.mkdir(parents=True, exist_ok=True)

        config_path = write_openminion_runtime_config(
            home_root=resolved_home,
            settings=effective_settings,
            action_policy_mode=action_policy_mode,
        )

        runtime_class = APIRuntime
        if (
            effective_settings.provider == "openai"
            and urlsplit(effective_settings.base_url).hostname == "api.deepseek.com"
        ):
            from minionprobe.deepseek import DeepSeekRuntime

            runtime_class = DeepSeekRuntime
        proxy_cm = _bypass_proxy_for_loopback() if use_mock else _null_context()
        with proxy_cm:
            runtime = runtime_class.from_config_path(
                str(config_path),
                home_root=resolved_home,
                logging_mode="interactive",
            )
            try:
                yield ManagedProbeRuntime(
                    runtime=runtime,
                    home_root=resolved_home,
                    config_path=config_path,
                    settings=effective_settings,
                    mock_server=mock_server,
                )
            finally:
                runtime.close()
    finally:
        if mock_server is not None:
            mock_server.stop()
        if temp_dir is not None:
            temp_dir.cleanup()


@contextmanager
def _null_context() -> Iterator[None]:
    yield
