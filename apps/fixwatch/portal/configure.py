"""Point the OpenMinion profile in OPENMINION_HOME at portal/relay.py, with timeouts that fit Cortensor Portal calls."""
import json
import os
from pathlib import Path

path = Path(os.environ["OPENMINION_HOME"]) / ".openminion" / "agents.json"
cfg = json.loads(path.read_text(encoding="utf-8"))
RELAY = "http://127.0.0.1:8897/v1"
for agent in cfg["agents"].values():
    agent["model_connections"]["cortensor-portal"]["provider_config_overrides"].update(base_url=RELAY, timeout_seconds=1700)
cfg["providers"]["openai"].update(base_url=RELAY, max_tokens=4096, timeout_seconds=1700)
cfg["runtime"].update(brain_turn_timeout_seconds=3000, chat_turn_timeout_seconds=3000.0, memory_enabled=False)
cfg["gateway"]["api_turn_timeout_seconds"] = 3000
cfg["self_improvement"]["enabled"] = False
path.write_text(json.dumps(cfg, indent=1), encoding="utf-8")
print(f"{path}: cortensor-portal now goes through the relay")
