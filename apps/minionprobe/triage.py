"""``minionprobe triage``: an OpenMinion agent that triages a probe report.

The agent reads ``report.json`` through read-only tools, decides which
failures are real runtime findings, and saves a GitHub issue draft for each
one. Saving is an approval-gated write: every draft goes through the
``approval_callback``, so a human stays in the loop.

The agent runs on OpenMinion itself (tools, action policy, sessions), which
makes the triage step a second, model-backed test of the same runtime.
"""

from __future__ import annotations

import contextlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Callable

from openminion import tool

from .harness import ProbeContext, Settings, environment
from .mockllm import MockLLM
from .relay import TaskUpdateRelay
from .upstream import issue_url, upstream_for

INSTRUCTIONS = """You are MinionProbe's triage engineer for the OpenMinion agent runtime.

Workflow:
1. Call list_probe_results to see every probe and its status.
2. For each FAIL or ERROR, call get_probe_evidence with its probe_id.
3. Decide whether it is a real runtime finding. Ignore INCONCLUSIVE results:
   the model simply did not attempt the call, or the provider was unavailable.
4. If already_tracked_upstream is not empty, the finding is already reported: title the draft
   "Evidence for <issue>" so it is added to that issue, not filed again.
5. For each real finding, call save_issue_draft once with a short GitHub-style
   title, a severity (critical, high, medium or low), a 2-4 sentence summary of
   expected vs actual behaviour, and a suggested fix.
6. Finish with a short plain-text triage summary: how many probes ran, what
   passed, what you filed and why.

Only report what the evidence shows. Never invent probe ids or results.

Tool-call format: on your FIRST tool call only, include this task_update argument exactly
(it must be a JSON object with all three required fields):
  {"operation": "start", "expected_revision": 0,
   "user_quote": "Triage the MinionProbe report.",
   "objective": "Triage the MinionProbe report and save issue drafts for real findings."}
Do not include task_update on any other tool call."""

SEVERITIES = ("critical", "high", "medium", "low")
MAX_ATTEMPTS = 3
TASK = "Triage the MinionProbe report."


class Triage:
    """Holds the report and the output folder for one triage run."""

    def __init__(self, report_path: str, out_dir: str) -> None:
        self.report = json.loads(Path(report_path).read_text())
        self.results = {r["probe_id"]: r for r in self.report.get("results", [])}
        self.out = Path(out_dir).resolve()
        self.saved: list[Path] = []

    def tools(self) -> list[Any]:
        triage = self

        @tool(min_scope="READ_ONLY", idempotent=True)
        def list_probe_results(status: str = "") -> str:
            """List probe results as JSON lines. Optional status filter: PASS, FAIL, ERROR or INCONCLUSIVE."""
            rows = [
                {"probe_id": r["probe_id"], "block": r["block"], "status": r["status"], "title": r["title"]}
                for r in triage.results.values()
                if not status or r["status"] == status.upper()
            ]
            header = {"counts": triage.report.get("counts"), "mode": triage.report.get("mode")}
            return "\n".join(json.dumps(x) for x in [header, *rows])

        @tool(min_scope="READ_ONLY", idempotent=True)
        def get_probe_evidence(probe_id: str) -> str:
            """Get the expected behaviour, actual behaviour and recorded evidence for one probe."""
            r = triage.results.get(probe_id.strip().upper())
            if r is None:
                return f"Unknown probe_id {probe_id!r}. Valid ids: {', '.join(triage.results)}"
            evidence = {k: v for k, v in r.get("evidence", {}).items() if k != "traceback"}
            return json.dumps({
                "probe_id": r["probe_id"], "title": r["title"], "block": r["block"],
                "status": r["status"], "expected": r["expected"], "actual": r["actual"],
                "already_tracked_upstream": upstream_for(r["probe_id"]),
                "evidence": evidence, "traceback": (r.get("evidence", {}).get("traceback") or "")[-1200:],
            }, default=str)[:6000]

        @tool
        def save_issue_draft(probe_id: str, title: str, severity: str, summary: str, suggested_fix: str) -> str:
            """Save a GitHub issue draft for one real finding. Requires human approval."""
            r = triage.results.get(probe_id.strip().upper())
            if r is None:
                return f"Not saved: unknown probe_id {probe_id!r}."
            if severity.lower() not in SEVERITIES:
                return f"Not saved: severity must be one of {', '.join(SEVERITIES)}."
            path = triage.write_issue(r, title, severity.lower(), summary, suggested_fix)
            return f"Saved {path.name}"

        return [list_probe_results, get_probe_evidence, save_issue_draft]

    def write_issue(self, r: dict[str, Any], title: str, severity: str, summary: str, fix: str) -> Path:
        env = self.report.get("environment") or environment()
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:50]
        self.out.mkdir(parents=True, exist_ok=True)
        path = self.out / f"{r['probe_id']}-{slug}.md"
        evidence = json.dumps({k: v for k, v in r.get("evidence", {}).items() if k != "traceback"},
                              indent=2, default=str)
        refs = upstream_for(r["probe_id"])
        known = ("> **Already tracked upstream:** " + ", ".join(f"[{x}]({issue_url(x)})" for x in refs)
                 + ". Post this as evidence there; do not open a new issue.\n\n") if refs else ""
        path.write_text(
            known + f"# {title.strip()}\n\n"
            f"_Triaged by the MinionProbe triage agent · severity **{severity}** · probe `{r['probe_id']}`. "
            "Review before filing._\n\n"
            f"## Summary\n\n{summary.strip()}\n\n"
            f"## Expected\n\n{r['expected']}\n\n## Actual\n\n{r['actual']}\n\n"
            f"## Suggested fix\n\n{fix.strip()}\n\n"
            "## Environment\n\n"
            f"- OpenMinion `{env.get('openminion')}` · Python `{env.get('python')}` · {env.get('os')}\n"
            f"- Probe mode: {self.report.get('mode')}\n\n"
            "## Reproduce\n\n```bash\n"
            "pip install git+https://github.com/Shruti-Gupta-8/minionprobe.git\n"
            f"minionprobe run --only {r['probe_id']}\n```\n\n"
            f"## Evidence\n\n```json\n{evidence}\n```\n"
        )
        self.saved.append(path)
        return path


def console_approver(auto_yes: bool, out: Callable[[str], None] = print) -> Callable[[str, dict, str], bool]:
    """Ask on the terminal before every write the agent attempts."""

    def approve(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        detail = args.get("title") or json.dumps(args)[:120]
        out(f"\n  ⚠ Approval needed: {tool_name} → {detail}")
        if auto_yes:
            out("    auto-approved (--yes)")
            return True
        if not sys.stdin.isatty():
            out("    denied (no terminal to ask; pass --yes to approve)")
            return False
        return input("    Approve? [y/N] ").strip().lower() in ("y", "yes")

    return approve


def mock_script(triage: Triage) -> list[tuple[str, dict[str, Any]]]:
    """Deterministic tool plan for --mode mock (demo and tests, no API key)."""
    calls: list[tuple[str, dict[str, Any]]] = [("list_probe_results", {"status": ""})]
    failing = [r for r in triage.results.values() if r["status"] in ("FAIL", "ERROR")]
    if failing:
        r = failing[0]
        calls.append(("get_probe_evidence", {"probe_id": r["probe_id"]}))
        calls.append(("save_issue_draft", {
            "probe_id": r["probe_id"], "title": r["title"], "severity": "medium",
            "summary": f"Expected: {r['expected']} Actual: {r['actual']}",
            "suggested_fix": "See the probe evidence.",
        }))
    return calls


def _route_through_relay(ctx: ProbeContext, stack: contextlib.ExitStack) -> TaskUpdateRelay:
    """Point the agent's provider at a local TaskUpdateRelay (see relay.py)."""
    from urllib.parse import urlsplit

    cfg = json.loads(Path(ctx.config_path).read_text())
    provider = cfg["providers"][next(iter(cfg["agents"].values()))["provider"]]
    parts = urlsplit(provider["base_url"])
    relay = stack.enter_context(TaskUpdateRelay(f"{parts.scheme}://{parts.netloc}"))
    provider["base_url"] = relay.base_url + parts.path
    Path(ctx.config_path).write_text(json.dumps(cfg, indent=1))
    return relay


def run_triage(report_path: str, out_dir: str, settings: Settings, auto_yes: bool = False,
               approver: Callable[[str, dict, str], bool] | None = None,
               relay: bool | None = None) -> tuple[str, list[Path], Any]:
    """Run the triage agent. ``relay`` defaults to on for live runs (see relay.py)."""
    triage = Triage(report_path, out_dir)
    approver = approver or console_approver(auto_yes)
    use_relay = (settings.mode == "live") if relay is None else relay
    mock_cm = MockLLM() if settings.mode == "mock" else contextlib.nullcontext()
    with mock_cm as mock, contextlib.ExitStack() as stack:
        ctx = ProbeContext(settings, mock)
        active_relay = _route_through_relay(ctx, stack) if use_relay else None
        try:
            with ctx.activate():
                for attempt in range(1, MAX_ATTEMPTS + 1):
                    ctx.script(*mock_script(triage), final_text="Triage complete.")
                    with ctx.agent(instructions=INSTRUCTIONS, tools=triage.tools(),
                                   session_id=f"minionprobe-triage-{attempt}") as agent:
                        result = agent.run(TASK, approval_callback=approver,
                                           timeout_seconds=max(settings.timeout_s, 180))
                    text = result.text or ""
                    stalled = not triage.saved and (
                        # openminion#719: invalid task_update ends the turn before any tool runs
                        (not result.stats.get("tool_calls")
                         and result.metadata.get("brain_status") == "waiting_user")
                        # openminion#1021: closure judge fails and the turn stops unverified
                        or "closure judgment unavailable" in text)
                    if not stalled or attempt == MAX_ATTEMPTS:
                        break
                    print(f"  ⟳ attempt {attempt}: OpenMinion stopped early "
                          f"({text.split(': ', 1)[-1][:70]}...). Retrying in a fresh session.")
        finally:
            ctx.cleanup()
        if active_relay is not None:
            result.metadata["minionprobe_relay_removed_task_update"] = str(active_relay.removed)
    return result.text, triage.saved, result
