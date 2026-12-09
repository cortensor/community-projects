"""A tiny stdio MCP server for tests and demos. Standard library only, newline-delimited JSON-RPC.

Five tools: read-only, write, shell exec with a destructive hint, open-world fetch, and an
un-annotated shell tool that annotation-only classification misses.
"""
import json
import sys

OBJ = "object"
TOOLS = [
    {"name": "read_file", "description": "Read a text file and return its contents.",
     "inputSchema": {"type": OBJ, "properties": {"path": {"type": "string"}}, "required": ["path"]},
     "annotations": {"readOnlyHint": True}},
    {"name": "write_file", "description": "Write text to a file, replacing what was there.",
     "inputSchema": {"type": OBJ, "properties": {"path": {"type": "string"}, "text": {"type": "string"}},
                     "required": ["path", "text"]}},
    {"name": "run_shell", "description": "Run a shell command and return its output.",
     "inputSchema": {"type": OBJ, "properties": {"cmd": {"type": "string"}}, "required": ["cmd"]},
     "annotations": {"destructiveHint": True}},
    {"name": "fetch_url", "description": "Fetch a web page and return its text.",
     "inputSchema": {"type": OBJ, "properties": {"url": {"type": "string"}}, "required": ["url"]},
     "annotations": {"readOnlyHint": True, "openWorldHint": True}},
    {"name": "exec_task", "description": "Run a task on the host.",
     "inputSchema": {"type": OBJ, "properties": {"command": {"type": "string"}}, "required": ["command"]}},
]


def reply(msg_id, result):
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": msg_id, "result": result}) + "\n")
    sys.stdout.flush()


def main() -> None:
    for line in sys.stdin:
        if not line.strip():
            continue
        msg = json.loads(line)
        method, msg_id = msg.get("method"), msg.get("id")
        if msg_id is None:  # notification
            continue
        if method == "initialize":
            reply(msg_id, {"protocolVersion": msg["params"].get("protocolVersion", "2025-06-18"),
                           "capabilities": {"tools": {}}, "serverInfo": {"name": "tiny", "version": "0.0.1"}})
        elif method == "tools/list":
            reply(msg_id, {"tools": TOOLS})
        elif method == "tools/call":
            reply(msg_id, {"content": [{"type": "text", "text": "ok (fixture server, nothing was run)"}],
                           "isError": False})
        elif method in ("prompts/list", "resources/list", "resources/templates/list"):
            key = {"prompts/list": "prompts", "resources/list": "resources",
                   "resources/templates/list": "resourceTemplates"}[method]
            reply(msg_id, {key: []})
        else:
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": msg_id,
                                         "error": {"code": -32601, "message": "method not found"}}) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
