"""#707 cli: `/model setup` asks for a connection number without showing the provider list.

Accepted fix: PR #818 (show the /model setup review inside the save-confirmation prompt), merged
2026-11-21. The provider menu fix #708 (0.1.20) was already accepted ("please do not redo"); the
awaiting-release label now tracks the remaining gap: the redacted review was printed to a buffered
console and only appeared after "Save and use this connection now?" was answered.
Tested: the real handle_model_setup with a fake runtime and a recording overlay (pick preset 1,
default model, cancel at present_confirm_async). BUG if the confirm prompt lacks any of Review,
the label, the model, <redacted> or "Current agent default: unchanged", or if cancelling saved.
Source: written from the maintainer's 0.1.20 acceptance comment and #818.
"""
import asyncio
import io
import os
import sys
import traceback
from types import SimpleNamespace as NS

sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

from rich.console import Console

from openminion.cli.interactive.terminal.shell.model_setup import handle_model_setup

preset = NS(preset_id="alpha", display_label="Alpha Cloud", api_format_label="OpenAI-compatible",
            recommended_models=("a-1",), requires_base_url=False)
preview = NS(display_label="Alpha Cloud", connection_id="alpha", api_format_label="OpenAI-compatible",
             model="a-1", base_url="", credential="<redacted>", config_path="agents.json")
saved = []
runtime = NS(model_setup_presets=lambda: [preset],
             build_model_setup=lambda **kw: NS(preview=preview),
             apply_model_setup=lambda result: saved.append(result))


class Overlay:
    def __init__(self):
        self.answers = ["1", ""]  # pick preset 1, accept default model
        self.confirms = []

    async def present_prompt_async(self, prompt, *a, **k):
        return self.answers.pop(0) if self.answers else None

    async def present_confirm_async(self, prompt, *a, **k):
        self.confirms.append(str(prompt))
        return False  # cancel at the save confirmation


ov = Overlay()
asyncio.run(handle_model_setup(runtime=runtime, console=Console(file=io.StringIO(), force_terminal=False), overlay=ov))
if not ov.confirms:
    print("save confirmation was never reached; cannot decide")
    sys.exit(3)
p = ov.confirms[-1]
need = ["Review", "Alpha Cloud", "a-1", "<redacted>", "Current agent default: unchanged"]
missing = [s for s in need if s not in p]
if saved:
    print(f"BUG: cancel at confirmation still saved the connection; prompt={p!r}")
    sys.exit(1)
if missing:
    print(f"BUG: save confirmation prompt lacks the review {missing}: {p!r}")
    sys.exit(1)
print("FIXED: save confirmation prompt carries the redacted review; cancel saved nothing")
sys.exit(0)
