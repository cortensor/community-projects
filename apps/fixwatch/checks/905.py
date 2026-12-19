"""#905 brain: fail closed when the closure judge raises.

Accepted fix: PR #906 (merged to dev 2026-12-01, d1a0206). Acceptance: a judge failure yields a
structured act_closure_unverified error (no raw exception text), and an already blocked outcome stays
blocked, marked closure.verdict=unverified.
Tested, with a closure judge that raises RuntimeError("judge exploded ..."):
 1) success path: ActLoopFinalizationMixin._finalize_success, driven with stub ctx/outcome (the helpers
    that run before the judge are patched to no-ops), must return status error with code
    act_closure_unverified and closure.verdict=unverified. BUG if it reaches ctx.respond(status=done).
 2) blocked path: _maybe_close_from_blocked_outcome keeps the blocked action and marks
    closure.verdict=unverified. BUG if the blocked action carries no marker.
 Both: the raw judge text must not appear in the result. The judge must actually be called, on
 the BUG paths too, else exit 3.
Not checked: that a successful closure still completes, tool side effects not retried.
Source: written from issue text and the #906 description; names per 0.1.27 finalization.py.
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

from types import SimpleNamespace
from unittest.mock import patch

from openminion.modules.brain.loop.adaptive import finalization as fin

SECRET = "judge exploded SECRET905"
calls = []


class ReachedDone(Exception):
    pass


def boom(**_):
    calls.append(1)
    raise RuntimeError(SECRET)


def respond(**kw):
    raise ReachedDone(str(kw.get("status")))


bugs, fixed = [], []

# 1. success path
ctx = SimpleNamespace(evaluate_turn_closure=boom, apply_closure_judgment=boom, state=SimpleNamespace(),
                      emit_status=lambda **_: None, respond=respond)
outcome = SimpleNamespace(final_text="all done", profile_name="default", state=SimpleNamespace(),
                          telemetry_payload=lambda: {}, pending_turn_context=None, session_work_summary="",
                          meta_rule_preference=None, goal_declaration=None, goal_revision=None,
                          memory_consolidation_decisions=[], termination_reason="model_final",
                          finalization_status={})
me = SimpleNamespace(_stage_self_compaction_result=lambda *a, **k: None,
                     _seeded_continue_stays_autonomous=lambda c: False)
stubs = {  # pre-judge bookkeeping that needs a real runtime; identical in 0.1.24 and 0.1.27
    "_requires_typed_finalization_contract": lambda **k: False,
    "_sync_adaptive_intent_tracking": lambda **k: ([], []),
    "_reconcile_successful_task_plan": lambda *a: None,
    "_postprocess_adaptive_response_trailers": lambda *a, **k: None,
    "_adaptive_loop_metadata": lambda *a, **k: {},
    "_finalize_closed_observation": lambda *a: a[4],
}
patches = [patch.object(fin, name, fn) for name, fn in stubs.items()]  # AttributeError if renamed -> exit 3
for p in patches:
    p.start()
try:
    r = fin.ActLoopFinalizationMixin._finalize_success(me, ctx, loop_outcome=outcome)
except ReachedDone as done:
    if "done" not in str(done).lower():  # respond(status=error) etc. is not the swallowed-exception bug
        print(f"unexpected respond status {done}")
        sys.exit(3)
    if not calls:
        print("unexpected: turn finished as done without calling the closure judge")
        sys.exit(3)
    bugs.append(f"success path: judge exception swallowed, turn finished as {done}")
else:
    a = r.action_result
    code = getattr(a.error, "code", None)
    verdict = (a.outputs or {}).get("closure.verdict")
    if not calls:
        print("unexpected: closure judge was never called on the success path")
        sys.exit(3)
    if str(r.status) == "error" and code == "act_closure_unverified" and verdict == "unverified":
        if SECRET in repr(r.message) + repr(a.model_dump()):
            bugs.append("success path: raw judge exception text stored")
        else:
            fixed.append("success path -> act_closure_unverified")
    else:
        print(f"unexpected success-path result status={r.status} code={code} verdict={verdict}")
        sys.exit(3)
for p in patches:
    p.stop()

# 2. blocked path
calls.clear()
ctx2 = SimpleNamespace(evaluate_turn_closure=boom, apply_closure_judgment=boom, state=SimpleNamespace())
result, action = fin.ActLoopFinalizationMixin._maybe_close_from_blocked_outcome(
    None, ctx2, telemetry_payload={}, message="waiting for user", code="needs_user_input",
    status_detail="blocked", closed_flag="closed", profile_name="default",
)
verdict = (action.outputs or {}).get("closure.verdict")
if not calls:
    print("unexpected: closure judge was never called on the blocked path")
    sys.exit(3)
if result is None and action.status == "blocked" and verdict == "unverified":
    if SECRET in repr(action.model_dump()):
        bugs.append("blocked path: raw judge exception text stored")
    else:
        fixed.append("blocked kept, closure.verdict=unverified")
elif result is None and action.status == "blocked" and verdict is None:
    bugs.append("blocked path: judge exception swallowed, no closure.verdict marker")
else:
    print(f"unexpected blocked-path result={result!r} status={action.status} verdict={verdict}")
    sys.exit(3)

if bugs:
    print(f"BUG: {'; '.join(bugs)}")
    sys.exit(1)
print(f"FIXED: {'; '.join(fixed)}")
sys.exit(0)
