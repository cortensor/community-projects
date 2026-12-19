"""#679 no-progress counter ends productive turns: two failures of the same tool/error anywhere in a turn terminate it.

Bug signal: in handle_unforced_tool_calls, web.search fails (RATE_LIMITED), then succeeds for several
batches, then fails again -> the turn ends with loop_no_progress. Fixed: the turn runs to its normal
end; two *consecutive* identical failures still end it (control).
Source: written from issue text. The real unforced loop and its counter/recovery code run; only the
tool executor, the provider follow-up (finish_iteration) and the terminal-response builders are faked.
"""
import sys
import traceback


def _crash(t, v, tb):  # crash = could not run (exit 3), never a false BUG
    traceback.print_exception(t, v, tb)
    sys.stdout.flush()
    sys.stderr.flush()
    import os as _os
    _os._exit(3)


sys.excepthook = _crash

import asyncio
from types import SimpleNamespace as NS

from openminion.services.agent.execution.unforced import loop

CALL = [NS(name="web.search", id="c", arguments={"q": "x"})]
OK = NS(ok=True, tool_name="web.search", data={}, error="")
FAIL = NS(ok=False, tool_name="web.search", data={"error": {"code": "RATE_LIMITED"}}, error="RATE_LIMITED")


def run(script):
    batches = list(script)

    async def fake_resolve_duplicate(runner, *, state, deps):
        return False, None, f"sig-{state.step}"

    async def fake_execute_batch(runner, *, response, tool_budget_state):
        result = batches.pop(0)
        return NS(results=[result], has_success=result.ok), [], False

    async def fake_finish_iteration(runner, *, state, deps):
        if not batches:
            return "DONE"
        state.response = NS(tool_calls=CALL, text="")
        return None

    loop._resolve_duplicate = fake_resolve_duplicate
    loop._execute_batch = fake_execute_batch
    loop.finish_iteration = fake_finish_iteration
    loop.loop_no_progress_response = lambda *a, **k: "NO_PROGRESS"
    loop.max_steps_response = lambda *a, **k: "MAX_STEPS"

    runner = NS(service_port=NS(config=NS(runtime=NS(agent_loop_max_steps=50))))
    return asyncio.run(loop.handle_unforced_tool_calls(
        runner,
        initial_response=NS(tool_calls=CALL, text=""),
        intent_category="general",
        tool_call_strategy="auto",
        tool_budget_state=None,
        deps=None,
    ))


control = run([OK, FAIL, FAIL, OK])
if control != "NO_PROGRESS":
    print(f"unexpected control (two consecutive failures) -> {control}")
    sys.exit(2)
outcome = run([OK, OK, FAIL] + [OK] * 10 + [FAIL] + [OK] * 5)
if outcome == "NO_PROGRESS":
    print("BUG: fail, 10 successes, fail -> loop_no_progress")
    sys.exit(1)
if outcome == "DONE":
    print("FIXED: separated failures did not end the turn; consecutive failures still do")
    sys.exit(0)
print(f"unexpected outcome {outcome}")
sys.exit(2)
