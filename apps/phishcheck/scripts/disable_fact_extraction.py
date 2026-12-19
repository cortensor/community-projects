"""Turn off OpenMinion's automatic fact extraction for this project.

Why: with it on, every agent turn starts with an extra hidden model call
("reflect" purpose) that extracts facts from the user's message into memory.
PhishCheck does not use memory, and on Gemini that call took ~50 s per email.
This adds {"brain": {"auto_fact_extraction": {"enabled": false}}} at the top
level of .openminion/agents.json (top level, not inside "agents").
"""
import json
import os
import sys
from pathlib import Path

home = Path(os.environ.get("OPENMINION_HOME") or ".")
path = Path(sys.argv[1]) if len(sys.argv) > 1 else home / ".openminion" / "agents.json"
if not path.is_file():
    sys.exit(f"Config not found: {path}. Run 'openminion setup ...' first (with OPENMINION_HOME set).")
cfg = json.loads(path.read_text(encoding="utf-8"))
cfg.setdefault("brain", {}).setdefault("auto_fact_extraction", {})["enabled"] = False
path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
print(f"Auto fact extraction disabled in {path}")
