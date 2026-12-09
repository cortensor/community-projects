"""Run check steps in a fresh OPENMINION_HOME each and evaluate their assertions."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from .assertions import AssertionResult, StepOutput, evaluate
from .checks import Step
from .telemetry import event_counts, query_events

TAIL_CHARS = 6000


@dataclass
class StepResult:
    step: Step
    status: str  # pass | fail | error
    exit_code: int | None
    timed_out: bool
    duration_s: float
    stdout: str
    stderr: str
    assertions: list[tuple[str, AssertionResult]] = field(default_factory=list)  # (kind, result)
    command_line: list[str] = field(default_factory=list)
    telemetry_summary: dict[str, int] = field(default_factory=dict)
    key_events: list[dict] = field(default_factory=list)
    error: str = ""
    home: str = ""  # temp OPENMINION_HOME, deleted after the run unless keep_home
    known_refs: list[str] = field(default_factory=list)  # upstream issues that explain failed assertions
    unexplained: int = 0  # failed assertions no known issue explains
    regressions: list[str] = field(default_factory=list)  # known issues this version should have fixed, failing again
    fixed_confirmed: list[str] = field(default_factory=list)  # fixed issues whose assertion passes

    @property
    def fully_known(self) -> bool:
        """Every failed assertion is explained by a known upstream issue."""
        return self.status == "fail" and bool(self.known_refs) and self.unexplained == 0

    @property
    def failed_assertions(self) -> list[AssertionResult]:
        return [r for _, r in self.assertions if not r.ok]


def resolve_command(command: list[str]) -> list[str]:
    """Run ``python`` and console scripts from the interpreter's own environment.

    That is the environment a new builder installed OpenMinion into.
    """
    exe, rest = command[0], command[1:]
    if exe in ("python", "python3"):
        return [sys.executable, *rest]
    sibling = Path(sys.executable).parent / exe
    if sibling.is_file() and os.access(sibling, os.X_OK):
        return [str(sibling), *rest]
    return [exe, *rest]


def _rebase(obj, old: str, new: str):
    if isinstance(obj, str):
        return new + obj[len(old):] if obj == old or obj.startswith(old + "/") else obj
    if isinstance(obj, dict):
        return {k: _rebase(v, old, new) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_rebase(v, old, new) for v in obj]
    return obj


def _set_dotted(cfg: dict, dotted: str, value) -> None:
    node = cfg
    *parents, leaf = dotted.split(".")
    for key in parents:
        node = node.setdefault(key, {})
    node[leaf] = value


def seed_home(home: Path, template: Path | None, config: dict | None = None) -> None:
    """Copy the template into a fresh home.

    A real ``agents.json`` can hold absolute paths into the home it came from (``storage.path`` does).
    Copied as is, a "fresh" home would share its session state with the original, and a second run of
    an example would replay the first run's reply. So paths under the template's home are moved into
    the new home. ``config`` sets dotted keys on top (a step may need a longer turn timeout).
    """
    (home / ".openminion").mkdir(parents=True, exist_ok=True)
    if template is None:
        return
    target = home / ".openminion" / "agents.json"
    template = template.resolve()
    old_home = template.parent.parent if template.parent.name == ".openminion" else template.parent
    try:
        cfg = _rebase(json.loads(template.read_text()), str(old_home), str(home))
        for dotted, value in (config or {}).items():
            _set_dotted(cfg, dotted, value)
        target.write_text(json.dumps(cfg, indent=2))
    except ValueError:
        shutil.copyfile(template, target)  # not JSON we understand: copy as is


def make_temp_home(prefix: str, template: Path | None, config: dict | None = None) -> Path:
    base = Path(tempfile.mkdtemp(prefix=prefix))
    home = base / "home"
    seed_home(home, template, config)
    return home


def _kill_group(proc: subprocess.Popen) -> None:
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        return
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


# Telemetry events worth keeping as evidence in the report.
KEY_EVENT_TYPES = (
    "llm.call.completed",
    "tool.execution.completed",
    "tool.execution.failed",
    "tool.call.completed",
    "policy.applied",
    "agent.turn.completed",
    "agent.turn.failed",
)
KEY_EVENT_FIELDS = (
    "purpose", "provider", "model", "tool_schema_count", "exposed_tool_count", "entry_tool_spec_count",
    "finish_reason", "tool_name", "status", "outcome", "error", "duration_ms", "output",
)


def collect_key_events(home: Path, started: float, ended: float) -> list[dict]:
    rows = []
    for etype in KEY_EVENT_TYPES:
        for ev in query_events(home, etype, since=started - 1, until=ended + 5):
            rows.append({
                "t": round(ev.timestamp - started, 2),
                "event": ev.event_type,
                **{k: ev.data[k] for k in KEY_EVENT_FIELDS if k in ev.data},
            })
    rows.sort(key=lambda r: r["t"])
    return rows


def run_step(
    step: Step,
    *,
    repo: Path,
    home_template: Path | None,
    keep_home: bool = False,
    extra_env: dict[str, str] | None = None,
    fixed_refs: frozenset[str] | set[str] = frozenset(),
) -> StepResult:
    """``fixed_refs``: known issues the installed version has fixed. A failing assertion for one of them is a
    regression, not a known problem, and a passing one confirms the fix."""
    home = make_temp_home("smokejack-step-", home_template, step.config)
    cwd = (repo / step.cwd).resolve()
    command = resolve_command(step.command)
    env = dict(os.environ)
    env.update(extra_env or {})
    env.update(step.env)
    env["OPENMINION_HOME"] = str(home)
    env["PYTHONUNBUFFERED"] = "1"
    started = time.time()
    timed_out = False
    exit_code: int | None = None
    stdout = stderr = ""
    error = ""
    try:
        proc = subprocess.Popen(
            command, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace",
            start_new_session=True,
        )
    except OSError as exc:
        error = f"could not start: {exc}"
        proc = None
    if proc is not None:
        try:
            stdout, stderr = proc.communicate(timeout=step.timeout)
            exit_code = proc.returncode
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_group(proc)
            stdout, stderr = proc.communicate()
    ended = time.time()
    out = StepOutput(exit_code, stdout, stderr, home, started, ended, timed_out)
    results = [(a.kind, evaluate(a, out)) for a in step.assertions]
    pairs = list(zip(step.assertions, results))
    regressions = [a.known for a, (_, r) in pairs if not r.ok and a.known in fixed_refs]
    fixed_confirmed = [a.known for a, (_, r) in pairs if r.ok and a.known in fixed_refs]
    failed_known = [a.known for a, (_, r) in pairs if not r.ok and a.known and a.known not in fixed_refs]
    result = StepResult(
        step=step,
        status="error" if error else ("pass" if all(r.ok for _, r in results) else "fail"),
        exit_code=exit_code,
        timed_out=timed_out,
        duration_s=round(ended - started, 1),
        stdout=stdout,
        stderr=stderr,
        assertions=results,
        command_line=[*step.command],
        telemetry_summary=event_counts(home),
        key_events=collect_key_events(home, started, ended),
        error=error,
        home=str(home),
        known_refs=list(dict.fromkeys(failed_known)),
        unexplained=sum(1 for a, (_, r) in pairs if not r.ok and (not a.known or a.known in fixed_refs)),
        regressions=list(dict.fromkeys(regressions)),
        fixed_confirmed=list(dict.fromkeys(fixed_confirmed)),
    )
    if not keep_home:
        shutil.rmtree(home.parent, ignore_errors=True)
    return result
