"""Job runner: a fixed sequence of plain-Python steps; no model decides control flow.

Order: roster rules -> snapshot data read from git (a git failure blocks the job before any paid
call) -> prepare and preflight every worker home -> snapshot written -> attempt 1 for all
workers (concurrent within per-provider limits) -> record each finished attempt on this thread
(reply, sealed review, check) -> attempt 2 for workers whose review is not mechanically
acceptable, with feedback from their own failed checks only -> judging of every final attempt's
mechanically upheld/misplaced findings (two judges, a second opinion on splits, then the human
gate) -> merged final review -> status -> close and sign. Judge and second-opinion calls are the
same worker process in role "judge" and share the reviewers' budgets.

Working state lives in the job dir (homes/, specs/, out/, logs/, findings/); the evidence bundle
is written to <job_dir>/bundle, which must not exist yet.
"""
from __future__ import annotations

import hashlib
import json
import os
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable

from hallmarked.bundle import BundleWriter
from hallmarked.checks import CHECKS_VERSION, check_for_kind
from hallmarked.findings import FindingsLog, openminion_version, scrub
from hallmarked.lessons import MEMORY_FALLBACK, MEMORY_NOT_USED, MEMORY_USED
from hallmarked.judging import (HUMAN_DECISIONS, JUDGING_VERSION, VERDICT_KEY, JudgeCall,
                                JudgedFinding, ReviewRecord, apply_human_decision, assign_judges,
                                call_info, call_votes, pick_second_opinion, plan_first_round,
                                plan_second_round, settle)
from hallmarked.merge import assemble_final, job_status
from hallmarked.models import ReviewCheck, parse_review
from hallmarked.reply import extract_json_text, extract_review_text, record_judge_reply, record_reply
from hallmarked.roster import Roster, WorkerSpec, check_roster, preflight
from hallmarked.rubric import load_rubric, rubric_hash
from hallmarked.snapshot import GitError, GitSnapshot
from hallmarked.triage import (SNAPSHOT_FILE, TRIAGE_KEY, TRIAGE_KIND, TriageSnapshot, feedback_lines,
                               parse_triage, triage_final)
from hallmarked.worker import clean_env, home_for, prepare_home

ORCHESTRATOR_LOG = "orchestrator"
JUDGE_SKILL_SUBDIR = "judge"
PREPARE_THREADS = 4
_POLL_S = 0.1
_ERR_MAX = 1000


@dataclass(frozen=True)
class Budgets:
    max_model_calls: int = 60
    max_tokens: int = 400_000
    wall_clock_s: float = 1800
    max_attempts: int = 2
    worker_timeout_s: float = 900
    preflight_timeout_s: float = 600
    judge_call_reserve: int | None = None  # None: 3 per reviewer (see judge_call_reserve)


def judge_call_reserve(budgets: "Budgets", workers: int) -> int:
    """Model calls kept back from max_model_calls for the judging phase: budgets.judge_call_reserve,
    or by default 3 per reviewer (two judge calls and one second opinion per review, one chunk each)."""
    if budgets.judge_call_reserve is not None:
        return max(0, budgets.judge_call_reserve)
    return 3 * max(1, workers)


def turn_timeout_for(worker_timeout_s: float) -> float:
    """agent.run timeout: 30 s under the worker's kill timeout, never below 30 s."""
    return max(30, worker_timeout_s - 30)


def max_steps_for(budgets: "Budgets", workers: int) -> int:
    """runtime.agent_loop_max_steps per worker home: the calls left after the judge call reserve,
    split over every reviewer attempt, so reviewer turns cannot use the judges' share (at least 4)."""
    share = budgets.max_model_calls - judge_call_reserve(budgets, workers)
    return max(4, share // (max(1, workers) * max(1, budgets.max_attempts)))


@dataclass(frozen=True)
class ReviewSummary:
    worker: str
    attempt: int
    schema_valid: bool
    mechanically_acceptable: bool
    passed: int
    fabricated: int
    unsupported: int
    error: str | None = None


@dataclass(frozen=True)
class JobResult:
    status: str  # accepted | rejected | disputed | blocked | budget_exceeded
    bundle_root: Path
    root_hash: str
    reviews: list[ReviewSummary]


@dataclass
class _Run:
    worker: WorkerSpec
    attempt: int
    proc: subprocess.Popen
    started: float
    log_fh: Any
    name: str  # output, spec and log file stem


@dataclass
class JudgingResult:
    findings: list[JudgedFinding]
    calls: list[dict]
    stopped_by: str | None = None


def build_feedback(check: ReviewCheck) -> str:
    """Revision feedback built only from this attempt's own check."""
    lines = ["Your previous review failed these mechanical checks:"]
    if not check.schema_valid:
        lines.append(f"- schema: {check.schema_error}")
    for fc in check.findings:
        for o in fc.outcomes:
            if not o.passed:
                lines.append(f"- finding {fc.index} ({fc.status.value}): {o.name}: {o.detail}")
    lines += feedback_lines(check)  # triage labels, duplicates and reply; none for a code-review check
    lines.append(f"- result: {check.passed} finding(s) passed, {check.fabricated} fabricated, "
                 f"{check.unsupported} unsupported; the review is not mechanically acceptable")
    return "\n".join(lines)


def _count(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _usage(stats: Any) -> tuple[int, int]:
    if not isinstance(stats, dict):
        return 0, 0
    return _count(stats.get("llm_calls")), _count(stats.get("input_tokens")) + _count(stats.get("output_tokens"))


def _kill(proc: subprocess.Popen) -> None:
    try:
        if hasattr(os, "killpg"):
            os.killpg(proc.pid, signal.SIGKILL)  # start_new_session: the group id is the pid
        else:
            proc.kill()
    except (ProcessLookupError, PermissionError):
        pass
    proc.wait()


def _read_jsonl(path: Path) -> list[Any]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    out: list[Any] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            out.append(json.loads(line))
        except ValueError:
            out.append({"unparsed": line})
    return out


class _Job:
    def __init__(self, job_dir: Path, snapshot: GitSnapshot | TriageSnapshot, roster: Roster, rubric_dir: Path,
                 budgets: Budgets, private_key: bytes | None, message_files: dict[str, list[Path]] | None,
                 worker_cmd: list[str], *, offline: bool = False):
        """message_files: offline (echo) test hook, keyed by reviewer id (one file per attempt) or by
        a judge call's output name (first file used). offline: the roster verdict was offline, so
        echo judges may share a provider (assign_judges allow_same_provider)."""
        self.job_dir, self.snapshot, self.roster = job_dir, snapshot, roster
        self.rubric_dir, self.budgets, self.private_key = rubric_dir, budgets, private_key
        self.judge_skill_dir = rubric_dir / JUDGE_SKILL_SUBDIR
        self.message_files = message_files or {}
        self.worker_cmd = worker_cmd
        self.offline = offline
        self.lessons: dict[str, str] = {}  # reviewer id -> lessons text (memory block or its fallback)
        self.memory_roles: dict[str, dict] = {}  # reviewer id -> job.json memory entry
        self.rubric = load_rubric(rubric_dir)
        self.triage = self.rubric.kind == TRIAGE_KIND  # issue triage: TriageSnapshot, triage schema and checks
        self.log = FindingsLog(job_dir / "findings" / f"{ORCHESTRATOR_LOG}.jsonl")
        self.summaries: list[ReviewSummary] = []
        self.records: dict[str, ReviewRecord] = {}  # worker id -> latest recorded attempt
        self.model_calls = 0
        self.tokens = 0
        self.t0 = time.monotonic()
        # called as before_close(writer, status) after result.json is written, while the bundle is still open
        self.before_close: Callable[[BundleWriter, str], None] | None = None

    # -- bundle helpers ------------------------------------------------------
    def _finish(self, writer: BundleWriter, status: str, reasons: list[str],
                stopped_by: str | None = None, extra: dict | None = None) -> JobResult:
        for w in [*self.roster.workers, *self.roster.judges]:
            path = self.job_dir / "findings" / f"{w.id}.jsonl"
            if path.is_file():
                writer.add_json(f"findings/{w.id}.json", {"lines": _read_jsonl(path)}, kind="findings")
        writer.add_json(f"findings/{ORCHESTRATOR_LOG}.json",
                        {"lines": _read_jsonl(self.log.path)}, kind="findings")
        writer.add_json("result.json", {
            "status": status, "reasons": reasons,
            "budget": {"model_calls": self.model_calls, "tokens": self.tokens,
                       "elapsed_s": round(time.monotonic() - self.t0, 3), "stopped_by": stopped_by},
            "reviews": [asdict(s) for s in self.summaries],
            "models": {w.id: w.model for w in [*self.roster.workers, *self.roster.judges]},
            **(extra or {})}, kind="result")
        if self.before_close is not None:
            self.before_close(writer, status)
        root_hash = writer.close(self.private_key)
        return JobResult(status=status, bundle_root=writer.root, root_hash=root_hash,
                         reviews=list(self.summaries))

    def second_opinion_reviewers(self) -> list[WorkerSpec]:
        """Reviewers that pick_second_opinion returns for some writer of this roster (roster order):
        their homes/<id>.judge must be prepared before any judging call runs."""
        pool = [*self.roster.judges, *self.roster.workers]
        judge_ids = {j.id for j in self.roster.judges}
        picked: set[str] = set()
        for w in self.roster.workers:
            pair = assign_judges(w.model, list(self.roster.judges), allow_same_provider=self.offline)
            second = pick_second_opinion(w.model, pair, pool) if pair is not None else None
            if second is not None and second.id not in judge_ids:
                picked.add(second.id)
        return [w for w in self.roster.workers if w.id in picked]

    def _preflight_all(self, writer: BundleWriter, reviewers: bool = True) -> list[str]:
        """prepare_home + preflight for every reviewer home, every judge home (homes/<id>.judge) and
        the judge home of every reviewer that can be a second opinion, at most PREPARE_THREADS at
        once and within each provider's concurrency limit; results are recorded in that order
        (preflight/<id>.json, preflight/<id>.judge.json for a reviewer's judge home) so the bundle
        does not depend on timing. Worker processes never prepare a judge home themselves."""
        max_steps = max_steps_for(self.budgets, len(self.roster.workers))
        homes = ([(w, self.job_dir / "homes" / w.id, self.rubric_dir, "reviewer", w.id)
                  for w in self.roster.workers] if reviewers else [])
        homes += [(j, self.judge_home(j), self.judge_skill_dir, "judge", j.id) for j in self.roster.judges]
        homes += [(w, self.judge_home(w), self.judge_skill_dir, "judge", f"{w.id}.judge")
                  for w in self.second_opinion_reviewers()]
        limits = {p: threading.Semaphore(self.roster.concurrency_for(p)) for p in {h[0].provider for h in homes}}

        def one(w: WorkerSpec, home: Path, skill_dir: Path, role: str, _record: str) -> dict:
            with limits[w.provider]:
                try:
                    with self.log.call("setup", "prepare_home", w.provider, w.model):
                        prepare_home(home, w.provider, w.model, skill_dir, log=self.log, max_steps=max_steps,
                                     role=role)
                except Exception as exc:  # noqa: BLE001 - becomes a blocked reason, never a crash
                    return {"ok": False, "summary": {}, "failed_checks": [],
                            "reason": scrub(f"prepare_home failed: {type(exc).__name__}: {exc}")[:_ERR_MAX]}
                with self.log.call("preflight", "doctor --check-turn", w.provider, w.model) as rec:
                    result = preflight(home, timeout_s=self.budgets.preflight_timeout_s, provider=w.provider)
                    rec["message"] = result.get("reason")
                return result

        with ThreadPoolExecutor(max_workers=max(1, min(PREPARE_THREADS, len(homes)))) as pool:
            futures = [pool.submit(one, *item) for item in homes]
            results = [f.result() for f in futures]
        reasons = []
        for (_, _, _, _, record), result in zip(homes, results):
            writer.add_json(f"preflight/{record}.json", result, kind="preflight")
            if not result.get("ok"):
                reasons.append(f"preflight failed for {record}: {result.get('reason') or 'not ok'}")
        return reasons

    # -- worker processes ----------------------------------------------------
    def _launch(self, writer: BundleWriter, w: WorkerSpec, attempt: int, feedback: str | None) -> _Run:
        files = self.message_files.get(w.id) or []
        message_file = str(files[attempt - 1]) if len(files) >= attempt else None
        where = ({"kind": TRIAGE_KIND, "triage_dir": str(self.snapshot.root), "head_sha": self.snapshot.head_sha}
                 if self.triage else {"repo_dir": str(self.snapshot.repo_dir), "base_sha": self.snapshot.base_sha,
                                      "head_sha": self.snapshot.head_sha})
        spec = {"job_dir": str(self.job_dir), "worker": w.id, "attempt": attempt,
                "provider": w.provider, "model": w.model, **where,
                "rubric_dir": str(self.rubric_dir), "feedback": feedback, "message_file": message_file,
                "turn_timeout_s": turn_timeout_for(self.budgets.worker_timeout_s),
                "lessons": self.lessons.get(w.id, ""),
                "memory": (self.memory_roles.get(w.id) or {}).get("role", MEMORY_FALLBACK)}
        if feedback is not None:
            writer.add_json(f"feedback/{w.id}.attempt{attempt}.json", {"feedback": feedback}, kind="feedback")
        return self._spawn(w, attempt, f"{w.id}.attempt{attempt}", spec)

    def _launch_judge(self, call: JudgeCall) -> _Run:
        j = call.judge
        files = self.message_files.get(call.name) or []
        spec = {"job_dir": str(self.job_dir), "worker": j.id, "attempt": 1, "provider": j.provider,
                "model": j.model, "rubric_dir": str(self.rubric_dir), "skill_dir": str(self.judge_skill_dir),
                "role": "judge", "message": call.message, "out_name": call.name, "feedback": None,
                "message_file": str(files[0]) if files else None,
                "home": str(self.judge_home(j)), "home_prepared": True,
                "turn_timeout_s": turn_timeout_for(self.budgets.worker_timeout_s)}
        return self._spawn(j, 1, call.name, spec)

    def judge_home(self, w: WorkerSpec) -> Path:
        """Every judge-role call (judge or second opinion, even by a reviewer) runs in
        homes/<id>.judge; ids cannot contain a dot, so this is never a reviewer's home."""
        return self.job_dir / "homes" / f"{w.id}.judge"

    def _spawn(self, w: WorkerSpec, attempt: int, name: str, spec: dict) -> _Run:
        spec_path = self.job_dir / "specs" / f"{name}.json"
        spec_path.parent.mkdir(parents=True, exist_ok=True)
        spec_path.write_text(json.dumps(spec, indent=2), encoding="utf-8")
        log_path = self.job_dir / "logs" / f"{name}.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(log_path, "wb")
        try:
            proc = subprocess.Popen([*self.worker_cmd, str(spec_path)], stdin=subprocess.DEVNULL,
                                    stdout=fh, stderr=subprocess.STDOUT, start_new_session=True,
                                    env=clean_env(home_for(spec), w.provider))
        except BaseException:
            fh.close()
            raise
        return _Run(worker=w, attempt=attempt, proc=proc, started=time.monotonic(), log_fh=fh, name=name)

    def _outcome(self, run: _Run, killed: str | None) -> tuple[str, str | None]:
        """(reply, error) for a finished attempt; also adds its stats to the budget."""
        out_path = self.job_dir / "out" / f"{run.name}.json"
        out: Any = None
        read_err = None
        if out_path.is_file():
            try:
                out = json.loads(out_path.read_text(encoding="utf-8"))
                if not isinstance(out, dict):
                    raise ValueError("not a JSON object")
            except (OSError, ValueError) as exc:
                out, read_err = None, f"worker output unreadable: {type(exc).__name__}: {exc}"
        if out is not None:
            calls, tokens = _usage(out.get("stats"))
            self.model_calls += calls
            self.tokens += tokens
        if killed is not None:
            return "", killed
        if out is None:
            return "", read_err or f"worker exited {run.proc.returncode} without an output file"
        if out.get("worker") != run.worker.id or out.get("attempt") != run.attempt:
            return "", "worker output names a different worker or attempt"
        reply = out.get("reply") if isinstance(out.get("reply"), str) else ""
        error = out.get("error")
        error = scrub(str(error))[:_ERR_MAX] if error is not None else None
        if not reply and error is None:
            error = "worker wrote no reply"
        return reply, error

    def _record(self, writer: BundleWriter, run: _Run, killed: str | None) -> ReviewCheck:
        run.log_fh.close()
        reply, error = self._outcome(run, killed)
        return self._seal_and_check(writer, run.worker.id, run.attempt, reply, error)

    def _seal_and_check(self, writer: BundleWriter, w: str, n: int, reply: str,
                        error: str | None) -> ReviewCheck:
        if not reply:
            text = ""
        else:
            text = extract_json_text(reply, TRIAGE_KEY) if self.triage else extract_review_text(reply)
        record_reply(writer, w, n, reply, text, error=error)
        check = check_for_kind(self.rubric.kind, text, self.snapshot, self.rubric,
                               self.snapshot.data if self.triage else None)
        parse = parse_triage if self.triage else parse_review
        review = parse(text)[0] if check.schema_valid else None
        writer.add_check(w, n, check, review, self.snapshot)
        model = next((x.model for x in self.roster.workers if x.id == w), "")
        if w not in self.records or n >= self.records[w].attempt:
            self.records[w] = ReviewRecord(worker=w, model=model, attempt=n, review=review, check=check)
        self.summaries.append(ReviewSummary(
            worker=w, attempt=n, schema_valid=check.schema_valid,
            mechanically_acceptable=check.mechanically_acceptable, passed=check.passed,
            fabricated=check.fabricated, unsupported=check.unsupported, error=error))
        return check

    def _budget_stop(self, work_left: bool) -> str | None:
        b = self.budgets
        if work_left and time.monotonic() - self.t0 > b.wall_clock_s:
            return "wall_clock_s"
        for name, used, limit in (("max_model_calls", self.model_calls, b.max_model_calls),
                                  ("max_tokens", self.tokens, b.max_tokens)):
            if used > limit or (work_left and used >= limit):
                return name
        return None

    def _retry_cuts_reserve(self, running: int) -> bool:
        """True when one more reviewer attempt (max_steps calls), on top of the calls used and the
        attempts still running, could reach into the judge call reserve (ruling R10). Only
        retries are held back: attempt 1 of every worker is sized by max_steps_for."""
        n = len(self.roster.workers)
        steps = max_steps_for(self.budgets, n)
        share = self.budgets.max_model_calls - judge_call_reserve(self.budgets, n)
        return self.model_calls + steps * (running + 1) > share

    def _run_attempts(self, writer: BundleWriter) -> str | None:
        pending: list[tuple[WorkerSpec, int, str | None]] = [(w, 1, None) for w in self.roster.workers]
        running: list[_Run] = []
        stopped_by = None
        try:
            while pending or running:
                for run in list(running):
                    rc = run.proc.poll()
                    timed_out = rc is None and time.monotonic() - run.started > self.budgets.worker_timeout_s
                    if rc is None and not timed_out:
                        continue
                    if timed_out:
                        _kill(run.proc)
                    running.remove(run)
                    check = self._record(writer, run, "timeout" if timed_out else None)
                    if not check.mechanically_acceptable and run.attempt < self.budgets.max_attempts:
                        pending.append((run.worker, run.attempt + 1, build_feedback(check)))
                stopped_by = self._budget_stop(bool(pending or running))
                if stopped_by is not None:
                    for run in list(running):
                        _kill(run.proc)
                        running.remove(run)
                        self._record(writer, run, "killed")
                    pending.clear()
                    break
                busy: dict[str, int] = {}
                for run in running:
                    busy[run.worker.provider] = busy.get(run.worker.provider, 0) + 1
                for item in list(pending):
                    provider = item[0].provider
                    if item[1] > 1 and self._retry_cuts_reserve(len(running)):
                        pending.remove(item)  # the worker keeps its last attempt; judging still runs
                        with self.log.call("attempts", "retry skipped", item[0].provider, item[0].model) as rec:
                            rec["message"] = (f"{item[0].id} attempt {item[1]} not launched: it could use "
                                              "model calls kept for judging")
                        continue
                    if busy.get(provider, 0) < self.roster.concurrency_for(provider):
                        pending.remove(item)
                        try:
                            running.append(self._launch(writer, *item))
                        except OSError as exc:  # e.g. worker command missing: a failed attempt, not a crash
                            self._seal_and_check(writer, item[0].id, item[1], "",
                                                 scrub(f"launch failed: {type(exc).__name__}: {exc}")[:_ERR_MAX])
                            continue
                        busy[provider] = busy.get(provider, 0) + 1
                if running:
                    time.sleep(_POLL_S)
        finally:
            for run in running:  # only reached with live processes when an exception escaped
                _kill(run.proc)
                run.log_fh.close()
        return stopped_by

    # -- judging ---------------------------------------------------------------
    def _seal_verdict(self, writer: BundleWriter, call: JudgeCall, reply: str,
                      error: str | None) -> tuple[dict[int, str | None], dict]:
        """Record the raw reply and seal the extracted verdict, then (only then) parse it.
        A failed call or a verdict missing, duplicating or garbling an index gives None for that
        finding: a failed judge never counts as a pass."""
        text = extract_json_text(reply, VERDICT_KEY) if reply else ""
        record_judge_reply(writer, call.name, reply, text, error=error)
        votes, parse_error = call_votes(call, text, len(self.rubric.judge_questions))
        return votes, call_info(call, error, parse_error)

    def _run_judge_calls(self, writer: BundleWriter, calls: list[JudgeCall],
                         results: dict[str, dict[int, str | None]], infos: list[dict]) -> str | None:
        pending = list(calls)
        running: list[tuple[_Run, JudgeCall]] = []
        stopped_by = None

        def record(run: _Run, call: JudgeCall, killed: str | None) -> None:
            run.log_fh.close()
            reply, error = self._outcome(run, killed)
            results[call.name], info = self._seal_verdict(writer, call, reply, error)
            infos.append(info)

        try:
            while pending or running:
                for item in list(running):
                    run, call = item
                    rc = run.proc.poll()
                    timed_out = rc is None and time.monotonic() - run.started > self.budgets.worker_timeout_s
                    if rc is None and not timed_out:
                        continue
                    if timed_out:
                        _kill(run.proc)
                    running.remove(item)
                    record(run, call, "timeout" if timed_out else None)
                stopped_by = self._budget_stop(bool(pending or running))
                if stopped_by is not None:
                    for item in list(running):
                        _kill(item[0].proc)
                        running.remove(item)
                        record(*item, "killed")
                    pending.clear()
                    break
                busy: dict[str, int] = {}
                for run, _ in running:
                    busy[run.worker.provider] = busy.get(run.worker.provider, 0) + 1
                for call in list(pending):
                    provider = call.judge.provider
                    if busy.get(provider, 0) < self.roster.concurrency_for(provider):
                        pending.remove(call)
                        try:
                            running.append((self._launch_judge(call), call))
                        except OSError as exc:
                            results[call.name], info = self._seal_verdict(
                                writer, call, "", scrub(f"launch failed: {type(exc).__name__}: {exc}")[:_ERR_MAX])
                            infos.append(info)
                            continue
                        busy[provider] = busy.get(provider, 0) + 1
                if running:
                    time.sleep(_POLL_S)
        finally:
            for run, _ in running:  # only reached with live processes when an exception escaped
                _kill(run.proc)
                run.log_fh.close()
        return stopped_by

    def judge(self, writer: BundleWriter, reviews: list[ReviewRecord],
              decide_fn: Callable[[dict], str | None] | None = None) -> JudgingResult:
        """Judge every upheld/misplaced finding of `reviews` (already sealed and checked in
        `writer`), apply the human gate and write judging.json. On a budget stop nothing after
        the stopped round is written and JudgingResult.stopped_by is set."""
        questions = self.rubric.judge_questions
        plan = plan_first_round(reviews, self.roster.judges, questions, self.offline)
        judged = plan.judged
        results: dict[str, dict[int, str | None]] = {}
        infos: list[dict] = []
        stopped = self._run_judge_calls(writer, plan.first_calls, results, infos)
        if stopped is not None:
            return JudgingResult(findings=judged, calls=infos, stopped_by=stopped)
        second_calls = plan_second_round(plan, list(self.roster.judges) + list(self.roster.workers),
                                         results, questions)
        stopped = self._run_judge_calls(writer, second_calls, results, infos)
        if stopped is not None:
            return JudgingResult(findings=judged, calls=infos, stopped_by=stopped)
        settle(plan, results)

        for jf in judged:
            if jf.outcome != "disputed" or decide_fn is None:
                continue
            try:
                answer = decide_fn({"writer": jf.writer, "attempt": jf.attempt, "index": jf.index,
                                    "finding": jf.finding.model_dump(mode="json"), "judges": list(jf.judges),
                                    "votes": list(jf.votes), "second_opinion": jf.to_json()["second_opinion"],
                                    "reason": jf.reason})
            except Exception as exc:  # noqa: BLE001 - a failed prompt leaves the finding disputed
                with self.log.call("judging", "human gate", "human", "human") as rec:
                    rec["message"] = scrub(f"decide_fn failed: {type(exc).__name__}: {exc}")[:_ERR_MAX]
                answer = None
            if not isinstance(answer, str) or answer not in HUMAN_DECISIONS:
                continue
            writer.add_json(f"decisions/{jf.writer}.attempt{jf.attempt}.f{jf.index}.json",
                            {"decision": answer, "by": "human", "finding": jf.finding.model_dump(mode="json")},
                            kind="human_decision")
            apply_human_decision(jf, answer)

        infos.sort(key=lambda c: c["name"])
        writer.add_json("judging.json", {"judging_version": JUDGING_VERSION,
                                         "allow_same_provider": self.offline,
                                         "calls": infos, "findings": [jf.to_json() for jf in judged]},
                        kind="judging")
        return JudgingResult(findings=judged, calls=infos)

    def final_review(self, writer: BundleWriter, reviews: list[ReviewRecord],
                     judged: list[JudgedFinding], job_id: str) -> tuple[list[str], bool]:
        """Write final_review.json/.md; returns (accepted review names, any review accepted)."""
        assemble = triage_final if self.triage else assemble_final
        data, text, accepted = assemble(reviews, judged, {
            "id": job_id, "base_sha": self.snapshot.base_sha, "head_sha": self.snapshot.head_sha,
            "rubric": self.rubric.name})
        writer.add_json("final_review.json", data, kind="final_review")
        writer.add_text("final_review.md", text, kind="final_review")
        return accepted, bool(accepted)


def run_judging(job: _Job, writer: BundleWriter, reviews: list[ReviewRecord],
                decide_fn: Callable[[dict], str | None] | None = None) -> JudgingResult:
    """The judging phase on reviews already sealed and checked in `writer` (also used without
    reviewer workers, e.g. by the judge canary). Every judge home, including the .judge home of a
    reviewer that can be a second opinion, must already be prepared (run_job does it in
    _preflight_all); judge worker processes only check that it is."""
    return job.judge(writer, reviews, decide_fn)


def run_job(job_dir: Path, snapshot: GitSnapshot | TriageSnapshot, roster: Roster, rubric_dir: Path, budgets: Budgets, *,
            allow_echo: bool = False, private_key: bytes | None = None,
            message_files: dict[str, list[Path]] | None = None,
            worker_cmd: list[str] | None = None, target: dict | None = None,
            decide_fn: Callable[[dict], str | None] | None = None,
            job_extra: dict | None = None, canary_plan: dict | None = None, canned_reviews: dict[str, str] | None = None,
            before_close: Callable[[BundleWriter, str], None] | None = None,
            lessons: dict[str, str] | None = None, memory_providers: frozenset[str] | None = None,
            block_roles: dict[str, str] | None = None) -> JobResult:
    """`job_extra` adds keys to job.json (e.g. {"canary": "worker"}); it cannot replace the core keys.
    `canned_reviews` (worker id -> review text for every roster worker) replaces the reviewer
    processes: each text is recorded as that worker's attempt 1 and only the judging phase runs
    (the judge canary). `before_close(writer, status)` runs once the result is written and before
    the bundle is closed. `target` is recorded as job.json's target and must hold no local paths; without it the
    repository's folder name and the snapshot's SHAs are recorded. `decide_fn` is the human gate:
    called once per disputed finding, "uphold"/"reject" settles it, anything else leaves it disputed.

    Building-block roles are recorded in job.json: `blocks` (skills always "used"; memory "used",
    "fallback:lessons_file", "mixed" or "not_used"; any `block_roles` such as the canary's tasks
    route) and `memory` (reviewer id -> role and the sha256 of its lessons text, stored in the
    bundle as lessons/<id>.txt). `lessons` maps reviewer ids to lessons.build text (missing: "").
    A reviewer uses OpenMinion memory only when its provider is in `memory_providers` (from a
    verified probe bundle, lessons.memory_providers); otherwise the lessons go into its
    instructions (the spec's fallback).

    Issue triage: a rubric of kind "triage" needs a TriageSnapshot (and only it takes one); job.json
    then records "kind": "triage", its default target is the snapshot's repo, issue and head_sha,
    and the bundle stores snapshot/triage.json beside the usual snapshot records."""
    job_dir = Path(job_dir).resolve()
    rubric_dir = Path(rubric_dir).resolve()
    job_dir.mkdir(parents=True, exist_ok=True)
    cmd = list(worker_cmd) if worker_cmd is not None else [sys.executable, "-m", "hallmarked.worker"]
    verdict = check_roster(roster, allow_echo)
    job = _Job(job_dir, snapshot, roster, rubric_dir, budgets, private_key, message_files, cmd,
               offline=verdict.offline)
    job.before_close = before_close
    if job.triage != isinstance(snapshot, TriageSnapshot):
        raise ValueError("a triage rubric needs a TriageSnapshot, and a TriageSnapshot needs a triage rubric")
    extra = dict(job_extra or {})
    if "kind" in extra:
        raise ValueError("job_extra may not set kind (it follows the rubric)")
    if canary_plan is not None and "canary" not in extra:
        raise ValueError("canary_plan requires job_extra canary")
    if canned_reviews is not None and extra.get("canary") != "judge":
        raise ValueError("canned_reviews is only allowed for the judge canary (job_extra canary='judge')")
    if canned_reviews is not None and {w.id for w in roster.workers} != set(canned_reviews):
        raise ValueError("canned_reviews must have exactly one review per roster worker")
    unknown = sorted(set(lessons or {}) - {w.id for w in roster.workers})
    if unknown:
        raise ValueError(f"lessons for workers not in the roster: {', '.join(unknown)}")
    if set(block_roles or {}) & {"skills", "memory"}:
        raise ValueError("block_roles may not set the skills or memory role")
    if canned_reviews is None:  # no reviewer turn runs for canned reviews (judge canary): no memory role
        job.lessons = {w.id: (lessons or {}).get(w.id, "") for w in roster.workers}
        job.memory_roles = {w.id: {"role": (MEMORY_USED if w.provider in (memory_providers or ()) and job.lessons[w.id]
                                            else MEMORY_FALLBACK),  # pin_lessons is skipped for empty lessons
                                   "lessons_sha256": hashlib.sha256(job.lessons[w.id].encode("utf-8")).hexdigest()}
                            for w in roster.workers}
    memory_used = {r["role"] for r in job.memory_roles.values()}

    reasons = list(verdict.reasons)
    if any(w.id == ORCHESTRATOR_LOG for w in roster.workers):
        reasons.append(f"worker id {ORCHESTRATOR_LOG!r} is reserved")
    if any(j.id == ORCHESTRATOR_LOG for j in roster.judges):
        reasons.append(f"judge id {ORCHESTRATOR_LOG!r} is reserved")
    if not roster.judges:
        reasons.append("roster has no judges")
    judge_skill_sha = None  # null only in a job blocked for a missing judge skill
    try:
        judge_skill_sha = hashlib.sha256((job.judge_skill_dir / "SKILL.md").read_bytes()).hexdigest()
    except OSError:
        reasons.append(f"rubric has no judge skill ({JUDGE_SKILL_SUBDIR}/SKILL.md)")
    core = {
        "id": job_dir.name,
        "checks_version": CHECKS_VERSION,
        "judging_version": JUDGING_VERSION,
        "rubric": job.rubric.model_dump(),
        "rubric_hash": rubric_hash(rubric_dir),
        "target": dict(target) if target is not None else (
            {"repo": snapshot.data.repo, "issue": snapshot.data.issue.number, "head_sha": snapshot.head_sha}
            if job.triage else
            {"repo": Path(snapshot.repo_dir).name, "base": snapshot.base_sha, "head": snapshot.head_sha}),
        "roster": roster.model_dump(),
        "budgets": asdict(budgets),
        "openminion_version": openminion_version(),
        "offline": verdict.offline,
        "reduced": verdict.reduced,
        "roster_warnings": list(verdict.warnings),
        "judge_skill_sha256": judge_skill_sha,
        "canned_reviews": canned_reviews is not None,
        **({"canary_plan": canary_plan} if canary_plan is not None else {}),
        "blocks": {**(block_roles or {}), "skills": "used",
                   "memory": (MEMORY_NOT_USED if not memory_used else
                              memory_used.pop() if len(memory_used) == 1 else "mixed")},
        "memory": job.memory_roles,
        **({"kind": TRIAGE_KIND} if job.triage else {}),
    }
    if "canary_plan" in extra:
        raise ValueError("job_extra may not set core job.json keys: canary_plan (pass canary_plan=)")
    clash = sorted(set(extra) & set(core))
    if clash:
        raise ValueError(f"job_extra may not set core job.json keys: {', '.join(clash)}")
    meta = {**extra, **core}
    writer = BundleWriter(job_dir / "bundle", meta)
    for wid in sorted(job.lessons):  # before any blocked return: job.json's memory hashes always have their file
        writer.add_text(f"lessons/{wid}.txt", job.lessons[wid], kind="lessons")
    if reasons:
        return job._finish(writer, "blocked", reasons)

    # a triage snapshot whose tree names a file without its text raises LookupError
    snapshot_errors = (GitError, OSError, LookupError, ValueError) if job.triage else (GitError, OSError)
    try:  # read (and cache) everything the bundle and the checks need from git before any paid call
        snapshot.tree()
        snapshot.identifiers()
        snapshot.changed()
        _ = snapshot.diff
    except snapshot_errors as exc:
        return job._finish(writer, "blocked", [scrub(f"snapshot failed: {exc}")[:_ERR_MAX]])

    reasons = job._preflight_all(writer, reviewers=canned_reviews is None)
    if reasons:
        return job._finish(writer, "blocked", reasons)

    writer.add_snapshot(snapshot)
    if job.triage:
        writer.add_snapshot_json(SNAPSHOT_FILE, snapshot.data.model_dump(mode="json"))
    if canned_reviews is not None:
        for w in roster.workers:
            job._seal_and_check(writer, w.id, 1, canned_reviews[w.id], None)
        stopped_by = None
    else:
        stopped_by = job._run_attempts(writer)
    if stopped_by is not None:
        return job._finish(writer, "budget_exceeded", [f"budget {stopped_by} exhausted"], stopped_by)
    reviews = [job.records[w.id] for w in roster.workers if w.id in job.records]
    judging = run_judging(job, writer, reviews, decide_fn)
    if judging.stopped_by is not None:
        return job._finish(writer, "budget_exceeded", [f"budget {judging.stopped_by} exhausted during judging"],
                           judging.stopped_by)
    accepted, any_accepted = job.final_review(writer, reviews, judging.findings, meta["id"])
    disputed = [jf for jf in judging.findings if jf.outcome == "disputed"]
    status = job_status(blocked=False, budget_exceeded=False, any_disputed=bool(disputed),
                        any_review_accepted=any_accepted, final_review_written=True)
    reasons = [f"{len(disputed)} finding(s) disputed"] if disputed else []
    return job._finish(writer, status, reasons, extra={
        "outcomes": [{"writer": jf.writer, "attempt": jf.attempt, "index": jf.index, "outcome": jf.outcome}
                     for jf in judging.findings],
        "accepted_reviews": accepted})
