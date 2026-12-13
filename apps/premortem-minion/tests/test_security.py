"""Security tests for path sandboxing, SSRF guard, fail-closed approvals, and HTTP hardening."""

from __future__ import annotations

from pathlib import Path
import pytest

from premortem_minion.demo_target.billing_api import DemoTargetServer, PulsePayApp
from premortem_minion.security import (
    ApprovalGate,
    PermissionDeniedError,
    SSRFViolationError,
    SandboxViolationError,
    redact_secrets,
    resolve_sandbox_path,
    validate_loopback_url,
)
from premortem_minion.telemetry import SDKTelemetryRecorder


def test_sandbox_rejects_traversal_absolute_prefix_and_symlinks(tmp_path: Path) -> None:
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    outside = tmp_path / "sandbox-evil"
    outside.mkdir()
    secret_outside = outside / "secret.py"
    secret_outside.write_text("SECRET = '123'", encoding="utf-8")

    # Valid path inside sandbox succeeds
    valid = resolve_sandbox_path(sandbox, "billing_api.py")
    assert valid == sandbox.resolve() / "billing_api.py"

    # Relative parent traversal
    with pytest.raises(SandboxViolationError):
        resolve_sandbox_path(sandbox, "../sandbox-evil/secret.py")

    # Absolute path escape
    with pytest.raises(SandboxViolationError):
        resolve_sandbox_path(sandbox, str(secret_outside))

    # Disallowed extension
    with pytest.raises(SandboxViolationError):
        resolve_sandbox_path(sandbox, "payload.exe")

    # Symlink pointing outside sandbox
    escape_link = sandbox / "escape.py"
    escape_link.symlink_to(secret_outside)
    with pytest.raises(SandboxViolationError):
        resolve_sandbox_path(sandbox, "escape.py")


def test_ssrf_guard_allows_only_loopback_http() -> None:
    assert validate_loopback_url("http://127.0.0.1:8080") == "http://127.0.0.1:8080"
    assert validate_loopback_url("http://localhost:5001/health") == "http://localhost:5001"

    for bad_url in (
        "https://example.com:443",
        "http://169.254.169.254:80/latest/meta-data/",
        "http://0.0.0.0:8000",
        "file:///etc/passwd",
        "http://user:pass@127.0.0.1:8000",
        "http://127.0.0.1",  # missing explicit port
        "",
    ):
        with pytest.raises(SSRFViolationError):
            validate_loopback_url(bad_url)


def test_approval_gate_is_fail_closed_on_default_false_and_exception(tmp_path: Path) -> None:
    telemetry = SDKTelemetryRecorder()

    # Default fail-closed (neither auto_approve_sandbox nor interactive)
    default_gate = ApprovalGate(workspace_root=tmp_path, telemetry=telemetry)
    assert default_gate("fire_chaos_attack", {"target_url": "http://127.0.0.1:8000"}, "id1") is False
    with pytest.raises(PermissionDeniedError):
        default_gate.authorize_or_raise("apply_target_patch", {"relative_path": "a.py"}, "id2")

    # Custom callback returning False
    deny_gate = ApprovalGate(
        workspace_root=tmp_path,
        custom_callback=lambda *_: False,
        telemetry=telemetry,
    )
    assert deny_gate("fire_chaos_attack", {"target_url": "http://127.0.0.1:8000"}, "id3") is False

    # Custom callback raising an exception -> fail closed
    def _boom(*_: object) -> bool:
        raise RuntimeError("callback crashed")

    boom_gate = ApprovalGate(
        workspace_root=tmp_path,
        custom_callback=_boom,
        telemetry=telemetry,
    )
    assert boom_gate("fire_chaos_attack", {"target_url": "http://127.0.0.1:8000"}, "id4") is False

    # Even auto_approve_sandbox blocks out-of-bounds URLs and paths
    auto_gate = ApprovalGate(
        workspace_root=tmp_path,
        auto_approve_sandbox=True,
        telemetry=telemetry,
    )
    assert auto_gate("fire_chaos_attack", {"target_url": "http://169.254.169.254:80"}, "id5") is False
    assert auto_gate("apply_target_patch", {"relative_path": "../evil.py"}, "id6") is False
    assert auto_gate("fire_chaos_attack", {"target_url": "http://127.0.0.1:8000"}, "id7") is True

    summary = telemetry.summary()
    assert summary["approvals_denied"] >= 6
    assert summary["approvals_granted"] == 1


def test_secret_redaction_strips_tokens_and_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORTENSOR_API_KEY", "cortensor_super_secret_987654")
    raw = (
        "Authorization: Bearer abcdef1234567890 "
        "openai=sk-proj_1234567890abcdef "
        "key=cortensor_super_secret_987654"
    )
    redacted = redact_secrets(raw)
    assert "abcdef1234567890" not in redacted
    assert "sk-proj_1234567890abcdef" not in redacted
    assert "cortensor_super_secret_987654" not in redacted
    assert "[REDACTED" in redacted


def test_demo_target_loopback_only_and_security_headers() -> None:
    with pytest.raises(ValueError):
        DemoTargetServer(host="0.0.0.0")

    app = PulsePayApp()
    for method in ("PUT", "DELETE", "TRACE"):
        status, headers, _ = app.handle_request(method, "/health")
        assert status == 405
        assert headers["X-Content-Type-Options"] == "nosniff"
        assert headers["X-Frame-Options"] == "DENY"
        assert headers["Cache-Control"] == "no-store"

    status, headers, _ = app.handle_request("GET", "/health")
    assert status == 200
    assert headers["X-Content-Type-Options"] == "nosniff"

