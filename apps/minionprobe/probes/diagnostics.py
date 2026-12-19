"""Diagnostics probes: is a run inspectable after the fact?"""

from __future__ import annotations

from openminion import tool

from ..harness import Recorder, probe
from ._util import run, verdict


@probe("DIAG-01", "Run result is inspectable (ids, state, stats)", "diagnostics",
       "AgentRunResult carries run_id, session_id, run_state='completed' and token/tool stats.")
def diag_result_fields(ctx):
    rec = Recorder()

    @tool(min_scope="READ_ONLY", idempotent=True)
    def probe_ping(x: str) -> str:
        """Ping."""
        rec.hit("probe_ping", x=x)
        return "pong"

    ctx.script(("probe_ping", {"x": "1"}))
    result, ev = run(ctx, rec, tools=[probe_ping], prompt="Call probe_ping with x '1'.", session_id="probe-diag")
    missing = [f for f in ("run_id", "session_id", "run_state") if not getattr(result, f)]
    for key in ("llm_calls", "tool_calls", "duration_ms"):
        if key not in result.stats:
            missing.append(f"stats.{key}")
    ev.update(run_id=result.run_id, session_id=result.session_id, stats=result.stats)
    ok = not missing and result.run_state == "completed" and result.session_id == "probe-diag"
    return verdict(ok, f"missing: {missing or 'none'}; run_state={result.run_state}; session_id={result.session_id}", ev)
