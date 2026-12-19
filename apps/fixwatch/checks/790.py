"""#790 corrected: the accepted fix (#802) is bounded truncation facts in the tool message; the 1200 cap and the knob stay by maintainer decision."""
import json, os, sys, traceback
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))
from openminion.modules.brain.loop.tools import messages
from openminion.modules.brain.constants import TOOL_MESSAGE_STRING_LIMIT as LIMIT

R = messages.ActionResult
stdout = "\n".join(f"line {i:05d} " + "x" * 48 for i in range(6000))
big = json.loads(messages.action_result_to_tool_message("c1", "exec.run", R(command_id="c1", status="success", summary="ok", outputs={"stdout": stdout})).content)
small = json.loads(messages.action_result_to_tool_message("c2", "exec.run", R(command_id="c2", status="success", summary="ok", outputs={"stdout": "hi"})).content)
tr = big.get("truncation") or {}
hit = [f for f in tr.get("fields", []) if f.get("path") == "outputs.stdout"]
ok = (tr.get("truncated") is True and hit and hit[0].get("kept") == LIMIT and hit[0].get("total") == len(stdout)
      and len(big["outputs"]["stdout"]) <= LIMIT + len("...[truncated]") and "truncation" not in small)
if not ok:
    print(f"BUG: no accurate truncation facts in tool message; truncation={tr!r} small_has_key={'truncation' in small}")
    sys.exit(1)
print(f"FIXED: truncation facts {hit[0]} (cap {LIMIT} unchanged by design)")
sys.exit(0)
