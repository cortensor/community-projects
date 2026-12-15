"""#566 config: a saved config carries a system.providers mirror that silently overrides providers.*.

Bug signal: save_config writes system.providers, so editing providers.openai.base_url in the saved file
has no effect on reload.
Fixed: the saved file has one provider authority (no system.providers) and the edit takes effect.
Fix PR: #568 (merged to dev 2026-11-02).
Source: written from fix PR 568 tests.
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

import json
from pathlib import Path

from openminion.base.config import OpenMinionConfig, load_config, save_config

prov = {"openai": {"base_url": "https://old/v1", "api_key_env": "GATEWAY_API_KEY", "model": "gpt-4.1-mini"}}
path = Path(save_config(OpenMinionConfig.from_dict({"providers": prov}), str(Path("agents.json").resolve())))
saved = json.loads(path.read_text(encoding="utf-8"))
mirror = "providers" in (saved.get("system") or {})
saved["providers"]["openai"]["base_url"] = "https://edited/v1"
path.write_text(json.dumps(saved), encoding="utf-8")
got = load_config(str(path)).providers.openai.base_url
if got != "https://edited/v1":
    print(f"BUG: edited providers.openai.base_url ignored on reload (got {got}); system.providers mirror={mirror}")
    sys.exit(1)
if mirror:
    print("BUG: saved config still writes a system.providers mirror")
    sys.exit(1)
print(f"FIXED: no system.providers mirror; edited base_url reloads as {got}")
sys.exit(0)
