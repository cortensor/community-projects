"""Live bridge test: OpenAI request -> bridge -> Gemini native -> OpenAI reply.

Tests plain completion and a forced tool call. Exits 0 on success.
"""

import json
import os
import sys
import threading
import urllib.request

sys.path.insert(0, os.path.expanduser("~/workspace/cortensor-hackathon-5"))
sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")

from dynamic_credentials import dynamic_credential_entry

for key in ("NO_PROXY", "no_proxy"):
    value = os.environ.get(key, "")
    os.environ[key] = ",".join(
        p.strip() for p in value.split(",") if p.strip() and "[" not in p
    )

ENTRY = dynamic_credential_entry("custom.google-ai-studio")
os.environ["BRIEFFORGE_GEMINI_KEY"] = str(ENTRY["surrogate"]).strip()

from briefforge.bridge import serve  # noqa: E402


def post(port: int, payload: dict) -> dict:
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    server = serve("127.0.0.1", 0)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        plain = post(
            port,
            {
                "model": "gemini-flash-lite-latest",
                "messages": [{"role": "user", "content": "Reply with exactly: BRIDGE-OK"}],
            },
        )
        text = plain["choices"][0]["message"]["content"]
        print("plain reply:", text)
        assert "BRIDGE-OK" in text, f"unexpected reply: {text}"

        forced = post(
            port,
            {
                "model": "gemini-flash-lite-latest",
                "messages": [
                    {"role": "user", "content": "What is the weather in Jakarta?"}
                ],
                "tools": [
                    {
                        "type": "function",
                        "function": {
                            "name": "get_weather",
                            "description": "Get the current weather for a city.",
                            "parameters": {
                                "type": "object",
                                "properties": {
                                    "city": {"type": "string", "description": "City name."}
                                },
                                "required": ["city"],
                            },
                        },
                    }
                ],
                "tool_choice": {
                    "type": "function",
                    "function": {"name": "get_weather"},
                },
            },
        )
        msg = forced["choices"][0]["message"]
        print("tool reply:", json.dumps(msg, ensure_ascii=False)[:400])
        assert msg.get("tool_calls"), "expected a tool call"
        fn = msg["tool_calls"][0]["function"]
        assert fn["name"] == "get_weather", fn
        args = json.loads(fn["arguments"])
        assert "jakarta" in str(args.get("city", "")).lower(), args
        print("BRIDGE LIVE TEST PASSED")
        return 0
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    sys.exit(main())
