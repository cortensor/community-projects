"""On Windows, OpenMinion cannot talk to any stdio MCP server.

The stdio transport waits for server output with `selectors.DefaultSelector().select()` on the subprocess's
stdout pipe. On Windows `select()` only accepts sockets, so the first read raises
`OSError: [WinError 10038] An operation was attempted on something that is not a socket`.
The server here is a minimal MCP stdio server (initialize + tools/list); no model or network is used.
"""
import json, os, subprocess, sys, tempfile, textwrap
from pathlib import Path

home = Path(tempfile.mkdtemp(prefix="om-mcp-"))
env = dict(os.environ, OPENMINION_HOME=str(home), OPENMINION_DATA_ROOT=str(home / ".openminion"),
           PYTHONIOENCODING="utf-8")
cfg = home / ".openminion" / "agents.json"

server = home / "tiny_server.py"
server.write_text(textwrap.dedent('''
    import json, sys
    for line in sys.stdin:
        msg = json.loads(line)
        if "id" not in msg:
            continue
        if msg["method"] == "initialize":
            result = {"protocolVersion": msg["params"].get("protocolVersion", "2025-06-18"),
                      "capabilities": {"tools": {}}, "serverInfo": {"name": "tiny", "version": "0"}}
        elif msg["method"] == "tools/list":
            result = {"tools": [{"name": "ping", "description": "ping", "inputSchema": {"type": "object"}}]}
        else:
            result = {}
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result}) + "\\n")
        sys.stdout.flush()
'''), encoding="utf-8")

def om(*args):
    r = subprocess.run([sys.executable, "-m", "openminion", "--config", str(cfg), *args],
                       env=env, capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()

import openminion
print("openminion", openminion.__version__, sys.platform)
subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"], env=env, capture_output=True)
print("mcp add:", om("mcp", "add", "tiny", "--trusted", "--command", sys.executable, str(server))[0])
code, out = om("mcp", "test", "tiny")
print("mcp test exit", code)
print(out[-400:])
