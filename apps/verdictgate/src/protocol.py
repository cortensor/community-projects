"""Fail-closed x402 v2 quote checks shared by live runs, fixtures and replay."""

from __future__ import annotations

import base64
import binascii
from decimal import Decimal
import json
import re
from typing import Any

from .models import (
    BASE,
    BASE_USDC,
    HEADER_LIMIT,
    ROUTES,
    PrecheckReport,
    RunInputs,
    Snapshot,
    Step,
    Terms,
    atomic_amount,
)


class GateError(ValueError):
    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(detail)
        self.reason = reason


def _reject_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise ValueError(f"Invalid JSON constant {value}")


def json_object(raw: bytes | str) -> dict[str, Any]:
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    result = json.loads(
        raw, object_pairs_hook=_reject_duplicates,
        parse_float=Decimal, parse_constant=_reject_constant,
    )
    if not isinstance(result, dict):
        raise ValueError("Expected a JSON object")
    return result


def _body(snapshot: Snapshot) -> dict[str, Any]:
    try:
        return json_object(base64.b64decode(snapshot.body_b64, validate=True))
    except (ValueError, RecursionError) as exc:
        raise ValueError("Invalid JSON response body") from exc


def _address(value: object, field: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"0x[0-9a-fA-F]{40}", value):
        raise ValueError(f"Invalid {field} address")
    if int(value, 16) == 0:
        raise ValueError(f"Zero {field} address")
    return value.lower()


def _terms(accepts: object, *, require_timeout: bool) -> Terms:
    if not isinstance(accepts, list) or len(accepts) != 1 or not isinstance(accepts[0], dict):
        raise ValueError("Expected exactly one payment option")
    term = accepts[0]
    if set(term) - {"amount", "network", "asset", "payTo", "scheme", "maxTimeoutSeconds", "extra"}:
        raise ValueError("Unrecognized payment option field")
    network = term.get("network")
    scheme = term.get("scheme")
    if not isinstance(network, str) or not re.fullmatch(r"eip155:[1-9][0-9]{0,31}", network):
        raise ValueError("Invalid EVM CAIP-2 network")
    if not isinstance(scheme, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,31}", scheme):
        raise ValueError("Invalid scheme")
    timeout = term.get("maxTimeoutSeconds")
    if require_timeout or "maxTimeoutSeconds" in term:
        if type(timeout) is not int or not 1 <= timeout <= 300:
            raise ValueError("Expected maxTimeoutSeconds in 1..300")
    extra = term.get("extra", {})
    if not isinstance(extra, dict) or set(extra) - {"name", "version", "assetTransferMethod"}:
        raise ValueError("Unsupported payment option extra fields")
    if any(not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9 ._-]{1,64}", value)
           for value in extra.values()):
        raise ValueError("Invalid payment option extra values")
    base_usdc_metadata = {"name": "USD Coin", "version": "2", "assetTransferMethod": "eip3009"}
    if any(value != base_usdc_metadata[key] for key, value in extra.items()):
        raise ValueError("Unexpected Base USDC payment metadata")
    return Terms(
        amount_atomic=atomic_amount(term.get("amount")),
        network=network,
        asset=_address(term.get("asset"), "asset"),
        pay_to=_address(term.get("payTo"), "payTo"),
        scheme=scheme,
        timeout_seconds=timeout,
        extra=extra,
    )


def _catalog(snapshot: Snapshot) -> Terms:
    data = _body(snapshot)
    routes = data.get("routes")
    if not isinstance(routes, list) or any(not isinstance(route, dict) for route in routes):
        raise ValueError("Invalid catalog routes")
    method, path = ROUTES["challenge"]
    matches = [route for route in routes if route.get("method") == method and route.get("path") == path]
    if len(matches) != 1:
        raise ValueError("Expected one catalog entry for POST /v1/verdict")
    route = matches[0]
    terms = _terms(route.get("accepts"), require_timeout=False)
    if (terms.scheme, terms.network, terms.asset) != ("exact", BASE, BASE_USDC):
        raise ValueError("Expected exact Base USDC in the catalog")
    if "price_usd" in route:
        price = route["price_usd"]
        if not isinstance(price, (Decimal, str)) and type(price) is not int:
            raise ValueError("Invalid catalog price_usd")
        price_text = str(price)
        if not re.fullmatch(r"(0|[1-9][0-9]{0,71})(\.[0-9]{1,6})?", price_text):
            raise ValueError("price_usd must be exact to six decimal places or fewer")
        whole, _, fraction = price_text.partition(".")
        if int(whole) * 1_000_000 + int(fraction.ljust(6, "0")) != terms.amount_atomic:
            raise ValueError("Catalog price_usd differs from its USDC atomic amount")
    return terms


def _challenge(snapshot: Snapshot, origin: str) -> tuple[Terms, str]:
    if len(snapshot.payment_required) != 1:
        raise ValueError("Expected a single PAYMENT-REQUIRED header")
    header = snapshot.payment_required[0]
    if not 1 <= len(header) <= HEADER_LIMIT or not header.isascii():
        raise ValueError("Invalid PAYMENT-REQUIRED size or encoding")
    try:
        raw = base64.b64decode(header, validate=True)
        if base64.b64encode(raw).decode("ascii") != header:
            raise ValueError("Noncanonical base64")
        data = json_object(raw)
    except (binascii.Error, ValueError, RecursionError) as exc:
        raise ValueError("PAYMENT-REQUIRED is not canonical base64 JSON") from exc
    if type(data.get("x402Version")) is not int or data["x402Version"] != 2:
        raise ValueError("Expected an x402 version 2 challenge")
    terms = _terms(data.get("accepts"), require_timeout=True)
    entry = data.get("resource")
    if not isinstance(entry, dict) or entry.get("url") != origin + ROUTES["challenge"][1]:
        raise ValueError("Challenge resource differs from the requested verdict URL")
    if snapshot.body_b64:
        mirror = _body(snapshot)
        if "accepts" in mirror and _terms(mirror["accepts"], require_timeout=True) != terms:
            raise ValueError("402 body payment options differ from the header")
        if "x402Version" in mirror:
            version = mirror["x402Version"]
            if type(version) is not int or version != 2:
                raise ValueError("402 body x402 version differs from the header")
        if "resource" in mirror and mirror["resource"] != entry:
            raise ValueError("402 body resource differs from the header")
    return terms, entry["url"]


class Gate:
    """Accept one ordered HTTP observation at a time and stop at the first terminal result."""

    def __init__(self, inputs: RunInputs) -> None:
        self.inputs = inputs
        self.report = PrecheckReport(target=inputs.target, budget_atomic=inputs.budget_atomic)
        self.next_step: Step | None = "health"
        self.snapshots: list[Snapshot] = []

    def ingest(self, snapshot: Snapshot) -> None:
        if snapshot.step != self.next_step:
            raise ValueError("Unexpected observation after a terminal gate or out of order")
        self.snapshots.append(snapshot)
        try:
            self._advance(snapshot)
        except GateError as exc:
            self._hold(exc.reason, str(exc))
        except (ValueError, RecursionError) as exc:
            self._hold(f"invalid_{snapshot.step}", str(exc))

    def _hold(self, reason: str, detail: str) -> None:
        self.report.outcome, self.report.reason, self.report.detail = "hold", reason, detail
        self.next_step = None

    def _advance(self, snapshot: Snapshot) -> None:
        step = snapshot.step
        http_status = snapshot.status
        if http_status in (403, 429):
            reason = "access_denied" if http_status == 403 else "rate_limited"
            raise GateError(reason, f"{step} returned HTTP {http_status}. Stopped without retry.")
        if snapshot.error:
            reason = "service_unavailable" if http_status is None else f"invalid_{step}"
            raise GateError(reason, f"{step}: {snapshot.error}")
        expected = 402 if step == "challenge" else 200
        if http_status != expected:
            reason = "service_unavailable" if step == "health" else f"unexpected_{step}_http"
            raise GateError(reason, f"{step} returned HTTP {http_status}. Expected {expected}.")

        if step == "health":
            health = _body(snapshot)
            if health.get("ok") is not True:
                raise GateError("service_unavailable", "Health response did not report ok=true.")
            if "dev_mode" in health and health["dev_mode"] is not False:
                raise GateError("development_mode", "Health response reported development mode.")
            self.report.service_alive = True
            self.next_step = "catalog"
            return

        if step == "catalog":
            catalog = _catalog(snapshot)
            self.report.catalog = catalog
            if catalog.amount_atomic > self.inputs.budget_atomic:
                raise GateError("budget_exceeded", "Catalog quote exceeds the atomic USDC budget. Probe skipped.")
            self.next_step = "challenge"
            return

        assert self.report.catalog is not None
        challenge, resource = _challenge(snapshot, self.inputs.origin)
        self.report.challenge = challenge
        self.report.challenge_resource = resource
        catalog = self.report.catalog
        compared = ["amount_atomic", "network", "asset", "pay_to", "scheme"]
        if catalog.timeout_seconds is not None:
            compared.append("timeout_seconds")
        differences = [field for field in compared if getattr(catalog, field) != getattr(challenge, field)]
        if catalog.extra and catalog.extra != challenge.extra:
            differences.append("extra")
        if differences:
            self.report.differences = differences
            raise GateError("terms_mismatch", "Catalog and HTTP 402 differ on " + ", ".join(differences) + ".")
        self.report.outcome = "clear"
        self.report.reason = "terms_match"
        self.report.detail = "Catalog and HTTP 402 terms match within the atomic USDC budget."
        self.next_step = None
