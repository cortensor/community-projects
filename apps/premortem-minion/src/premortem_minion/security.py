"""Security guards for sandboxed file IO, loopback HTTP, approvals, and redaction."""

from __future__ import annotations

import os
from pathlib import Path
import re
from typing import Any, Callable
from urllib.parse import urlparse

ALLOWED_EXTENSIONS = frozenset({".py", ".json", ".md", ".txt", ".yml", ".yaml"})
ALLOWED_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost"})
ALLOWLISTED_SANDBOX_TOOLS = frozenset(
    {
        "list_target_files",
        "read_target_source",
        "fire_chaos_attack",
        "apply_target_patch",
        "store_memory_bundle",
        "load_memory_bundle",
        "delegate_reverify",
    }
)

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]{8,}"), "Bearer [REDACTED_TOKEN]"),
    (
        re.compile(r"(?i)(api_key|token|secret|password)\s*[:=]\s*['\"]?[A-Za-z0-9._\-]{6,}['\"]?"),
        r"\1=[REDACTED]",
    ),
)

_ENV_SECRET_NAMES = (
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "OPENROUTER_API_KEY",
    "CORTENSOR_API_KEY",
    "GROQ_API_KEY",
    "CEREBRAS_API_KEY",
)


class SandboxViolationError(PermissionError):
    """Raised when a path escapes the allowed workspace root or extension allow-list."""


class SSRFViolationError(ValueError):
    """Raised when a target URL points outside loopback (127.0.0.1 / localhost)."""


class PermissionDeniedError(PermissionError):
    """Raised fail-closed when an approval gate rejects or errors."""


def resolve_sandbox_path(
    root: Path,
    rel_path: str,
    *,
    allowed_extensions: frozenset[str] = ALLOWED_EXTENSIONS,
) -> Path:
    """Resolve ``rel_path`` strictly inside ``root`` and enforce extension allow-list.

    Rejects ``..`` traversal, absolute paths, prefix-matching bypasses
    (e.g. ``/sandbox-evil``), and symlinks pointing outside ``root``.
    """
    if not isinstance(rel_path, str) or not rel_path.strip():
        raise SandboxViolationError("Empty path is not allowed inside sandbox")
    if "\x00" in rel_path:
        raise SandboxViolationError("Null byte in path is not allowed")

    raw_candidate = Path(rel_path)
    if raw_candidate.is_absolute():
        raise SandboxViolationError(f"Absolute paths are forbidden: {rel_path!r}")

    if any(part == ".." for part in raw_candidate.parts):
        raise SandboxViolationError(f"Path traversal ('..') is forbidden: {rel_path!r}")

    root_resolved = root.resolve(strict=False)
    joined = root_resolved / raw_candidate

    # Check every existing symlink component as well as the fully resolved path.
    resolved = joined.resolve(strict=False)
    if resolved != root_resolved:
        root_prefix = str(root_resolved) + os.sep
        if not str(resolved).startswith(root_prefix) or not resolved.is_relative_to(root_resolved):
            raise SandboxViolationError(
                f"Path escapes sandbox root {str(root_resolved)!r}: {rel_path!r}"
            )

    if allowed_extensions and resolved.suffix.lower() not in allowed_extensions:
        raise SandboxViolationError(
            f"Extension {resolved.suffix!r} not in allow-list {sorted(allowed_extensions)}"
        )
    return resolved


def validate_loopback_url(url: str) -> str:
    """Ensure ``url`` targets ``http://127.0.0.1:<port>`` or ``http://localhost:<port>``."""
    if not isinstance(url, str) or not url.strip():
        raise SSRFViolationError("Target URL must be a non-empty string")
    parsed = urlparse(url.strip())
    if parsed.scheme != "http":
        raise SSRFViolationError(f"Only http:// scheme is permitted, got {parsed.scheme!r}")
    if parsed.username or parsed.password:
        raise SSRFViolationError("Credentials in URL are forbidden")
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_LOOPBACK_HOSTS:
        raise SSRFViolationError(
            f"SSRF guard blocked non-loopback host {host!r}; only 127.0.0.1/localhost allowed"
        )
    if parsed.port is None or not (1 <= parsed.port <= 65535):
        raise SSRFViolationError("Target URL must specify an explicit valid TCP port")
    return f"http://{host}:{parsed.port}"


def redact_secrets(text: str) -> str:
    """Strip common API tokens and configured LLM secret env values from ``text``."""
    sanitized = text
    for env_name in _ENV_SECRET_NAMES:
        val = os.environ.get(env_name, "").strip()
        if len(val) >= 6:
            sanitized = sanitized.replace(val, "[REDACTED_ENV_SECRET]")
    for pattern, replacement in _SECRET_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)
    return sanitized


class ApprovalGate:
    """Fail-closed approval wrapper compatible with OpenMinion ``approval_callback``."""

    def __init__(
        self,
        *,
        workspace_root: Path,
        auto_approve_sandbox: bool = False,
        interactive: bool = False,
        custom_callback: Callable[[str, dict[str, Any], str], bool] | None = None,
        telemetry: Any | None = None,
    ) -> None:
        self.workspace_root = workspace_root.resolve(strict=False)
        self.auto_approve_sandbox = auto_approve_sandbox
        self.interactive = interactive
        self.custom_callback = custom_callback
        self.telemetry = telemetry

    def _record(self, tool_name: str, approved: bool, reason: str, approval_id: str) -> None:
        if self.telemetry is not None:
            self.telemetry.record_approval(
                tool_name=tool_name,
                approved=approved,
                reason=reason,
                approval_id=approval_id,
            )

    def _validate_args_within_sandbox(self, tool_name: str, args: dict[str, Any]) -> None:
        if tool_name not in ALLOWLISTED_SANDBOX_TOOLS:
            raise PermissionDeniedError(f"Tool {tool_name!r} is not allow-listed")
        if "relative_path" in args:
            resolve_sandbox_path(self.workspace_root, str(args["relative_path"]))
        if "target_url" in args:
            validate_loopback_url(str(args["target_url"]))

    def __call__(self, tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        """OpenMinion ``approval_callback(tool_name, args, approval_id)`` entrypoint."""
        try:
            self._validate_args_within_sandbox(tool_name, args)
        except Exception as exc:  # noqa: BLE001 — fail closed on any validation error
            self._record(tool_name, False, f"boundary_rejected: {exc}", approval_id)
            return False

        if self.custom_callback is not None:
            try:
                allowed = bool(self.custom_callback(tool_name, dict(args), approval_id))
            except Exception as exc:  # noqa: BLE001 — fail closed if callback raises
                self._record(tool_name, False, f"callback_error: {exc}", approval_id)
                return False
            self._record(
                tool_name,
                allowed,
                "custom_callback_approved" if allowed else "custom_callback_denied",
                approval_id,
            )
            return allowed

        if self.auto_approve_sandbox:
            self._record(tool_name, True, "auto_approve_sandbox", approval_id)
            return True

        if self.interactive:
            try:
                answer = input(
                    f"\n[APPROVAL REQUIRED] tool={tool_name} id={approval_id} args_keys={sorted(args.keys())} [y/N]: "
                ).strip().lower()
            except EOFError:
                self._record(tool_name, False, "interactive_eof_denied", approval_id)
                return False
            allowed = answer in {"y", "yes"}
            self._record(
                tool_name,
                allowed,
                "interactive_approved" if allowed else "interactive_denied",
                approval_id,
            )
            return allowed

        # Fail closed by default if neither interactive nor auto_approve_sandbox is enabled.
        self._record(tool_name, False, "default_fail_closed", approval_id)
        return False

    def authorize_or_raise(self, tool_name: str, args: dict[str, Any], approval_id: str) -> None:
        """Imperative check used inside non-idempotent tools as defense-in-depth."""
        if not self(tool_name, args, approval_id):
            raise PermissionDeniedError(
                f"Execution of {tool_name!r} denied by ApprovalGate (approval_id={approval_id})"
            )

