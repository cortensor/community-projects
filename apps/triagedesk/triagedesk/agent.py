"""Agent wiring for TriageDesk on the OpenMinion 0.1 Python SDK.

The whole SDK surface used by the project lives in this file and in
``triagedesk.tools``:

- ``Agent(instructions=..., tools=..., session_id=..., config_path=...,
  model=...)`` — a typed agent bound to a durable local session.
- ``agent.run(message, approval_callback=..., timeout_seconds=...)`` —
  one model-backed turn; the approval callback is where OpenMinion asks
  before it executes a write tool under the default action policy.
"""

from __future__ import annotations

from openminion import Agent

from .tools import ALL_TOOLS

INSTRUCTIONS = """\
You are TriageDesk, a careful issue-triage assistant for a small software
project. Your job is to triage every untriaged issue exactly once.

Workflow:
1. Call list_issues to see which issues still need triage.
2. For each listed issue, in order:
   a. Call read_issue with its id and read the full report.
   b. Decide a category: bug, feature, question, docs, or other.
   c. Decide a priority:
      - P0: users are blocked or the app is unusable.
      - P1: major defect or harm, no easy workaround.
      - P2: real defect or worthwhile request, not urgent.
      - P3: minor, cosmetic, or a simple how-to question.
   d. Choose 1-4 short lowercase labels.
   e. Call record_triage with ALL SIX arguments — id, category, priority,
      labels (comma-separated), summary (one sentence), and next_action
      (one concrete action). A call missing any argument is rejected and
      the issue stays untriaged, so never omit next_action.
      Example: record_triage(id="ISSUE-101", category="bug", priority="P0",
      labels="crash, android", summary="App crashes on launch.",
      next_action="Fix the crash and ship a hotfix.")
3. When every listed issue is recorded, reply with a short digest of what
   you triaged, ordered by priority, highest first.

Rules:
- Only use issue ids returned by list_issues. Never invent ids.
- Base every decision only on the issue text you read.
- Make exactly one record_triage call per issue.
- If list_issues says no untriaged issues remain, say so and stop.
"""


def build_agent(
    config_path: str,
    model: str | None = None,
    session_id: str = "triagedesk-main",
) -> Agent:
    """Create the TriageDesk agent bound to a durable session."""
    kwargs: dict = dict(
        instructions=INSTRUCTIONS,
        tools=ALL_TOOLS,
        session_id=session_id,
        config_path=config_path,
    )
    if model:
        kwargs["model"] = model
    return Agent(**kwargs)
