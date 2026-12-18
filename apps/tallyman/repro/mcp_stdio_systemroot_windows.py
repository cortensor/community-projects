"""On Windows, a stdio MCP server started with the default sandbox has no SystemRoot, so asyncio cannot load.

`StdioMCPTransport` builds the child's environment from `stdio_sandbox.inherit_env_allowlist`, which is empty by
default, so the server starts with an empty environment. Without `SystemRoot` a Windows process cannot load the
Winsock providers, and `import asyncio` fails at `import _overlapped` with WinError 10106. Reported as
openminion#1292. On a released wheel the transport first fails with WinError 10038 (openminion#1224); run this with
the change from openminion#1291 applied to see the next failure. No model or network is used.
"""
import sys
import tempfile
import textwrap
from pathlib import Path

import openminion
from openminion.base.config.mcp import MCPServerConfig, MCPStdioSandboxConfig
from openminion.tools.mcp.transport import MCPServerUnavailableError, MCPTimeoutError, StdioMCPTransport

server = Path(tempfile.mkdtemp(prefix="om-sysroot-")) / "asyncio_server.py"
server.write_text(textwrap.dedent('''
    import asyncio, json, sys
    for line in sys.stdin:
        msg = json.loads(line)
        if "id" in msg:
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": {"ok": True}}) + "\\n")
            sys.stdout.flush()
'''), encoding="utf-8")
print("openminion", openminion.__version__, sys.platform, sys.version.split()[0])
for label, inherit in [("default sandbox env", []), ('inherit_env_allowlist=["SYSTEMROOT"]', ["SYSTEMROOT"])]:
    transport = StdioMCPTransport(MCPServerConfig(
        name="asyncio-server", command=[sys.executable, str(server)], trusted=True,
        stdio_sandbox=MCPStdioSandboxConfig(inherit_env_allowlist=inherit)))
    transport.start()
    try:
        print(label, "->", transport.request(method="ping", params={}, timeout_seconds=15))
    except (MCPServerUnavailableError, MCPTimeoutError) as exc:
        tail = (getattr(exc, "details", None) or {}).get("mcp_stderr_tail", "")
        print(label, "->", type(exc).__name__, "|", tail.strip().splitlines()[-1] if tail else exc)
    finally:
        transport.close()
