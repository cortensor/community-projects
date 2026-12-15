"""#821 fetch URL policy crashes or misclassifies malformed IPv6 URLs, invalid/zero ports, and embedded whitespace or control characters.

Accepted fix: PR #822 "reject malformed IPv6, ports, and control chars in fetch URLs" (merged 2026-11-21).
What is tested: core_http.fetch on a non-numeric port, embedded space, unclosed IPv6 bracket and an
out-of-range port. Bug: it raises the raw parse error (http.client.InvalidURL or ValueError, the
types the unfixed code raises) or returns a code other than INVALID_URL (old: SSRF_BLOCKED for the
bad port). Fixed: every case returns error code INVALID_URL. Any other exception = could not run.
None of these cases reach the network (they fail at parse/port validation).
Source: reporter's snippet adapted.
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

import http.client

from openminion.tools.fetch.providers.core_http import provider as core_http

bugs, fixed = [], []
for url, allow in (
    ("http://127.0.0.1:abc/x", True),
    ("http://127.0.0.1:8080/a b", True),
    ("http://[::1/x", False),
    ("https://example.com:99999/x", False),
):
    try:
        res = core_http.fetch({"url": url, "allow_private_hosts": allow})
    except (http.client.InvalidURL, ValueError) as exc:
        bugs.append(f"{url} raised {type(exc).__name__}")
        continue
    code = ((res or {}).get("error") or {}).get("code") if isinstance(res, dict) else None
    if code == "INVALID_URL":
        fixed.append(url)
    else:
        bugs.append(f"{url} -> {code}")

if bugs:
    print("BUG: " + "; ".join(bugs))
    sys.exit(1)
print("FIXED: all malformed URLs return INVALID_URL")
sys.exit(0)
