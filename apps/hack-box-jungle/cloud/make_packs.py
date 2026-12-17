"""Write packs.json for the door: the questions, tools and blades, and which files make a tool useful."""

import json
from pathlib import Path

from check_audit.catalog import _NAMES, _UNREAD, GOALS, PACKS

packs = [
    {"id": pack, "goals": [
        {"id": g.id, "tool": g.tool, "blades": g.blade_ids(), "needs": g.needs} for g in GOALS.values() if g.pack == pack
    ]}
    for pack in PACKS
]
here = Path(__file__).parent
(here / "packs.json").write_text(json.dumps(packs, indent=1) + "\n", "utf-8")
languages = {"names": _NAMES, "unread": _UNREAD}
(here.parent / "src/check_audit/web/languages.js").write_text(
    "/* Written by cloud/make_packs.py from catalog.py. */\nexport const LANGUAGES = " + json.dumps(languages, indent=1) + ";\n", "utf-8"
)
