"""Probe: does the approval callback fire, and does the approved tool run?

Run with a configured provider (no network needed if you point the config at
`tests/scripted_model.py`):

    OPENMINION_BASE_CONFIG=$HOME/.openminion/agents.json \
      python tests/probe_approval.py

The output is recorded in runs/approval-probe.txt.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import scripted_model  # noqa: E402
from minion_triage import cli  # noqa: E402
from minion_triage.state import TriageState  # noqa: E402
from minion_triage.tools import ToolContext, build_tools  # noqa: E402
from openminion import Agent  # noqa: E402


def scripted_config() -> str:
    base = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "tmp" / "scripted-agents.json")
    return str(base)


def main() -> int:
    scripted_model.CALL_APPROVAL_TOOL = True
    ctx = ToolContext(
        repo="openminion/openminion",
        state=TriageState(ROOT / "tmp" / "approval-state.json"),
        apply_labels=False,
    )
    approvals: list[tuple[str, dict]] = []

    def decide(tool_name: str, args: dict, approval_id: str) -> bool:
        print(f"APPROVAL REQUESTED: {tool_name} {args} {approval_id}", flush=True)
        approvals.append((tool_name, args))
        return True

    server = scripted_model.serve()
    try:
        with Agent(
            config_path=scripted_config(),
            agent_id="openminion",
            instructions="Triage issues. Use tools.",
            tools=build_tools(ctx),
            session_id="approval-probe",
        ) as agent:
            result = agent.run("Triage the newest issues.", timeout_seconds=90, approval_callback=decide)
            print("TEXT:", repr(result.text)[:220])
    finally:
        server.shutdown()
    print("TOOL CALLS SEEN:", ctx.calls)
    print("APPROVALS:", approvals)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
