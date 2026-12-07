"""HTTP HEAD + GET probing powered by OpenMinion 0.1.25's native tools.fetch plugin."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import Any

from openminion.modules.tool.runtime import RuntimeContext
from openminion.modules.tool.runtime.policy import Policy
from openminion.tools.fetch.plugin import _h_get, _h_head

from .models import ProbeSnapshot, ProbeTarget


def _build_fetch_runtime_ctx(
    *,
    workdir: Path,
    allow_private_hosts: bool,
) -> RuntimeContext:
    policy = Policy(
        {
            "tools": {
                "fetch": {
                    "allow_private_hosts": bool(allow_private_hosts),
                }
            }
        }
    )
    return RuntimeContext(
        policy=policy,
        workspace=workdir,
        run_root=workdir,
        scope="READ_ONLY",
        confirm=False,
        session_id="cronproof-fetch",
        agent_id="cronproof-monitor",
    )


def probe_endpoint_with_openminion_fetch(
    target: ProbeTarget,
    *,
    timeout_ms: int = 8000,
) -> ProbeSnapshot:
    """Probe an endpoint using OpenMinion 0.1.25's fetch.head and fetch.get handlers.

    Safely catches ValueError from OpenMinion issue #1025 when upstream sends a
    non-integer or duplicate Content-Length header on a valid HTTP 200 HEAD response,
    preserving full GET evidence without crashing the monitor.
    """
    started = time.monotonic()
    warnings: list[str] = []

    with TemporaryDirectory(prefix="cronproof_fetch_") as tmp:
        ctx = _build_fetch_runtime_ctx(
            workdir=Path(tmp),
            allow_private_hosts=target.allow_private_hosts,
        )

        # 1. OpenMinion native fetch.head
        head_ok = False
        head_status: int | None = None
        head_cl: int | None = None
        head_error: str | None = None
        try:
            head_res = _h_head(
                {
                    "url": target.url,
                    "timeout_ms": timeout_ms,
                    "backend": "core-http",
                },
                ctx,
            )
            head_ok = bool(head_res.get("ok", False))
            head_data = head_res.get("data", {}) if isinstance(head_res, dict) else {}
            if head_ok:
                raw_st = head_data.get("status_code")
                head_status = int(raw_st) if raw_st is not None else None
                raw_cl = head_data.get("content_length")
                head_cl = int(raw_cl) if raw_cl is not None else None
            else:
                err = head_res.get("error", {}) if isinstance(head_res, dict) else {}
                head_error = f"{err.get('code', 'HEAD_ERROR')}: {err.get('message', 'HEAD failed')}"
                warnings.append(head_error)
        except ValueError as exc:
            # Known OpenMinion 0.1.25 bug (#1025): fetch.head calls int(headers['content-length'])
            head_ok = False
            head_error = (
                f"OpenMinion #1025 fetch.head ValueError on Content-Length header: {exc}"
            )
            warnings.append(head_error)
        except Exception as exc:  # noqa: BLE001
            head_ok = False
            head_error = f"{type(exc).__name__}: {exc}"
            warnings.append(head_error)

        # 2. OpenMinion native fetch.get
        get_res = _h_get(
            {
                "url": target.url,
                "timeout_ms": timeout_ms,
                "max_bytes": 131072,
                "extract_mode": "raw",
                "backend": "core-http",
            },
            ctx,
        )
        latency_ms = int((time.monotonic() - started) * 1000)

        get_ok = bool(get_res.get("ok", False)) if isinstance(get_res, dict) else False
        data: dict[str, Any] = (
            get_res.get("data", {}) if isinstance(get_res, dict) and isinstance(get_res.get("data"), dict) else {}
        )
        if not get_ok:
            err = get_res.get("error", {}) if isinstance(get_res, dict) else {}
            details = err.get("details", {}) if isinstance(err, dict) else {}
            status_code = details.get("status_code") or data.get("status_code")
            err_msg = f"{err.get('code', 'FETCH_ERROR')}: {err.get('message', 'GET failed')}"
            warnings.append(err_msg)
            return ProbeSnapshot(
                url=target.url,
                head_ok=head_ok,
                head_status=head_status,
                head_content_length=head_cl,
                head_error=head_error,
                get_ok=False,
                get_status=int(status_code) if status_code is not None else None,
                latency_ms=latency_ms,
                content_type=str(data.get("content_type") or ""),
                body_bytes=0,
                body_sha256="",
                body_preview=err_msg[:300],
                parsed_json=None,
                headers={},
                warnings=warnings,
            )

        status_code = data.get("status_code")
        content_type = str(data.get("content_type") or "")
        body_text = str(data.get("text_preview") or get_res.get("content") or "")
        # If OpenMinion stored raw artifact bytes, read full exact bytes for SHA-256 & JSON parse
        artifact_ref = str(data.get("artifact_ref") or "").strip()
        raw_bytes: bytes | None = None
        if artifact_ref:
            for candidate in (
                Path(tmp) / artifact_ref,
                Path(tmp) / "artifacts" / artifact_ref,
                Path(artifact_ref),
            ):
                if candidate.exists() and candidate.is_file():
                    raw_bytes = candidate.read_bytes()
                    break
        if raw_bytes is None:
            raw_bytes = body_text.encode("utf-8", errors="replace")

        full_text = raw_bytes.decode("utf-8", errors="replace")
        body_sha256 = hashlib.sha256(raw_bytes).hexdigest()
        body_bytes = int(data.get("content_bytes") or len(raw_bytes))

        parsed_json: dict[str, Any] | None = None
        try:
            loaded = json.loads(full_text)
            if isinstance(loaded, dict):
                parsed_json = loaded
        except (ValueError, TypeError):
            parsed_json = None

        raw_headers = data.get("headers")
        headers = (
            {str(k).lower(): str(v) for k, v in raw_headers.items()}
            if isinstance(raw_headers, dict)
            else {}
        )
        for w in data.get("warnings", []) or []:
            ws = str(w).strip()
            if ws and ws not in warnings:
                warnings.append(ws)

        return ProbeSnapshot(
            url=str(data.get("final_url") or target.url),
            head_ok=head_ok,
            head_status=head_status,
            head_content_length=head_cl,
            head_error=head_error,
            get_ok=True,
            get_status=int(status_code) if status_code is not None else None,
            latency_ms=latency_ms,
            content_type=content_type,
            body_bytes=body_bytes,
            body_sha256=body_sha256,
            body_preview=full_text[:400],
            parsed_json=parsed_json,
            headers=headers,
            warnings=warnings,
        )
