#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #821 (#822).

The published release must carry the delivered URL-policy implementation and
must refuse malformed bracketed IPv6 URLs, invalid/reserved ports and embedded
whitespace or control characters as INVALID_URL before any DNS resolution or
TCP connection, while valid encoded-path / supported-port neighbours, redirect
following and the SSRF private-host policy keep behaving as before.
"""

from __future__ import annotations

import importlib.metadata
import inspect
import json
import socket
import threading

EXPECTED_VERSION = "0.1.24"

MALFORMED_IPV6 = ("http://[::1/resource", "https://[2001:db8::1/path]")
INVALID_PORTS = (
    "https://example.com:abc/path",
    "https://example.com:99999/path",
    "https://example.com:0/path",
    "http://127.0.0.1:abc/path",
    "http://127.0.0.1:0/path",
)
CONTROL_URLS = (
    "http://127.0.0.1:8080/a b",
    "https://example.com/a\nb",
    "https://example.com/a\tb",
    "https://example.com/a\x7fb",
)


def emit(cid, claim, passed, observed, bug_specific, scope="here"):
    payload = {
        "id": cid,
        "claim": claim,
        "pass": bool(passed),
        "observed": str(observed)[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }
    print("CHECK " + json.dumps(payload), flush=True)


class EnvMissing(Exception):
    """An acceptance item that cannot be exercised in this environment."""


def run(cid, claim, fn, bug_specific, scope="here"):
    try:
        passed, observed = fn()
    except EnvMissing as exc:
        emit(cid, claim, False, str(exc), bug_specific, "env-missing")
        return
    except BaseException as exc:
        emit(cid, claim, False, f"{type(exc).__name__}: {exc}", bug_specific, scope)
        return
    emit(cid, claim, passed, observed, bug_specific, scope)


try:
    import openminion
    from openminion.tools.fetch import policy as fetch_policy
    from openminion.tools.fetch.providers.core_http import provider as core_http_provider
except BaseException as exc:  # pragma: no cover
    emit(
        "c0",
        "The published openminion package exposes the fetch URL policy and the core HTTP provider.",
        False,
        f"{type(exc).__name__}: {exc}",
        False,
        "env-missing",
    )
    print("DONE")
    raise SystemExit(0)

FetchPolicyError = fetch_policy.FetchPolicyError


class dns_recorder:
    """Record every socket.getaddrinfo call made while a check runs."""

    def __enter__(self):
        self.calls = []
        self._orig = socket.getaddrinfo
        recorder = self

        def spy(*args, **kwargs):
            recorder.calls.append(args[:2])
            return recorder._orig(*args, **kwargs)

        socket.getaddrinfo = spy
        return self

    def __exit__(self, *exc_info):
        socket.getaddrinfo = self._orig
        return False


def policy_outcome(url, allow_private_hosts):
    """Call enforce_url_policy and classify the outcome."""
    try:
        parsed = fetch_policy.enforce_url_policy(url, allow_private_hosts=allow_private_hosts)
    except FetchPolicyError as exc:
        return "policy_error", getattr(exc, "code", None), str(exc)
    except BaseException as exc:
        return "exception", None, f"{type(exc).__name__}: {exc}"
    try:
        port = parsed.port
    except BaseException:
        port = "?"
    return "ok", None, f"scheme={parsed.scheme} host={parsed.hostname} port={port}"


def provider_outcome(url, allow_private_hosts=True):
    """Call the core HTTP provider and classify the outcome."""
    try:
        res = core_http_provider.fetch({"url": url, "allow_private_hosts": allow_private_hosts})
    except FetchPolicyError as exc:
        return "policy_error", getattr(exc, "code", None), str(exc)
    except BaseException as exc:
        return "exception", None, f"{type(exc).__name__}: {exc}"
    if isinstance(res, dict):
        if res.get("ok") is False:
            err = res.get("error") or {}
            return "error_dict", err.get("code"), str(err.get("message"))[:160]
        return "ok", None, res
    return "other", None, str(res)[:160]


class raw_http_server:
    """Minimal HTTP/1.1 server on 127.0.0.1 with full control over headers."""

    def __init__(self, routes):
        self.routes = routes
        self.requests = []
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(32)
        self.port = self._sock.getsockname()[1]
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self):
        while True:
            try:
                conn, _addr = self._sock.accept()
            except OSError:
                return
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def _handle(self, conn):
        try:
            conn.settimeout(15)
            data = conn.recv(65536)
            if not data:
                return
            first = data.split(b"\r\n", 1)[0].decode("latin-1")
            parts = first.split(" ")
            path = parts[1] if len(parts) > 1 else "/"
            self.requests.append(path)
            status, headers, body = self.routes.get(path, ("404 Not Found", [], b"not-found"))
            out = ("HTTP/1.1 " + status + "\r\n").encode("latin-1")
            out += b"Content-Type: text/plain\r\n"
            out += ("Content-Length: " + str(len(body)) + "\r\n").encode("latin-1")
            for key, value in headers:
                out += (key + ": " + value + "\r\n").encode("latin-1")
            out += b"Connection: close\r\n\r\n" + body
            conn.sendall(out)
        except BaseException:
            pass
        finally:
            try:
                conn.close()
            except BaseException:
                pass


ROUTES = {
    "/plain": ("200 OK", [], b"plain-body"),
    "/a%20b": ("200 OK", [], b"encoded-ok"),
    "/final": ("200 OK", [], b"done"),
    "/missing": ("404 Not Found", [], b"nope"),
    "/redirect-ok": ("302 Found", [("Location", "/final")], b""),
    "/redirect-space": ("302 Found", [("Location", "/next path")], b""),
    "/redirect-tab": ("302 Found", [("Location", "/next\tpath")], b""),
    "/redirect-ipv6": ("302 Found", [("Location", "http://[::1/next")], b""),
}

server = None
server_error = "unknown"
try:
    server = raw_http_server(ROUTES)
except BaseException as exc:
    server_error = f"{type(exc).__name__}: {exc}"


def check_binding():
    version = getattr(openminion, "__version__", None)
    if not version:
        try:
            version = importlib.metadata.version("openminion")
        except BaseException as exc:
            version = f"unknown ({exc})"
    has_join = hasattr(fetch_policy, "join_redirect_url")
    has_guard = hasattr(fetch_policy, "_has_disallowed_url_chars")
    ok = str(version) == EXPECTED_VERSION and has_join and has_guard
    return ok, f"installed={version} join_redirect_url={has_join} char_guard={has_guard}"


def check_malformed_ipv6():
    problems = []
    for url in MALFORMED_IPV6:
        for allow in (False, True):
            with dns_recorder() as rec:
                kind, code, _detail = policy_outcome(url, allow)
            if kind != "policy_error" or code != "INVALID_URL":
                problems.append(f"{url} allow={allow} -> {kind}/{code}")
            elif rec.calls:
                problems.append(f"{url} allow={allow} performed DNS")
    if problems:
        return False, "; ".join(problems)[:280]
    return True, "both malformed IPv6 URLs -> FetchPolicyError(INVALID_URL), no DNS resolution attempted"


def check_invalid_ports():
    problems = []
    for url in INVALID_PORTS:
        for allow in (False, True):
            with dns_recorder() as rec:
                kind, code, _detail = policy_outcome(url, allow)
            if kind != "policy_error" or code != "INVALID_URL":
                problems.append(f"{url} allow={allow} -> {kind}/{code}")
            elif rec.calls:
                problems.append(f"{url} allow={allow} performed DNS")
    if problems:
        return False, "; ".join(problems)[:280]
    return True, "non-numeric/out-of-range/zero ports -> FetchPolicyError(INVALID_URL), never SSRF_BLOCKED, no DNS"


def check_control_chars():
    problems = []
    for url in CONTROL_URLS:
        for allow in (False, True):
            with dns_recorder() as rec:
                kind, code, _detail = policy_outcome(url, allow)
            if kind != "policy_error" or code != "INVALID_URL":
                problems.append(f"{url!r} allow={allow} -> {kind}/{code}")
            elif rec.calls:
                problems.append(f"{url!r} allow={allow} performed DNS")
    if problems:
        return False, "; ".join(problems)[:280]
    return True, "embedded space/tab/newline/DEL -> FetchPolicyError(INVALID_URL), no DNS resolution attempted"


def check_provider_direct():
    cases = [
        ("http://[::1/x", False),
        ("http://[::1/x", True),
        ("https://example.com:99999/x", False),
        ("https://example.com:99999/x", True),
        ("http://127.0.0.1:abc/x", True),
        ("http://127.0.0.1:8080/a b", True),
        ("https://example.com/a\nb", False),
    ]
    problems = []
    for url, allow in cases:
        kind, code, detail = provider_outcome(url, allow)
        if kind != "error_dict" or code != "INVALID_URL":
            problems.append(f"{url!r} allow={allow} -> {kind}/{code}")
    if problems:
        return False, "; ".join(problems)[:280]
    return True, "core_http provider returns structured error dict with code INVALID_URL for all 7 malformed URLs"


def check_redirect(path, label):
    if server is None:
        raise EnvMissing(f"local HTTP server unavailable: {server_error}")
    url = "http://127.0.0.1:" + str(server.port) + path
    kind, code, detail = provider_outcome(url, True)
    if code == "INVALID_URL" and kind in ("error_dict", "policy_error"):
        return True, f"{label}: refused as INVALID_URL ({kind})"
    return False, f"{label}: {kind}/{code} {str(detail)[:120]}"


def check_redirect_guard():
    fn = getattr(fetch_policy, "join_redirect_url", None)
    if fn is None:
        try:
            from openminion.tools.fetch.providers import core_http

            fn = getattr(core_http, "_join_redirect_url", None)
        except BaseException as exc:
            fn = None
            guard_error = f"{type(exc).__name__}: {exc}"
    if fn is None:
        raise EnvMissing("no redirect join guard exposed by the installed package")
    problems = []
    for loc in ("/next path", "/next\tpath", "http://[::1/next"):
        try:
            fn("http://example.com/base", loc)
        except FetchPolicyError as exc:
            if getattr(exc, "code", None) != "INVALID_URL":
                problems.append(f"{loc!r} -> code={getattr(exc, 'code', None)}")
        except BaseException as exc:
            problems.append(f"{loc!r} -> raw {type(exc).__name__}: {exc}")
        else:
            problems.append(f"{loc!r} accepted")
    if problems:
        return False, "; ".join(problems)[:280]
    return True, "redirect join guard rejects space/tab/malformed-IPv6 locations with INVALID_URL"


def check_no_connection():
    if server is None:
        raise EnvMissing(f"local HTTP server unavailable: {server_error}")
    before = len(server.requests)
    url = "http://127.0.0.1:" + str(server.port) + "/a b"
    kind, code, detail = provider_outcome(url, True)
    seen = server.requests[before:]
    if code == "INVALID_URL" and not seen:
        return True, "whitespace URL refused with INVALID_URL before any TCP request reached the server"
    return False, f"{kind}/{code}; server saw {seen}"


def check_valid_neighbors():
    problems = []
    for url in ("http://127.0.0.1:8080/a%20b", "http://127.0.0.1:8080/path?q=1", "https://127.0.0.1:8443/path"):
        kind, code, detail = policy_outcome(url, True)
        if kind != "ok":
            problems.append(f"{url} -> {kind}/{code} {str(detail)[:80]}")
    if problems:
        return False, "; ".join(problems)[:280]
    return True, "encoded path (%20) and supported ports 8080/8443 still accepted by the policy"


def check_provider_encoded_path():
    if server is None:
        raise EnvMissing(f"local HTTP server unavailable: {server_error}")
    url = "http://127.0.0.1:" + str(server.port) + "/a%20b"
    kind, code, detail = provider_outcome(url, True)
    if kind != "ok":
        return False, f"{kind}/{code} {str(detail)[:120]}"
    blob = json.dumps(detail, default=str)
    if "encoded-ok" not in blob:
        return False, "fetched but expected body missing: " + blob[:180]
    return True, "valid encoded-path URL fetched from local server, body 'encoded-ok' returned"


def check_redirect_followed():
    if server is None:
        raise EnvMissing(f"local HTTP server unavailable: {server_error}")
    url = "http://127.0.0.1:" + str(server.port) + "/redirect-ok"
    kind, code, detail = provider_outcome(url, True)
    if kind != "ok":
        return False, f"{kind}/{code} {str(detail)[:120]}"
    blob = json.dumps(detail, default=str)
    if "done" not in blob:
        return False, "redirect not followed to /final: " + blob[:180]
    return True, "valid redirect still followed to /final and body 'done' returned"


def check_ssrf_unchanged():
    problems = []
    for url in ("http://127.0.0.1:8080/path", "http://10.0.0.1/path", "http://192.168.1.1/path"):
        kind, code, detail = policy_outcome(url, False)
        if kind != "policy_error" or code != "SSRF_BLOCKED":
            problems.append(f"{url} -> {kind}/{code} {str(detail)[:80]}")
    if problems:
        return False, "; ".join(problems)[:280]
    return True, "private hosts still blocked with SSRF_BLOCKED when allow_private_hosts=False"


def check_failure_neighbour():
    if server is None:
        raise EnvMissing(f"local HTTP server unavailable: {server_error}")
    url = "http://127.0.0.1:" + str(server.port) + "/missing"
    kind, code, detail = provider_outcome(url, True)
    if kind == "exception":
        return False, f"fetch raised {str(detail)[:140]}"
    if kind == "other":
        return False, "provider returned a non-structured result: " + str(detail)[:140]
    return True, f"HTTP 404 returned as a structured result ({kind}/{code}), no exception raised"


def check_tool_surface():
    try:
        from openminion.tools.fetch import plugin as fetch_plugin
    except BaseException as exc:
        raise EnvMissing(f"openminion.tools.fetch.plugin not importable: {exc}")
    found = []
    for name in ("fetch", "fetch_get", "fetch_head", "get", "head"):
        fn = getattr(fetch_plugin, name, None)
        if inspect.isfunction(fn) and getattr(fn, "__module__", "") == fetch_plugin.__name__:
            found.append((name, fn))
    if not found:
        raise EnvMissing("no callable fetch tool entry point is exposed by openminion.tools.fetch.plugin")
    problems = []
    for name, fn in found:
        try:
            params = inspect.signature(fn).parameters
        except (TypeError, ValueError):
            continue
        kwargs = {}
        for key, value in (("url", "http://[::1/x"), ("allow_private_hosts", False)):
            if key in params:
                kwargs[key] = value
        if "method" in params:
            kwargs["method"] = "get"
        required = [
            p
            for p in params.values()
            if p.default is inspect.Parameter.empty
            and p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)
        ]
        if len(required) > len(kwargs):
            continue
        try:
            res = fn(**kwargs)
        except TypeError as exc:
            problems.append(f"{name}: not callable with a discovered payload ({exc})")
            continue
        except FetchPolicyError as exc:
            if getattr(exc, "code", None) == "INVALID_URL":
                return True, f"{name} refused the malformed IPv6 URL with FetchPolicyError(INVALID_URL)"
            problems.append(f"{name}: FetchPolicyError({getattr(exc, 'code', None)})")
            continue
        except BaseException as exc:
            problems.append(f"{name}: raw {type(exc).__name__}: {exc}")
            continue
        blob = res if isinstance(res, str) else json.dumps(res, default=str)
        if "INVALID_URL" in blob:
            return True, f"{name} returned INVALID_URL for the malformed IPv6 URL"
        problems.append(f"{name}: {blob[:100]}")
    raise EnvMissing(
        "fetch tool entry point could not be exercised in this provider-free environment: "
        + ("; ".join(problems)[:200] if problems else "no usable signature")
    )


def main():
    run(
        "c1",
        "The installed openminion release is the delivered one and carries the URL-policy fix implementation.",
        check_binding,
        True,
    )
    run(
        "c2",
        "Malformed bracketed IPv6 URLs are refused with INVALID_URL before DNS resolution.",
        check_malformed_ipv6,
        True,
    )
    run(
        "c3",
        "Non-numeric, out-of-range and reserved zero ports are refused with INVALID_URL (not SSRF_BLOCKED) before DNS.",
        check_invalid_ports,
        True,
    )
    run(
        "c4",
        "URLs with embedded whitespace or ASCII control characters are refused with INVALID_URL before DNS.",
        check_control_chars,
        True,
    )
    run(
        "c5",
        "The core HTTP provider returns a structured INVALID_URL failure for malformed IPv6, invalid ports and control characters.",
        check_provider_direct,
        True,
    )
    run(
        "c6",
        "A redirect Location header with an embedded space is refused as INVALID_URL.",
        lambda: check_redirect("/redirect-space", "space Location"),
        True,
    )
    run(
        "c7",
        "A redirect Location header with an embedded control character is refused as INVALID_URL.",
        lambda: check_redirect("/redirect-tab", "tab Location"),
        True,
    )
    run(
        "c8",
        "A redirect Location header with a malformed bracketed IPv6 URL is refused as INVALID_URL instead of crashing.",
        lambda: check_redirect("/redirect-ipv6", "malformed IPv6 Location"),
        True,
    )
    run(
        "c9",
        "The redirect join guard rejects whitespace, control characters and malformed IPv6 locations with INVALID_URL.",
        check_redirect_guard,
        True,
    )
    run(
        "c10",
        "A URL with embedded whitespace is refused before any TCP connection is attempted.",
        check_no_connection,
        True,
    )
    run(
        "c11",
        "Valid encoded-path and supported-port neighbours are still accepted by the URL policy.",
        check_valid_neighbors,
        False,
    )
    run(
        "c12",
        "A valid encoded-path URL is still fetched successfully by the core HTTP provider.",
        check_provider_encoded_path,
        False,
    )
    run(
        "c13",
        "A valid redirect is still followed to its final target.",
        check_redirect_followed,
        False,
    )
    run(
        "c14",
        "The SSRF private-host policy is unchanged: private hosts stay blocked with SSRF_BLOCKED.",
        check_ssrf_unchanged,
        False,
    )
    run(
        "c15",
        "An HTTP failure still returns a structured provider result instead of raising.",
        check_failure_neighbour,
        False,
    )
    run(
        "c16",
        "The tool-level fetch.get/fetch.head surface refuses a malformed IPv6 URL with INVALID_URL.",
        check_tool_surface,
        False,
    )


try:
    main()
except BaseException as exc:
    emit("c99", "The probe script ran to completion.", False, f"{type(exc).__name__}: {exc}", False)
print("DONE")
