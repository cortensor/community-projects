"""Debug: run the agent once and print the raw reply text on failure."""

import os
import sys
import threading

sys.path.insert(0, os.path.expanduser("~/workspace/cortensor-hackathon-5"))
sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")

from dynamic_credentials import dynamic_credential_entry

for key in ("NO_PROXY", "no_proxy"):
    value = os.environ.get(key, "")
    os.environ[key] = ",".join(
        p.strip() for p in value.split(",") if p.strip() and "[" not in p
    )

_entry = dynamic_credential_entry("custom.google-ai-studio")
_key = str(_entry["surrogate"]).strip()
os.environ["GEMINI_API_KEY"] = _key
os.environ["OPENMINION_DATA_ROOT"] = os.path.expanduser(
    "~/workspace/cortensor-hackathon-5/.openminion"
)

_CONFIG = os.path.expanduser("~/workspace/cortensor-hackathon-5/agents.json")
if _key.startswith("hsurr:"):
    import json as _json
    import tempfile as _tempfile

    from briefforge.bridge import serve as _serve

    os.environ["BRIEFFORGE_GEMINI_KEY"] = _key
    os.environ["BRIEFFORGE_BRIDGE_KEY"] = "bridge-local-dummy"
    _server = _serve("127.0.0.1", 0)
    _port = _server.server_address[1]
    _cfg = {
        "agents": {"briefforge": {"default_channel": "console", "provider": "openai"}},
        "default_agent": "briefforge",
        "providers": {
            "openai": {
                "base_url": f"http://127.0.0.1:{_port}/v1",
                "api_key_env": "BRIEFFORGE_BRIDGE_KEY",
                "model": "gemini-flash-lite-latest",
            }
        },
    }
    _fd, _CONFIG = _tempfile.mkstemp(prefix="briefforge-debug-", suffix=".json")
    with os.fdopen(_fd, "w", encoding="utf-8") as _fh:
        _json.dump(_cfg, _fh)
    threading.Thread(target=_server.serve_forever, daemon=True).start()
    print(f"[debug] bridge on 127.0.0.1:{_port}", file=sys.stderr)

os.environ["BRIEFFORGE_AUTO_APPROVE"] = "1"

from openminion import AgentOutputValidationError
from briefforge import agent as agent_module

TOPIC = sys.argv[1] if len(sys.argv) > 1 else "Cortensor decentralized AI inference network"

agent_module.configure()
agent = agent_module.build_agent(config_path=_CONFIG)
try:
    result = agent.run(
        f"Research this topic and produce a sourced brief: {TOPIC}",
        timeout_seconds=600,
        approval_callback=agent_module.approval_callback,
    )
    print("SUCCESS")
    print(result.output.model_dump_json(indent=2, ensure_ascii=False))
except AgentOutputValidationError as exc:
    print("=== RAW REPLY (full) ===")
    print(exc.raw_text)
    print("=== END RAW REPLY ===")
finally:
    agent.close()
