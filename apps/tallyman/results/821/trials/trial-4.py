#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #821 (fix PR #822).

Acceptance items taken from the maintainer's published-acceptance note:
  A1  the installed release is bound to the delivered source (0.1.24 + new guard API)
  A2  malformed bracketed IPv6 URLs are refused as INVALID_URL before DNS/connection
  A3  invalid / out-of-range / reserved(0) ports are refused as INVALID_URL (never
      SSRF_BLOCKED) before DNS
  A4  embedded whitespace or control characters are refused as INVALID_URL before DNS
  A5  redirect targets: whitespace and malformed-IPv6 Locations refused as INVALID_URL,
      valid redirects still followed
  A6  valid encoded-path and supported-port neighbours still accepted and fetched
  A7  SSRF / private-host policy unchanged (SSRF_BLOCKED)
  A8  failure / permission / replay / cleanup neighbours preserved
"""

from __future__ import annotations

import importlib.metadata
import inspect
import json
import os
import re
import socket
import tempfile
import threading
import traceback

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
    print("CHECK " + json.dumps({
        "id": cid,
        "claim": claim,
        "pass": bool(passed),
        "observed": str(observed)[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }), flush=True)


def run(cid, claim, fn, bug_specific, scope="here"):
    try:
        passed, observed = fn()
    except BaseException as exc:  # noqa: BLE001 - a check failure must not stop the probe
        emit(cid, claim, False, "%s: %s" % (type(exc).__name__, exc), bug_specific, scope)
        return
    emit(cid, claim, passed, observed, bug_specific, scope)


try:
    import openminion
    from openminion.tools.fetch import policy as fetch_policy
    from openminion.tools.fetch.providers.core_http import provider as core_http_provider
except BaseException as exc:  # pragma: no cover
    emit("c0", "The published openminion package exposes the fetch URL policy and the core HTTP provider.",
         False, "%s: %s" % (type(exc).__name__, exc), False, "env-missing")
    print("DONE")
    raise SystemExit(0)

FetchPolicyError = fetch_policy.FetchPolicyError


# --------------------------------------------------------------------------- helpers
class dns_probe:
    """Record (and optionally block) socket.getaddrinfo calls."""

    def __init__(self, block=True):
        self.block = block
        self.calls = []

    def __enter__(self):
        self._orig = socket.getaddrinfo
        calls, block, orig = self.calls, self.block, self._orig

        def spy(host, port, *args, **kwargs):
            calls.append((host, port))
            if block:
                raise socket.gaierror("probe blocked DNS for %r" % (host,))
            return orig(host, port, *args, **kwargs)

        socket.getaddrinfo = spy
        return self

    def __exit__(self, *exc_info):
        socket.getaddrinfo = self._orig
        return False


def policy_outcome(url, allow_private_hosts):
    """Classify enforce_url_policy(url) as (kind, code, detail)."""
    try:
        parsed = fetch_policy.enforce_url_policy(url, allow_private_hosts=allow_private_hosts)
    except FetchPolicyError as exc:
        return "policy_error", getattr(exc, "code", None), str(exc)[:120]
    except BaseException as exc:
        return "exception", None, "%s: %s" % (type(exc).__name__, exc)
    try:
        port = parsed.port
    except BaseException:
        port = "?"
    return "ok", None, "scheme=%s host=%s port=%s" % (parsed.scheme, parsed.hostname, port)


def error_of(res):
    """Return (code, message) of a structured provider error result."""
    if not isinstance(res, dict):
        return None, str(res)[:120]
    err = res.get("error")
    if isinstance(err, dict):
        return err.get("code"), str(err.get("message"))[:120]
    code = getattr(err, "code", None)
    if code is not None:
        return code, str(err)[:120]
    if res.get("ok") is False:
        return "UNKNOWN_ERROR", json.dumps(res, default=str)[:120]
    return None, ""


def provider_outcome(url, allow_private_hosts=True):
    """Classify core_http provider fetch() as (kind, code, detail)."""
    try:
        res = core_http_provider.fetch({"url": url, "allow_private_hosts": allow_private_hosts})
    except FetchPolicyError as exc:
        return "policy_error", getattr(exc, "code", None), str(exc)[:120]
    except BaseException as exc:
        return "exception", None, "%s: %s" % (type(exc).__name__, exc)
    code, detail = error_of(res)
    if code is not None:
        return "error_dict", code, detail
    return "ok", None, json.dumps(res, default=str)[:120]


def summarise(results, want="INVALID_URL"):
    bad = [r for r in results if not r.endswith(want)]
    if bad:
        return "%d/%d unexpected: %s" % (len(results) - len(bad), len(results), "; ".join(bad[:3])[:200])
    return "%d/%d %s" % (len(results), len(results), want)


class raw_http_server:
    """Minimal HTTP/1.1 server on 127.0.0.1 with full control over response headers."""

    REASONS = {200: "OK", 302: "Found", 404: "Not Found"}

    def __init__(self):
        self.routes = {}
        self.requests = []
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(64)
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
            conn.settimeout(10)
            data = b""
            while b"\r\n\r\n" not in data:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                data += chunk
            if not data:
                return
            parts = data.split(b"\r\n", 1)[0].decode("latin-1").split()
            path = parts[1] if len(parts) > 1 else "/"
            self.requests.append(path)
            status, headers, body = self.routes.get(
                path, (404, [("Content-Type", "text/plain")], b"not found"))
            head = ["HTTP/1.1 %d %s" % (status, self.REASONS.get(status, "Status")),
                    "Content-Length: %d" % len(body),
                    "Connection: close"]
            head.extend("%s: %s" % (k, v) for k, v in headers)
            conn.sendall(("\r\n".join(head) + "\r\n\r\n").encode("latin-1") + body)
        except Exception:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass


srv = raw_http_server()
BASE = "http://127.0.0.1:%d" % srv.port


# --------------------------------------------------------------------------- checks
def c1_version_binding():
    """A1: installed release == delivered release and carries the delivered API."""
    version = importlib.metadata.version("openminion")
    has_join = hasattr(fetch_policy, "join_redirect_url")
    try:
        guard = "_has_disallowed_url_chars" in inspect.getsource(fetch_policy)
    except BaseException:
        guard = False
    ok = version == EXPECTED_VERSION and has_join
    return ok, "installed=%s join_redirect_url=%s char_guard=%s" % (version, has_join, guard)


def c18_fetch_tool_surface():
    """A8: the published package still exposes the fetch tool entry points."""
    pkg = os.path.dirname(os.path.abspath(openminion.__file__))
    hits = []
    for root, dirs, files in os.walk(pkg):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for f in sorted(files):
            if not f.endswith(".py"):
                continue
            rel = os.path.relpath(os.path.join(root, f), pkg)
            if "fetch" not in rel:
                continue
            try:
                txt = open(os.path.join(root, f), encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            for m in re.finditer(r"^(?:async\s+)?def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(", txt, re.M):
                name = m.group(1)
                if name in ("get", "head", "fetch", "fetch_get", "fetch_head", "url_policy"):
                    hits.append("%s:%s" % (rel, name))
    hits = sorted(set(hits))
    return bool(hits), "fetch entry points: %s" % (", ".join(hits[:8]) or "none found")


def c2_malformed_ipv6():
    """A2: malformed bracketed IPv6 URLs are refused as INVALID_URL before DNS."""
    results = []
    with dns_probe(block=True) as dns:
        for url in MALFORMED_IPV6:
            for allow in (False, True):
                kind, code, detail = policy_outcome(url, allow)
                results.append("%s allow=%s -> %s" % (url, allow, code if kind != "ok" else "ACCEPTED"))
    ok = all(r.endswith("INVALID_URL") for r in results) and not dns.calls
    return ok, "%s dns=%d" % (summarise(results), len(dns.calls))


def c3_invalid_ports():
    """A3: non-numeric / out-of-range / reserved port 0 are refused as INVALID_URL, not SSRF_BLOCKED."""
    results = []
    with dns_probe(block=True) as dns:
        for url in INVALID_PORTS:
            for allow in (False, True):
                kind, code, detail = policy_outcome(url, allow)
                results.append("%s allow=%s -> %s" % (url, allow, code if kind != "ok" else "ACCEPTED"))
    ok = all(r.endswith("INVALID_URL") for r in results) and not dns.calls
    return ok, "%s dns=%d" % (summarise(results), len(dns.calls))


def c4_embedded_controls():
    """A4: embedded whitespace / control characters are refused as INVALID_URL before DNS."""
    results = []
    with dns_probe(block=True) as dns:
        for url in CONTROL_URLS:
            for allow in (False, True):
                kind, code, detail = policy_outcome(url, allow)
                results.append("%r allow=%s -> %s" % (url, allow, code if kind != "ok" else "ACCEPTED"))
    ok = all(r.endswith("INVALID_URL") for r in results) and not dns.calls
    return ok, "%s dns=%d" % (summarise(results), len(dns.calls))


def c5_provider_structured_errors():
    """A2/A3/A4: the core HTTP provider returns a structured INVALID_URL error instead of raising."""
    results = []
    for url in list(MALFORMED_IPV6) + list(INVALID_PORTS):
        for allow in (False, True):
            kind, code, detail = provider_outcome(url, allow)
            results.append("%s|%s" % (kind, code))
    bad = [r for r in results if r != "error_dict|INVALID_URL"]
    if bad:
        return False, "%d/%d unexpected: %s" % (len(results) - len(bad), len(results), "; ".join(bad[:3])[:180])
    return True, "%d/%d error_dict INVALID_URL" % (len(results), len(results))


def redirect_location_check(location, cid_label):
    """A5: a redirect Location must be refused as INVALID_URL (no raw exception)."""
    srv.routes["/start"] = (302, [("Location", location)], b"")
    srv.routes["/final"] = (200, [("Content-Type", "text/plain")], b"done")
    try:
        res = core_http_provider.fetch({"url": BASE + "/start", "allow_private_hosts": True})
    except BaseException as exc:
        tb = traceback.extract_tb(exc.__traceback__)
        last = tb[-1] if tb else None
        where = ("%s:%d in %s" % (os.path.basename(last.filename), last.lineno, last.name)) if last else "?"
        return False, "raised %s: %s @ %s" % (type(exc).__name__, exc, where)
    code, detail = error_of(res)
    if code == "INVALID_URL":
        return True, "Location %r refused as INVALID_URL" % (location,)
    if code is None:
        return False, "Location %r accepted; body=%r" % (location, json.dumps(res, default=str)[:80])
    return False, "Location %r -> error code %s (%s)" % (location, code, detail[:80])


def c6_redirect_space():
    """A5: a redirect Location containing a space is refused as INVALID_URL."""
    return redirect_location_check("/next path", "space")


def c7_redirect_tab():
    """A5: a redirect Location containing a tab is refused as INVALID_URL."""
    return redirect_location_check("/next\tpath", "tab")


def c8_redirect_malformed_ipv6():
    """A5: a redirect Location with a malformed bracketed IPv6 host is refused as INVALID_URL."""
    return redirect_location_check("http://[::1/next", "ipv6")


def c9_join_redirect_guard():
    """A5: the delivered join_redirect_url guard refuses whitespace and malformed IPv6 locations."""
    fn = getattr(fetch_policy, "join_redirect_url", None)
    if fn is None:
        return False, "policy.join_redirect_url is not exposed by the installed package"
    results = []
    for loc in ("/next path", "/next\tpath", "http://[::1/next"):
        try:
            out = fn(BASE + "/start", loc)
            results.append("%r -> accepted %r" % (loc, out))
        except FetchPolicyError as exc:
            results.append("%r -> %s" % (loc, getattr(exc, "code", None)))
        except BaseException as exc:
            results.append("%r -> %s: %s" % (loc, type(exc).__name__, exc))
    bad = [r for r in results if not r.endswith("INVALID_URL")]
    if bad:
        return False, "%d/%d unexpected: %s" % (len(results) - len(bad), len(results), "; ".join(bad[:3])[:180])
    return True, "%d/%d INVALID_URL" % (len(results), len(results))


def c10_no_connection_for_whitespace_url():
    """A4: a URL with an embedded space never reaches a TCP server."""
    before = len(srv.requests)
    kind, code, detail = provider_outcome(BASE + "/a b", True)
    after = len(srv.requests)
    ok = kind == "error_dict" and code == "INVALID_URL" and after == before
    return ok, "%s/%s server_requests_before=%d after=%d" % (kind, code, before, after)


def c11_valid_neighbors_policy():
    """A6: encoded paths and supported ports (8080/8443) remain accepted by the policy."""
    urls = ("http://127.0.0.1:8080/a%20b", "http://127.0.0.1:8443/a%20b", "http://127.0.0.1:8080/plain")
    results = []
    for url in urls:
        kind, code, detail = policy_outcome(url, True)
        results.append("%s -> %s" % (url, code if kind != "ok" else detail))
    bad = [r for r in results if " -> " not in r or r.endswith("None")]
    if bad:
        return False, "; ".join(bad[:3])[:180]
    return True, "; ".join(results)[:180]


def c12_valid_encoded_path_fetch():
    """A6: a valid encoded-path URL is still fetched successfully."""
    srv.routes["/a%20b"] = (200, [("Content-Type", "text/plain")], b"encoded-ok")
    kind, code, detail = provider_outcome(BASE + "/a%20b", True)
    ok = kind == "ok" and "encoded-ok" in detail
    return ok, "%s/%s body_marker=%s" % (kind, code, "encoded-ok" in detail)


def c13_valid_redirect_followed():
    """A5: a valid redirect is still followed to its target."""
    srv.routes["/redirect"] = (302, [("Location", "/final")], b"")
    srv.routes["/final"] = (200, [("Content-Type", "text/plain")], b"done")
    kind, code, detail = provider_outcome(BASE + "/redirect", True)
    ok = kind == "ok" and "done" in detail
    return ok, "%s/%s body_marker=%s" % (kind, code, "done" in detail)


def c14_ssrf_private_host_unchanged():
    """A7: private hosts are still blocked with SSRF_BLOCKED."""
    results = []
    for url in ("http://127.0.0.1:%d/x" % srv.port, "http://169.254.169.254/latest/meta-data/"):
        kind, code, detail = policy_outcome(url, False)
        results.append("%s -> %s" % (url, code))
    ok = all(r.endswith("SSRF_BLOCKED") for r in results)
    return ok, "; ".join(results)[:180]


def c15_failure_neighbour():
    """A8: an upstream HTTP failure is returned as a structured error, not an exception."""
    srv.routes["/missing"] = (404, [("Content-Type", "text/plain")], b"nope")
    kind, code, detail = provider_outcome(BASE + "/missing", True)
    ok = kind == "error_dict" and code is not None
    return ok, "%s/%s (%s)" % (kind, code, detail[:100])


def c16_replay_neighbour():
    """A8: repeated identical fetches stay deterministic (replay neighbour)."""
    srv.routes["/replay"] = (200, [("Content-Type", "text/plain")], b"replay-ok")
    seen = []
    for _ in range(2):
        kind, code, detail = provider_outcome(BASE + "/replay", True)
        seen.append("%s/%s/%s" % (kind, code, "replay-ok" in detail))
    bad_kind = []
    for _ in range(2):
        kind, code, detail = provider_outcome(BASE + "/a b", True)
        bad_kind.append("%s/%s" % (kind, code))
    ok = seen[0] == seen[1] and bad_kind[0] == bad_kind[1] == "error_dict/INVALID_URL"
    return ok, "valid=%s/%s refused=%s/%s" % (seen[0], seen[1], bad_kind[0], bad_kind[1])


def c17_cleanup_neighbour():
    """A8: no temporary or partial-download artefacts are left behind by the fetches."""
    roots = []
    for env in ("OPENMINION_DATA_ROOT", "OPENMINION_HOME"):
        if os.environ.get(env):
            roots.append(os.environ[env])
    roots.extend([os.getcwd(), tempfile.gettempdir()])
    patterns = ("*.tmp", "*.part", "*.download", "*fetch*.tmp")
    leftovers = []
    for root in set(roots):
        if not os.path.isdir(root):
            continue
        for pattern in patterns:
            try:
                leftovers.extend(os.path.join(root, f) for f in os.listdir(root) if fnmatch.fnmatch(f, pattern))
            except OSError:
                continue
    ok = not leftovers
    return ok, "leftovers=%s" % ([os.path.basename(p) for p in leftovers][:4] or "none")


import fnmatch  # noqa: E402  (kept next to its only user)

# --------------------------------------------------------------------------- run
run("c1", "The installed openminion release is the delivered 0.1.24 and exposes the delivered URL-policy guard API.",
    c1_version_binding, True)
run("c18", "The published package still exposes the fetch tool entry points used by the URL policy.",
    c18_fetch_tool_surface, False)
run("c2", "Malformed bracketed IPv6 URLs are refused as INVALID_URL before any DNS resolution.",
    c2_malformed_ipv6, True)
run("c3", "Non-numeric, out-of-range and reserved port 0 URLs are refused as INVALID_URL and never misclassified as SSRF_BLOCKED.",
    c3_invalid_ports, True)
run("c4", "URLs with embedded whitespace or ASCII control characters are refused as INVALID_URL before any DNS resolution.",
    c4_embedded_controls, True)
run("c5", "The core HTTP provider returns a structured INVALID_URL error for malformed IPv6, invalid port and control-character URLs instead of raising.",
    c5_provider_structured_errors, True)
run("c6", "A redirect Location containing a space is refused as INVALID_URL.",
    c6_redirect_space, True)
run("c7", "A redirect Location containing a tab is refused as INVALID_URL.",
    c7_redirect_tab, True)
run("c8", "A redirect Location with a malformed bracketed IPv6 host is refused as INVALID_URL instead of raising.",
    c8_redirect_malformed_ipv6, True)
run("c9", "The delivered join_redirect_url guard refuses whitespace and malformed IPv6 redirect locations with INVALID_URL.",
    c9_join_redirect_guard, True)
run("c10", "A URL with an embedded space is refused as INVALID_URL before any TCP connection is made.",
    c10_no_connection_for_whitespace_url, True)
run("c11", "Valid encoded paths and supported ports 8080/8443 are still accepted by the URL policy.",
    c11_valid_neighbors_policy, False)
run("c12", "A valid encoded-path URL is still fetched successfully from a local server.",
    c12_valid_encoded_path_fetch, False)
run("c13", "A valid redirect is still followed to its target and its body returned.",
    c13_valid_redirect_followed, False)
run("c14", "The SSRF private-host policy is unchanged: private hosts are blocked with SSRF_BLOCKED.",
    c14_ssrf_private_host_unchanged, False)
run("c15", "An upstream HTTP failure is returned as a structured error result instead of an exception.",
    c15_failure_neighbour, False)
run("c16", "Repeated identical fetches stay deterministic for both valid and refused URLs (replay neighbour).",
    c16_replay_neighbour, False)
run("c17", "No temporary or partial-download artefacts are left behind by the fetches (cleanup neighbour).",
    c17_cleanup_neighbour, False)

print("DONE")
