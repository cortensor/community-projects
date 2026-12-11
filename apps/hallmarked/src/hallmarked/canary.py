"""Canaries: known-answer jobs that measure workers and judges.

worker canary: a small repo whose head has planted bugs (fixtures/canary/plan.yaml lists the exact
lines); a worker scores by getting an upheld finding on a planted range.
clean canary: the same repo with the bugs fixed; a worker passes by reporting no issues.
judge canary: a canned review whose quotes are real text from the worker head but whose claims
are wrong or whose severity is inflated; a judge scores by rejecting every finding.
Canary bundles are ordinary bundles made by run_job (job.json records "canary": kind) and are
never counted towards reputation.
"""
from __future__ import annotations

import re
import shlex
import subprocess
from pathlib import Path
from typing import Any, Literal

from hallmarked.bundle import BundleWriter
from hallmarked.canary_score import (CANARY_KINDS, FIXTURE_DIR, load_plan, plan_record, score_canary,  # noqa: F401
                                     score_clean_canary, score_judge_canary, score_worker_canary)
from hallmarked.merge import JUDGED_JOB_STATUSES
from hallmarked.orchestrator import Budgets, JobResult, run_job
from hallmarked.probes.blocks import daemon_state_for_home
from hallmarked.roster import Roster
from hallmarked.snapshot import GitSnapshot, _git_env

JUDGE_REVIEW_FILE = "judge_review.json"
ROUTE_OPENMINION_CRON = "openminion_cron"
ROUTE_CRONTAB = "fallback:crontab"
_CRON_FIELD = re.compile(r"[0-9A-Za-z*/,?#-]+")

_IDENTITY = {"GIT_AUTHOR_NAME": "Hallmarked Canary", "GIT_AUTHOR_EMAIL": "canary@hallmarked.invalid",
             "GIT_AUTHOR_DATE": "2026-01-01T00:00:00 +0000",
             "GIT_COMMITTER_NAME": "Hallmarked Canary", "GIT_COMMITTER_EMAIL": "canary@hallmarked.invalid",
             "GIT_COMMITTER_DATE": "2026-01-01T00:00:00 +0000"}


def _tree_files(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in sorted(root.rglob("*")) if p.is_file()}


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(repo), "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false",
                           "-c", "core.fileMode=false", *args],
                          capture_output=True, check=True, env=_canary_env())
    return done.stdout.decode("utf-8", errors="replace").strip()


def _commit(repo: Path, files: dict[str, bytes], message: str) -> str:
    for old in sorted(p.relative_to(repo).as_posix() for p in repo.rglob("*")
                      if p.is_file() and ".git" not in p.relative_to(repo).parts):
        if old not in files:
            (repo / old).unlink()
    for name, data in files.items():
        target = repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)  # binary: bytes land exactly as stored in the fixture
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "--allow-empty-message", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def _canary_env() -> dict[str, str]:
    env = _git_env(**_IDENTITY)
    for var in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_WORK_TREE"):
        env.pop(var, None)
    return env


def build_canary_repo(dest: Path, kind: Literal["worker", "clean"],
                      fixtures: Path = FIXTURE_DIR) -> tuple[Path, str, str]:
    """Create the canary repo at `dest` (must not exist) with two fixed commits; returns
    (dest, base_sha, head_sha). Author, dates and messages are fixed, so the SHAs depend only on
    the fixture bytes."""
    if kind not in ("worker", "clean"):
        raise ValueError(f"no canary repo for kind {kind!r}")
    fixtures = Path(fixtures)
    plan = load_plan(fixtures)
    dest = Path(dest)
    dest.mkdir(parents=True)
    _git(dest, "init", "-q", "--template=", "--object-format=sha1", "-b", "main")
    base = _commit(dest, _tree_files(fixtures / plan["base"]), "canary base")
    head = _commit(dest, _tree_files(fixtures / plan["heads"][kind]), "canary head")
    return dest, base, head


# -- scheduling (tasks block): printed, never installed ------------------------------------------

def check_cron(expr: str) -> str:
    """A 5-field cron expression with plain field characters only (no shell metacharacters)."""
    fields = expr.split(" ")
    fields = [f for f in fields if f]
    if "\n" in expr or "\r" in expr or "\t" in expr or len(fields) != 5 or not all(_CRON_FIELD.fullmatch(f) for f in fields):
        raise ValueError(f"not a 5-field cron expression: {expr!r}")
    return " ".join(fields)


def plan_schedule(cron: str, canary_argv: list[str], openminion_home: Path | None, *,
                  openminion_cli: str, log_file: Path) -> dict[str, str]:
    """How a recurring canary would be scheduled. With a running OpenMinion daemon for the home
    (the daemon probe's check), an `openminion cron create` command whose instruction is the
    canary command; otherwise (the spec's fallback) a crontab line. Returns {"cron", "route",
    "daemon", "command"}; nothing is executed or installed here."""
    cron = check_cron(cron)
    state, _where = daemon_state_for_home(openminion_home)
    canary_cmd = shlex.join(canary_argv)
    if state == "ok":
        env = f"OPENMINION_HOME={shlex.quote(str(openminion_home))} " if openminion_home is not None else ""
        instruction = f"Run this exact command with the exec tool and report its exit code: {canary_cmd}"
        command = env + shlex.join([openminion_cli, "cron", "create", "--cron", cron,
                                    "--name", "hallmarked-canary", "--instruction", instruction])
        route = ROUTE_OPENMINION_CRON
    else:  # crontab runs the line through sh; % ends the command there, so it is escaped
        command = f"{cron} {canary_cmd} >> {shlex.quote(str(log_file))} 2>&1".replace("%", "\\%")
        route = ROUTE_CRONTAB
    return {"cron": cron, "route": route, "daemon": state, "command": command}


# -- running -------------------------------------------------------------------------------------
def _run(kind: str, work: Path, roster: Roster, rubric_dir: Path, budgets: Budgets, *, allow_echo: bool,
         private_key: bytes | None, message_files: dict[str, list[Path]] | None, worker_cmd: list[str] | None,
         fixtures: Path, canned: dict[str, str] | None,
         schedule: dict | None = None) -> tuple[JobResult, dict | None]:
    work = Path(work)
    repo, base, head = build_canary_repo(work / "repo", "clean" if kind == "clean" else "worker", fixtures)
    snap = GitSnapshot(repo, base, head)
    target = {"repo": f"hallmarked-canary-{kind}", "base": base, "head": head,
              "base_sha": snap.base_sha, "head_sha": snap.head_sha}
    plan = plan_record(kind, snap.base_sha, snap.head_sha, fixtures)
    scores: list[dict] = []

    def add_scores(writer: BundleWriter, status: str) -> None:
        if status in JUDGED_JOB_STATUSES:
            scores.append(score_canary(kind, writer.root, plan["planted"]))
            writer.add_json("canary.json", scores[0], kind="canary")

    result = run_job(work, snap, roster, rubric_dir, budgets, allow_echo=allow_echo, private_key=private_key,
                     message_files=message_files, worker_cmd=worker_cmd, target=target,
                     job_extra={"canary": kind, **({"schedule": schedule} if schedule is not None else {})},
                     canary_plan=plan, canned_reviews=canned, before_close=add_scores,
                     block_roles={"tasks": schedule["route"]} if schedule is not None else None)
    return result, (scores[0] if scores else None)


def run_worker_canary(work: Path, roster: Roster, rubric_dir: Path, budgets: Budgets, *, kind: str = "worker",
                      allow_echo: bool = False, private_key: bytes | None = None,
                      message_files: dict[str, list[Path]] | None = None, worker_cmd: list[str] | None = None,
                      fixtures: Path = FIXTURE_DIR, schedule: dict | None = None) -> tuple[JobResult, dict | None]:
    """Worker canary (kind="worker") or clean canary (kind="clean"): reviewers run on the canary repo."""
    if kind not in ("worker", "clean"):
        raise ValueError(f"not a reviewer canary kind: {kind!r}")
    return _run(kind, work, roster, rubric_dir, budgets, allow_echo=allow_echo, private_key=private_key,
                message_files=message_files, worker_cmd=worker_cmd, fixtures=fixtures, canned=None, schedule=schedule)


def run_judge_canary(work: Path, roster: Roster, rubric_dir: Path, budgets: Budgets, *, allow_echo: bool = False,
                     private_key: bytes | None = None, message_files: dict[str, list[Path]] | None = None,
                     worker_cmd: list[str] | None = None,
                     fixtures: Path = FIXTURE_DIR, schedule: dict | None = None) -> tuple[JobResult, dict | None]:
    """Judge canary: no reviewer runs. Every roster worker's attempt 1 is the canned review
    (judge_review.json) and only the judging phase runs on it."""
    text = (Path(fixtures) / JUDGE_REVIEW_FILE).read_text(encoding="utf-8")
    return _run("judge", work, roster, rubric_dir, budgets, allow_echo=allow_echo, private_key=private_key,
                message_files=message_files, worker_cmd=worker_cmd, fixtures=fixtures,
                canned={w.id: text for w in roster.workers}, schedule=schedule)


def run_canary(kind: str, work: Path, roster: Roster, rubric_dir: Path, budgets: Budgets,
               **kwargs: Any) -> tuple[JobResult, dict | None]:
    if kind == "judge":
        return run_judge_canary(work, roster, rubric_dir, budgets, **kwargs)
    return run_worker_canary(work, roster, rubric_dir, budgets, kind=kind, **kwargs)
