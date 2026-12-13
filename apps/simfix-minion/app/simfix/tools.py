"""OpenMinion tools bound to one Workspace.

Read-only tools are declared READ_ONLY so the default action policy runs them
without asking. `propose_patch` is left as a local write with unknown
reversibility, so OpenMinion's policy stops and asks the human (through the
run's approval_callback) before every edit.
"""
from __future__ import annotations

import json
from typing import Any, Callable

from openminion import tool

from .sim import run_sim
from .workspace import Workspace, WorkspaceError


class ToolLog:
    """Records every tool call the runtime actually executed (for the report and tests)."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def add(self, name: str, args: dict, result: Any) -> None:
        self.calls.append({"tool": name, "args": args, "result": result})

    def names(self) -> list[str]:
        return [c["tool"] for c in self.calls]


def build_tools(ws: Workspace, log: ToolLog) -> dict[str, Callable[..., Any]]:
    def run_testbench(purpose: str) -> str:
        """Compile the design and its self-checking testbench with Icarus Verilog and run it.
        `purpose` says why you run it now, e.g. "baseline" or "verify after patch 1".
        Returns PASS/FAIL, the first MISMATCH lines, or the compile errors."""
        r = run_sim(ws.work)
        log.add("run_testbench", {"purpose": purpose}, r.to_dict())
        return f"status: {r.status}\n" + r.summary()

    def read_spec() -> str:
        """Read the task's one-paragraph spec (spec.md) and the list of files in the workspace."""
        files = sorted(p.relative_to(ws.work).as_posix() for p in ws.work.rglob("*") if p.is_file())
        spec = (ws.work / "spec.md").read_text() if (ws.work / "spec.md").is_file() else "(no spec.md)"
        out = f"task: {ws.name}\nfiles: {', '.join(files)}\nspec:\n{spec}"
        log.add("read_spec", {}, {"files": files})
        return out

    def read_source(file: str) -> str:
        """Read a Verilog or Markdown file from the workspace, with line numbers."""
        try:
            out = ws.numbered(file)
        except WorkspaceError as e:
            out = f"error: {e}"
        log.add("read_source", {"file": file}, {"chars": len(out)})
        return out

    def propose_patch(file: str, old: str, new: str, reason: str) -> str:
        """Edit the design under test: replace the exact text `old` (must match once) with `new`
        in `file`. The testbench cannot be edited. Needs human approval. Give a one-line reason."""
        try:
            diff = ws.apply_replace(file, old, new)
            out = "applied\n" + diff
            res = {"applied": True, "diff": diff, "reason": reason}
        except WorkspaceError as e:
            out = f"rejected: {e}"
            res = {"applied": False, "error": str(e), "reason": reason}
        log.add("propose_patch", {"file": file, "old": old, "new": new, "reason": reason}, res)
        return out

    def show_diff() -> str:
        """Show the unified diff of everything changed so far versus the original task."""
        d = ws.combined_diff() or "(no changes)"
        log.add("show_diff", {}, {"chars": len(d)})
        return d

    return {
        "run_testbench": tool(run_testbench, min_scope="READ_ONLY", idempotent=True),
        "read_spec": tool(read_spec, min_scope="READ_ONLY", idempotent=True),
        "read_source": tool(read_source, min_scope="READ_ONLY", idempotent=True),
        "show_diff": tool(show_diff, min_scope="READ_ONLY", idempotent=True),
        "propose_patch": tool(propose_patch),
    }


def dumps(obj: Any) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False)
