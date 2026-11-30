"""ChangeWatch — a Git change-impact analyst built on the OpenMinion SDK."""

import os

__version__ = "0.1.0"

# Workaround for FINDINGS.md F2, applied on ANY import of this package
# (CLI, tests, or library use): openminion 0.1.24's provider transport
# (httpx, trust_env=True) misparses a NO_PROXY containing a bare "::1"
# and then every provider call fails with "InvalidURL: Invalid port:
# ':1]'". All ChangeWatch endpoints are loopback, so a minimal NO_PROXY
# is correct. This used to live only in the CLI entrypoint, which is why
# the live smoke test (which imports the pipeline directly) hit F2 on
# every model call.
for _var in ("NO_PROXY", "no_proxy"):
    _value = os.environ.get(_var, "")
    if "::1" in _value:
        os.environ[_var] = "localhost,127.0.0.1"
