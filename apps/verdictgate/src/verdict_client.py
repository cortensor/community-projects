"""Transport for the owned Verdict API. Every request is unpaid and sent once."""

from __future__ import annotations

import base64
import http.client
import json
import time
import urllib.error
import urllib.request

from .models import BODY_LIMIT, HEADER_LIMIT, ROUTES, RunInputs, Snapshot, Step


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def capture(step: Step, status: int, elapsed_ms: int, body: bytes, headers: list[str]) -> Snapshot:
    if len(body) > BODY_LIMIT or any(len(header) > HEADER_LIMIT for header in headers):
        return Snapshot(step=step, status=status, latency_ms=elapsed_ms, error="response exceeds evidence limits")
    # Two values suffice to prove an ambiguous challenge.
    return Snapshot(
        step=step, status=status, latency_ms=elapsed_ms,
        body_b64=base64.b64encode(body).decode("ascii"), payment_required=headers[:2],
    )


def fetch_live(inputs: RunInputs, step: Step) -> Snapshot:
    method, path = ROUTES[step]
    data = json.dumps({"query": inputs.target}).encode() if method == "POST" else None
    request = urllib.request.Request(
        inputs.origin + path, data=data, method=method,
        headers={"Content-Type": "application/json", "User-Agent": "VerdictGate/1.0"},
    )
    started = time.monotonic()
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
        try:
            response = opener.open(request, timeout=12)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            status = response.code
            body = b""
            headers: list[str] = []
            if step == "challenge" and status == 402:
                headers = response.headers.get_all("PAYMENT-REQUIRED", [])
            if status == (402 if step == "challenge" else 200):
                body = response.read(BODY_LIMIT + 1)
            return capture(step, status, round((time.monotonic() - started) * 1000), body, headers)
    except (OSError, http.client.HTTPException) as exc:
        # Retain the error type and failure phase. URLs and proxy details stay out of archives.
        reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
        return Snapshot(
            step=step, latency_ms=round((time.monotonic() - started) * 1000),
            error=f"{type(exc).__name__}/{type(reason).__name__}",
        )
