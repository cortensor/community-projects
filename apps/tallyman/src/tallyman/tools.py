"""OpenMinion tools bound to one issue case. The agent sees only these; the runtime's policy gates each call."""
from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from openminion import tool

from . import envs, sandbox
from .models import IssueCase, ProbeRun, Thread

MAX_READ_LINES = 240


def package_root(version: str) -> Path:
    envs.python_for(version)
    info = envs.env_info(version)
    return Path(info["import_path"]).parent


def _inside(root: Path, rel: str) -> Path:
    p = (root / rel.lstrip("/\\")).resolve()
    if p != root.resolve() and root.resolve() not in p.parents:
        raise ValueError(f"path escapes the installed package: {rel}")
    return p


def trial_table(prev: ProbeRun | None, fix: ProbeRun, r_prev: str | None, r_fix: str) -> str:
    rows = [f"| id | bug_specific | scope | {r_prev or 'R_PREV'} | {r_fix} |", "|---|---|---|---|---|"]
    prev_by = {c.id: c for c in prev.checks} if prev else {}
    ids = [c.id for c in fix.checks] + [i for i in prev_by if i not in {c.id for c in fix.checks}]
    fix_by = {c.id: c for c in fix.checks}
    for i in ids:
        f, p = fix_by.get(i), prev_by.get(i)
        meta = f or p

        def cell(c):
            return "—" if c is None else f"{'PASS' if c.passed else 'FAIL'}: {c.observed[:140]}"

        rows.append(f"| {i} | {meta.bug_specific} | {meta.scope} | {cell(p)} | {cell(f)} |")
    for run in filter(None, (prev, fix)):
        if run.crashed or run.exit_code not in (0, None):
            rows.append(f"\n{run.version} exit={run.exit_code} stderr tail:\n{run.stderr_tail[-900:]}")
    return "\n".join(rows)


def render_fix_diff(parts: list[tuple[int, str]], budget: int = 14_000) -> str:
    """Split each diff into files, put test files first, and keep the whole answer within `budget` characters."""
    files: list[tuple[int, str, str]] = []
    for pr, text in parts:
        chunks = re.split(r"(?m)^(?=diff --git )", text)
        for chunk in chunks:
            if not chunk.strip():
                continue
            head = chunk.splitlines()[0]
            name = head.split(" b/")[-1] if " b/" in head else head
            files.append((pr, name, chunk))
    files.sort(key=lambda f: (0 if "/tests/" in f[1] or f[1].startswith("tests/") or "test_" in f[1] else 1,
                              f[1].endswith(".md")))
    out, used = [], 0
    for pr, name, chunk in files:
        piece = chunk if len(chunk) <= 5000 else chunk[:5000] + "\n[... file diff truncated]\n"
        if used + len(piece) > budget:
            out.append(f"[PR #{pr} {name}: omitted, answer budget reached]")
            continue
        out.append(f"### PR #{pr}: {name}\n{piece}")
        used += len(piece)
    return "\n".join(out) or "no diff available"


def trial_hint(case: IssueCase, prev: ProbeRun | None, fix: ProbeRun) -> str:
    """What the verdict rules would say about this trial, so the agent knows whether it is done."""
    from .verdict import decide
    v = decide(case, prev, fix)
    if v.verdict == "ACCEPTED":
        return ("Status: this probe would be ACCEPTED (" + "; ".join(v.reasons[:2]) + "). If every acceptance item "
                "has a check, call tally_submit_probe now.")
    if v.verdict == "VACUOUS":
        has_defect_check = any(c.bug_specific for c in fix.checks)
        return ("Status: VACUOUS. " + ("No defect check fails on R_PREV, so the probe does not reproduce the original "
                "bug. " if has_defect_check else "The probe has no bug_specific check at all; printing what you "
                "discovered is not a check (use tally_explore for that). ") +
                "Write at least one bug_specific check that exercises exactly what was broken before the fix "
                "and asserts the fixed behaviour.")
    if v.verdict == "REJECTED":
        return ("Status: checks fail on R_FIX: " + "; ".join(r.split(":")[0] for r in v.reasons[:4]) + ". If that is "
                "a probe mistake, fix it. If the published fix really fails the item, keep the check and submit.")
    return f"Status: {v.verdict}. " + (v.reasons[0] if v.reasons else "")


def summary_line(prev: ProbeRun | None, fix: ProbeRun) -> str:
    def marks(run: ProbeRun | None) -> str:
        if run is None:
            return "—"
        return "".join("✓" if c.passed else "✕" for c in run.checks) or "∅"
    return f"{prev.version if prev else 'R_PREV'} {marks(prev)}  →  {fix.version} {marks(fix)}"


@dataclass
class CaseTools:
    case: IssueCase
    thread: Thread
    max_trials: int = 5
    trials: list[dict[str, Any]] = field(default_factory=list)
    submitted: dict[str, str] | None = None
    approvals: list[dict[str, Any]] = field(default_factory=list)
    log: Callable[[str], None] = lambda msg: None
    max_explores: int = 3
    explores: int = 0
    first_read_budget: int = 7
    read_budget_after_trial: int = 4
    reads_since_trial: int = 0

    def _read_allowed(self) -> str | None:
        limit = self.first_read_budget if not self.trials else self.read_budget_after_trial
        if self.reads_since_trial >= limit:
            self.log("    agent · read budget reached; told to trial-run")
            return ("Read budget reached. You have enough context: write the probe now and call tally_trial_run; "
                    "its table shows any wrong import or API use.")
        self.reads_since_trial += 1
        return None

    def approval_callback(self, tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        """Code-enforced policy for unattended runs: only Tallyman's own gated tools are allowed; anything else,
        including anything that could reach GitHub, is denied. Budgets are enforced inside the tools, which answer
        "budget exhausted" instead of running: a denied confirmation would end the whole turn."""
        name = tool_name.split(".")[-1]
        allowed = name in {"tally_trial_run", "tally_explore", "tally_submit_probe"}
        self.approvals.append({"tool": tool_name, "approval_id": approval_id, "allowed": allowed})
        return allowed

    def run_trial(self, script: str) -> str:
        case = self.case
        prev, fix = sandbox.run_pair(case.r_prev, case.r_fix, script)
        self.reads_since_trial = 0
        table = trial_table(prev, fix, case.r_prev, case.r_fix)
        self.log("      " + summary_line(prev, fix))
        self.trials.append({"script": script, "table": table,
                            "prev": prev.model_dump(mode="json", by_alias=True) if prev else None,
                            "fix": fix.model_dump(mode="json", by_alias=True)})
        return f"trial {len(self.trials)}/{self.max_trials}\n{table}\n\n{trial_hint(case, prev, fix)}"

    def build(self) -> list:
        case, thread = self.case, self.thread
        versions = [v for v in (case.r_prev, case.r_fix) if v]

        @tool(name="tally_read_issue", min_scope="READ_ONLY", idempotent=True)
        def tally_read_issue() -> str:
            """Return the full GitHub issue thread, the maintainer's acceptance note and the two releases to compare."""
            self.log("    agent · reads the issue thread")
            return (f"R_PREV = {case.r_prev}\nR_FIX = {case.r_fix}\nMerged fix PRs: "
                    + ", ".join(f"#{m.number} ({m.merge_sha[:9]}, first in {m.first_release})" for m in case.merged_prs)
                    + f"\n\n## Maintainer acceptance note\n{case.acceptance_note}\n\n## Full thread\n{thread.as_text(40_000)}")

        @tool(name="tally_read_fix_diff", min_scope="READ_ONLY", idempotent=True)
        def tally_read_fix_diff() -> str:
            """Return the diff of the merged fix pull request(s), test files first. The maintainer's tests in the
            fix define the exact contract the probe should check (inputs, names, expected values)."""
            from . import github
            self.log("    agent · reads the fix's diff")
            parts = []
            for m in case.merged_prs:
                try:
                    parts.append((m.number, github.pr_diff(m.number)))
                except github.GitHubError as exc:
                    parts.append((m.number, f"(diff unavailable: {exc})"))
            return render_fix_diff(parts)

        @tool(name="tally_list_source", min_scope="READ_ONLY", idempotent=True)
        def tally_list_source(version: str, subdir: str = "") -> str:
            """List files and folders of the installed openminion package for one release (R_PREV or R_FIX)."""
            if version not in versions:
                return f"version must be one of {versions}"
            if (stop := self._read_allowed()):
                return stop
            self.log(f"    agent · lists {version}/openminion/{subdir}")
            d = _inside(package_root(version), subdir)
            if not d.is_dir():
                return f"not a directory: {subdir}"
            names = sorted(p.name + ("/" if p.is_dir() else "") for p in d.iterdir() if p.name != "__pycache__")
            return "\n".join(names[:400])

        @tool(name="tally_read_source", min_scope="READ_ONLY", idempotent=True)
        def tally_read_source(version: str, path: str, start_line: int = 1) -> str:
            """Read up to 240 lines of a file inside the installed openminion package, starting at start_line."""
            if version not in versions:
                return f"version must be one of {versions}"
            if (stop := self._read_allowed()):
                return stop
            self.log(f"    agent · reads {version}/openminion/{path}:{start_line}")
            p = _inside(package_root(version), path)
            if not p.is_file():
                return f"no such file: {path}"
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
            s = max(1, int(start_line))
            chunk = lines[s - 1: s - 1 + MAX_READ_LINES]
            return "\n".join(f"{s + i}: {line}" for i, line in enumerate(chunk)) + (
                f"\n... ({len(lines)} lines total)" if s - 1 + MAX_READ_LINES < len(lines) else "")

        @tool(name="tally_grep_source", min_scope="READ_ONLY", idempotent=True)
        def tally_grep_source(version: str, pattern: str, glob: str = "*.py") -> str:
            """Search the installed openminion package of one release with a regular expression; returns path:line hits."""
            if version not in versions:
                return f"version must be one of {versions}"
            if (stop := self._read_allowed()):
                return stop
            self.log(f"    agent · greps {version} for /{pattern[:60]}/")
            root = package_root(version)
            rx = re.compile(pattern)
            hits = []
            for p in root.rglob("*"):
                if not p.is_file() or "__pycache__" in p.parts or not fnmatch.fnmatch(p.name, glob):
                    continue
                for i, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                    if rx.search(line):
                        hits.append(f"{p.relative_to(root).as_posix()}:{i}: {line.strip()[:200]}")
                        if len(hits) >= 60:
                            return "\n".join(hits) + "\n... (truncated at 60 hits)"
            return "\n".join(hits) or "no matches"

        @tool(name="tally_trial_run", min_scope="WRITE_SAFE", idempotent=False)
        def tally_trial_run(script: str) -> str:
            """Run a probe script on R_PREV and R_FIX in isolated environments and return the per-check table."""
            if len(self.trials) >= self.max_trials:
                return "trial budget exhausted; submit the best probe with tally_submit_probe"
            self.log(f"    agent · trial run {len(self.trials) + 1}/{self.max_trials} on {case.r_prev} and {case.r_fix}")
            return self.run_trial(script)

        @tool(name="tally_submit_probe", min_scope="WRITE_SAFE", idempotent=True)
        def tally_submit_probe(script: str, summary: str) -> str:
            """Submit the final probe script and a two-sentence summary of what it verifies."""
            if "CHECK" not in script:
                return "rejected: the script prints no CHECK lines"
            last = next((t for t in reversed(self.trials) if t["script"] == script), None)
            if last is not None and not any(c.get("bug_specific") for c in (last["fix"] or {}).get("checks", [])):
                return ("rejected: this probe has no bug_specific check, so it cannot show the defect on R_PREV. "
                        "Add a check that reproduces the original bug, trial-run it, then submit.")
            self.submitted = {"script": script, "summary": summary}
            self.log(f"    agent · submits the probe: {summary[:140]}")
            return "probe recorded; Tallyman will re-run it from scratch on both releases"

        @tool(name="tally_explore", min_scope="WRITE_SAFE", idempotent=False)
        def tally_explore(snippet: str) -> str:
            """Run a short exploratory Python snippet on R_FIX only (e.g. print a signature or a default) and return
            its output. Use it to learn the API; it does not count as a trial run."""
            if self.explores >= self.max_explores:
                return "explore budget exhausted; write the probe and call tally_trial_run"
            self.explores += 1
            self.log(f"    agent · explores {case.r_fix} ({self.explores}/{self.max_explores})")
            run = sandbox.run_probe(case.r_fix, snippet, timeout=120)
            out = (run.stdout_tail or "")[-2500:]
            err = (run.stderr_tail or "")[-1200:]
            return f"exit={run.exit_code}\nstdout:\n{out}\nstderr:\n{err}"

        return [tally_read_issue, tally_read_fix_diff, tally_list_source, tally_read_source, tally_grep_source,
                tally_explore, tally_trial_run, tally_submit_probe]
