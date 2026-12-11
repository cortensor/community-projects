"""One probe per OpenMinion building block (plan 4, task 2).

Each probe is a small known-answer experiment against the prepared home in `ctx.home`. Expected
echo outcomes come from spikes/RESULTS.md (S1-S7); a probe that reproduces a known rough edge
cites the section in its reason. Probes never start a daemon, never leave an `mcp serve` process
running, and put any extra home or scheduled job under the probe's own home or scratch folder.

The framework (probes.base) owns block, name, provider, model, duration and the offline flag;
a probe supplies status, reason and details. Every OpenMinion call goes through ctx.log.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sqlite3
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from hallmarked.findings import openminion_version
from hallmarked.probes.base import ECHO, ProbeContext, ProbeResult
from hallmarked.worker import MARKER, _set_runtime, clean_env, openminion_cli

NEEDS_LIVE_REASON = "needs a live provider"
_CLI_TIMEOUT_S = 90
_REASON_MAX = 280


class ProbeStepError(RuntimeError):
    """A step of a probe could not run; the probe reports `failed` with this message."""


def _one_line(text: str) -> str:
    return " ".join(str(text).split())[:_REASON_MAX]


def _nonce() -> str:
    return uuid.uuid4().hex[:8]


class _Budget:
    """Wall-clock budget shared by every step of one probe (the framework kills at ctx.timeout_s)."""

    def __init__(self, timeout_s: int) -> None:
        self._end = time.monotonic() + max(1, timeout_s) - 5

    def step(self, cap: int = _CLI_TIMEOUT_S) -> float:
        left = self._end - time.monotonic()
        if left < 3:
            raise ProbeStepError("probe ran out of time before this step")
        return min(float(cap), left)


@dataclass
class CliResult:
    returncode: int
    stdout: str
    stderr: str

    def json(self, what: str) -> dict:
        """First JSON object in stdout (OpenMinion logs go to stderr, but be tolerant)."""
        start = self.stdout.find("{")
        if start < 0:
            raise ProbeStepError(f"{what}: no JSON on stdout (exit {self.returncode}): {_one_line(self.stderr[-160:])}")
        try:
            obj, _ = json.JSONDecoder().raw_decode(self.stdout[start:])
        except ValueError as exc:
            raise ProbeStepError(f"{what}: stdout is not JSON: {exc}") from exc
        if not isinstance(obj, dict):
            raise ProbeStepError(f"{what}: JSON is not an object")
        return obj


def _kill_group(pid: int) -> None:
    try:
        os.killpg(pid, signal.SIGKILL)
    except (OSError, ProcessLookupError):
        pass


def run_cli(ctx: ProbeContext, home: Path, block: str, operation: str, args: list[str], budget: _Budget,
            *, cap: int = _CLI_TIMEOUT_S) -> CliResult:
    """Run `openminion ARGS` with OPENMINION_HOME=home; record it in the findings log. The process
    group is killed afterwards, so a child it started (an MCP server) cannot outlive the call."""
    timeout = budget.step(cap)
    with ctx.log.call(block, operation, ctx.provider, ctx.model) as rec:
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            proc = subprocess.Popen([openminion_cli(), *args], env=clean_env(home, ctx.provider),
                                    stdin=subprocess.DEVNULL, stdout=out, stderr=err, start_new_session=True)
            try:
                try:
                    rc = proc.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    rec["exit_code"] = None
                    raise ProbeStepError(f"openminion {operation} timed out after {int(timeout)}s") from None
            finally:
                _kill_group(proc.pid)
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
            rec["exit_code"] = rc
            out.seek(0)
            err.seek(0)
            return CliResult(rc, out.read().decode("utf-8", "replace"), err.read().decode("utf-8", "replace"))


def _ok_cli(res: CliResult, what: str) -> CliResult:
    if res.returncode != 0:
        tail = _one_line((res.stderr or res.stdout)[-200:])
        raise ProbeStepError(f"openminion {what} exited {res.returncode}: {tail}")
    return res


class BlockProbe:
    """Base class: subclasses set block/name/needs_live and implement check()."""
    block = ""
    name = ""
    needs_live = False

    def check(self, ctx: ProbeContext) -> tuple[str, str, dict[str, Any]]:  # pragma: no cover - abstract
        raise NotImplementedError

    def run(self, ctx: ProbeContext) -> ProbeResult:
        if self.needs_live and ctx.provider == ECHO:  # the framework never gets here; keep the rule local
            status, reason, details = "not_run", NEEDS_LIVE_REASON, {}
        else:
            try:
                status, reason, details = self.check(ctx)
            except ProbeStepError as exc:
                status, reason, details = "failed", str(exc), {}
        return ProbeResult(block=self.block, name=self.name, status=status, reason=_one_line(reason),
                           provider=ctx.provider, model=ctx.model, details=details,
                           offline=ctx.provider == ECHO, openminion_version=openminion_version())


def _agent_turn(ctx: ProbeContext, block: str, operation: str, message: str, *, session_id: str | None = None,
                **agent_kw: Any) -> Any:
    """One `Agent.run` turn through the findings log; returns the AgentRunResult."""
    from openminion import Agent
    with ctx.log.call(block, operation, ctx.provider, ctx.model) as rec:
        with Agent(session_id=session_id or f"hm-probe-{block}-{_nonce()}", **agent_kw) as agent:
            result = agent.run(message)
        rec["run_id"] = getattr(result, "run_id", None)
        return result


def _stats(result: Any) -> dict[str, Any]:
    stats = getattr(result, "stats", None)
    if hasattr(stats, "model_dump"):
        stats = stats.model_dump()
    elif stats is not None and not isinstance(stats, dict):
        stats = vars(stats)
    return json.loads(json.dumps(stats or {}, default=str))


def brain_session_id(session_id: str, thread_id: str) -> str:
    """Id under which the brain stores a turn's events and telemetry: `<session>::conv:<thread>`
    (observed on 0.1.25; `context-trace` needs it, the plain session id is "not found")."""
    return f"{session_id}::conv:{thread_id}"


# -- execution ---------------------------------------------------------------------------------

class ExecutionProbe(BlockProbe):
    block, name, needs_live = "execution", "run_turn", False

    def check(self, ctx):
        marker = f"HM-EXEC-{_nonce()}"
        result = _agent_turn(ctx, self.block, "Agent.run", f"Reply briefly. Reference: {marker}")
        text = (result.text or "").strip()
        details = {"run_id": result.run_id, "session_id": result.session_id, "stats": _stats(result),
                   "text_head": text[:120], "marker_in_reply": marker in text}
        if not text:
            return "failed", "Agent.run returned an empty reply", details
        if not result.run_id:
            return "failed", "Agent.run returned no run_id", details
        return "worked", "", details


# -- structured output -------------------------------------------------------------------------

def looks_like_characters(value: Any) -> bool:
    """The S3 case-6 symptom: a non-empty list made only of one-character strings."""
    return isinstance(value, list) and bool(value) and all(isinstance(x, str) and len(x) == 1 for x in value)


class StructuredOutputProbe(BlockProbe):
    block, name, needs_live = "structured_output", "output_type", False

    def check(self, ctx):
        from pydantic import BaseModel

        class Verdict(BaseModel):
            decision: str

        details: dict[str, Any] = {}
        one = '{"decision": "ok"}'
        res = _agent_turn(ctx, self.block, "Agent.run output_type=model",
                          f"Reply with exactly this JSON and nothing else: {one}", output_type=Verdict)
        if not isinstance(res.output, Verdict) or res.output.decision != "ok":
            details["model_output"] = repr(res.output)[:200]
            return "failed", "pydantic output_type did not return the expected model", details
        details["model_case"] = "returned Verdict(decision='ok')"
        listing = f"[{one}]"
        try:
            lres = _agent_turn(ctx, self.block, "Agent.run output_type=list",
                               f"Reply with exactly this JSON and nothing else: {listing}",
                               output_type=list[Verdict])
        except Exception as exc:  # noqa: BLE001 - any error here is a failed turn, not the #1004 symptom
            # S3/S7: #1004 returns characters silently, with no exception; an exception is a timeout,
            # provider or auth error and says nothing about list[...] support.
            details["list_case"] = f"raised {type(exc).__name__}: {_one_line(str(exc))[:160]}"
            return "failed", f"output_type=list[...] turn raised {type(exc).__name__}: {_one_line(str(exc))[:160]}", details
        out = lres.output
        details["list_case_type"] = type(out).__name__
        details["list_case_length"] = len(out) if hasattr(out, "__len__") else None
        if looks_like_characters(out):
            details["list_case"] = "list of single characters, no exception"
            return ("worked_with_workaround",
                    "S3/S7 (#1004): list[...] output_type is coerced with list(text) and returns characters "
                    "silently; use a pydantic model and parse result.text yourself",
                    details)
        if isinstance(out, list) and out and all(isinstance(x, Verdict) for x in out):
            details["list_case"] = "list of Verdict"
            return "worked", "", details
        details["list_case"] = repr(out)[:200]
        return "worked_with_workaround", "pydantic model works; output_type=list[...] returned an unexpected value", details


# -- tools and permissions (live only) -------------------------------------------------------

class ToolsProbe(BlockProbe):
    """A `@tool` call. Not exercised against a live model yet: echo makes no tool calls (S3)."""
    block, name, needs_live = "tools", "tool_call", True

    def check(self, ctx):
        from openminion import tool

        calls: list[str] = []
        token = f"HM-TOOL-{_nonce()}"

        @tool(min_scope="READ_ONLY", idempotent=True)
        def hallmarked_probe_lookup(code: str) -> str:
            """Return a fixed answer for one code."""
            calls.append(code)
            return f"answer for {code}: {token}"

        res = _agent_turn(ctx, self.block, "Agent.run tool", f"Look up code {token} and answer in one sentence.",
                          instructions="Use hallmarked_probe_lookup and answer in one sentence.",
                          tools=[hallmarked_probe_lookup], forced_tools=["hallmarked_probe_lookup"])
        stats = _stats(res)
        details = {"stats": stats, "handler_calls": len(calls), "text_head": (res.text or "")[:120]}
        if not calls:
            return "failed", "the tool handler was never called", details
        return "worked", "", details


class PermissionsProbe(BlockProbe):
    """A read-only tool runs, a write tool is refused through approval_callback. Not exercised
    against a live model yet; what policy asks approval for is decided by the home's action policy."""
    block, name, needs_live = "permissions", "approval_callback", True

    def check(self, ctx):
        from openminion import tool

        target = ctx.scratch / "permissions-write-target.txt"
        asked: list[str] = []
        token = f"HM-PERM-{_nonce()}"

        @tool(min_scope="READ_ONLY", idempotent=True)
        def hallmarked_probe_read(key: str) -> str:
            """Read one fixed value."""
            return f"value of {key}: {token}"

        @tool(min_scope="WRITE_SAFE")
        def hallmarked_probe_write(text: str) -> str:
            """Write text to the probe's scratch file."""
            target.write_text(text, encoding="utf-8")
            return "written"

        def decide(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
            asked.append(tool_name)
            return tool_name == "hallmarked_probe_read"

        from openminion import Agent
        tools = [hallmarked_probe_read, hallmarked_probe_write]
        details: dict[str, Any] = {}

        def turn(op: str, message: str, forced: str) -> Any:
            with ctx.log.call(self.block, op, ctx.provider, ctx.model) as rec:
                with Agent(session_id=f"hm-probe-permissions-{_nonce()}", tools=tools,
                           instructions=f"Call {forced} once, then answer in one sentence.",
                           forced_tools=[forced]) as agent:
                    result = agent.run(message, approval_callback=decide)
                rec["run_id"] = getattr(result, "run_id", None)
                return result

        read = turn("Agent.run read tool", f"Read the value for {token}.", "hallmarked_probe_read")
        details["read_reply_head"] = (read.text or "")[:120]
        details["read_marker_in_reply"] = token in (read.text or "")
        write = turn("Agent.run write tool", f"Write the text {token}.", "hallmarked_probe_write")
        details["write_reply_head"] = (write.text or "")[:120]
        details["write_file_exists"] = target.exists()
        details["approval_requests"] = list(asked)
        if target.exists():
            if "hallmarked_probe_write" in asked:
                return "failed", "the write tool ran although approval_callback refused it", details
            return "failed", "the write tool ran and approval_callback was never asked about it", details
        if "hallmarked_probe_write" not in asked:
            return "failed", "no approval was requested for the write tool (it did not run, but it was not refused through the callback)", details
        if not details["read_marker_in_reply"]:
            return "failed", "the read-only tool's answer did not reach the reply", details
        return "worked", "", details


# -- sessions ----------------------------------------------------------------------------------

class SessionsProbe(BlockProbe):
    """Two turns with one session id. Offline: the session store holds both turns. On a live
    provider: also that the second turn can use the first turn's content."""
    block, name, needs_live = "sessions", "two_turns", False

    def check(self, ctx):
        from openminion import Agent
        budget = _Budget(ctx.timeout_s)
        sid = f"hm-probe-sessions-{_nonce()}"
        one, two = f"HM-ONE-{_nonce()}", f"HM-TWO-{_nonce()}"
        live = ctx.provider != ECHO
        m1 = f"Remember this code word: {one}. Reply ok." if live else f"first turn {one}"
        m2 = "What code word did I ask you to remember? Reply with it." if live else f"second turn {two}"
        with ctx.log.call(self.block, "Agent.run x2 same session", ctx.provider, ctx.model) as rec:
            with Agent(session_id=sid) as agent:
                r1 = agent.run(m1)
                r2 = agent.run(m2)
            rec["run_id"] = r2.run_id
        details: dict[str, Any] = {"session_id": sid, "run_ids": [r1.run_id, r2.run_id],
                                   "same_session_id": r1.session_id == r2.session_id == sid}
        if not details["same_session_id"]:
            return "failed", "the two turns did not report the session id that was passed", details
        timeline = run_cli(ctx, ctx.home, self.block, "sessions timeline", ["sessions", "timeline", sid, "--json"], budget)
        data = _ok_cli(timeline, "sessions timeline").json("sessions timeline")
        msgs = [e for e in data.get("entries", []) if isinstance(e, dict) and e.get("kind") == "message"]
        users = [str(e.get("summary", "")) for e in msgs if e.get("actor") == "user"]
        assistants = [e for e in msgs if e.get("actor") == "assistant"]
        details.update(stored_user_messages=len(users), stored_assistant_messages=len(assistants))
        in_order = len(users) == 2 and one in users[0] and (live or two in users[1])
        if not in_order or len(assistants) != 2:
            return "failed", (f"session store shows {len(users)} user and {len(assistants)} assistant messages for the "
                              "session, expected the two turns in order"), details
        if not live:
            details["content_check"] = "not_run: needs a live provider"
            return ("worked", "offline: the session store holds both turns under one id; whether the second turn can "
                    "use the first turn's content is not checked (needs a live provider)", details)
        recalled = one in (r2.text or "")
        details["content_check"] = "recalled" if recalled else "not recalled"
        details["second_reply_head"] = (r2.text or "")[:120]
        if not recalled:
            return "failed", "the second turn's reply did not contain the first turn's code word", details
        return "worked", "", details


# -- skills ------------------------------------------------------------------------------------

def read_skill_events(home: Path, brain_session: str) -> list[dict[str, Any]]:
    """skill.* telemetry events of one turn's session, read-only from the home's telemetry store."""
    db = home / ".openminion" / "telemetry" / "telemetry.db"
    if not db.is_file():
        raise ProbeStepError(f"no telemetry store at {db.name}")
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=10)
        try:
            rows = con.execute("select event_type, data from events where session_id = ? and event_type like 'skill.%'"
                               " order by id", (brain_session,)).fetchall()
        finally:
            con.close()
    except sqlite3.Error as exc:
        raise ProbeStepError(f"cannot read telemetry store: {exc}") from exc
    out = []
    for event_type, data in rows:
        try:
            payload = json.loads(data)
        except (TypeError, ValueError):
            payload = {}
        out.append({"event_type": event_type, "data": payload if isinstance(payload, dict) else {}})
    return out


def selected_skill_ids(events: list[dict[str, Any]]) -> list[str]:
    ids: list[str] = []
    for ev in events:
        if ev["event_type"] == "skill.selected":
            ids.extend(str(i) for i in ev["data"].get("selected_skill_ids", []) or [])
    return ids


class SkillsProbe(BlockProbe):
    """The rubric skill that prepare_home ingested and admitted (S5): it must be listed `verified`,
    not selected for an unnamed message, and selected when the message names it."""
    block, name, needs_live = "skills", "named_selection", False

    def check(self, ctx):
        budget = _Budget(ctx.timeout_s)
        try:
            marker = json.loads((ctx.home / MARKER).read_text(encoding="utf-8"))
            skill_id = str(marker["skill_id"])
        except (OSError, ValueError, KeyError) as exc:
            raise ProbeStepError(f"home has no ingested skill marker ({type(exc).__name__}); prepare_home did not run") from exc
        listing = _ok_cli(run_cli(ctx, ctx.home, self.block, "skill list", ["skill", "list", "--json"], budget),
                          "skill list").json("skill list")
        entry = next((s for s in listing.get("skills", []) if isinstance(s, dict) and s.get("skill_id") == skill_id), None)
        details: dict[str, Any] = {"skill_id": skill_id, "listed_status": entry.get("status") if entry else None,
                                   "ingest_admit": "done by prepare_home (setup-findings.jsonl), not repeated here"}
        if entry is None or entry.get("status") != "verified":
            return "failed", f"skill {skill_id} is not listed as verified in the home", details
        name = str(entry.get("name") or skill_id.replace("_", "-"))
        runs = {}
        for label, message in (("unnamed", "Review this diff."), ("named", f"Use the {name} skill to review this diff.")):
            sid = f"hm-probe-skills-{label}-{_nonce()}"
            res = _agent_turn(ctx, self.block, f"Agent.run {label}", message, session_id=sid)
            events = read_skill_events(ctx.home, brain_session_id(sid, res.thread_id))
            runs[label] = selected_skill_ids(events)
            details[f"{label}_events"] = [e["event_type"] for e in events]
        details["selected_unnamed"], details["selected_named"] = runs["unnamed"], runs["named"]
        if skill_id not in runs["named"]:
            return "failed", f"skill {skill_id} was not selected although the message named it", details
        if skill_id in runs["unnamed"]:
            return "worked", "", details
        return ("worked_with_workaround",
                f"S5: {skill_id} is selected only when the message names it; the unnamed control did not select it",
                details)


# -- memory ------------------------------------------------------------------------------------

def memory_block_refs(trace_payload: dict[str, Any]) -> list[Any]:
    """All memory_block_refs found in a `status context-trace --json` payload."""
    refs: list[Any] = []
    for trace in trace_payload.get("traces", []) or []:
        decision = trace.get("decision_trace") if isinstance(trace, dict) else None
        if isinstance(decision, dict):
            refs.extend(decision.get("memory_block_refs") or [])
    return refs


class MemoryProbe(BlockProbe):
    """A pinned memory block, seeded with `memory blocks pin`, must reach a later turn; checked in
    `status context-trace` (S5: it did not, on echo). The block is removed again afterwards."""
    block, name, needs_live = "memory", "pinned_block", False

    def check(self, ctx):
        budget = _Budget(ctx.timeout_s)
        root = ctx.home / ".openminion"
        stores = [root / "memory" / "memory.db", root / "state" / "brain" / "memory.db"]
        content = f"HM-LESSON-{_nonce()} always cite the file"
        pinned: list[tuple[Path, str]] = []
        details: dict[str, Any] = {"stores_tried": [str(s.relative_to(ctx.home)) for s in stores]}
        try:
            for store in stores:
                res = run_cli(ctx, ctx.home, self.block, "memory blocks pin",
                              ["memory", "blocks", "--sqlite", str(store), "pin", "active_mission", content,
                               "--agent-id", "openminion"], budget)
                data = _ok_cli(res, "memory blocks pin").json("memory blocks pin")
                block_id = (data.get("block") or {}).get("block_id")
                if not data.get("ok") or not block_id:
                    raise ProbeStepError("memory blocks pin stored no block")
                pinned.append((store, str(block_id)))
            details["pinned_blocks"] = len(pinned)
            sid = f"hm-probe-memory-{_nonce()}"
            res = _agent_turn(ctx, self.block, "Agent.run after pin", "What is the current mission?", session_id=sid)
            trace_res = run_cli(ctx, ctx.home, self.block, "status context-trace",
                                ["status", "context-trace", "--session", brain_session_id(sid, res.thread_id), "--json"], budget)
            payload = trace_res.json("status context-trace")
            if not payload.get("ok"):
                raise ProbeStepError(f"context-trace: {payload.get('code')}: {_one_line(payload.get('message', ''))}")
            refs = memory_block_refs(payload)
            details["traces"] = payload.get("count")
            details["memory_block_refs"] = len(refs)
        finally:
            leftover = []
            for store, block_id in pinned:
                try:
                    un = run_cli(ctx, ctx.home, self.block, "memory blocks unpin",
                                 ["memory", "blocks", "--sqlite", str(store), "unpin", block_id, "--agent-id", "openminion"],
                                 _Budget(40), cap=35)
                    if un.returncode != 0:
                        leftover.append(block_id)
                except ProbeStepError:
                    leftover.append(block_id)
            details["unpinned"] = len(pinned) - len(leftover)
            if leftover:
                details["left_pinned"] = leftover
        if refs:
            return "worked", "", details
        return ("failed",
                f"S5: the pinned block was stored but never reached the turn: memory_block_refs is empty in all "
                f"{details['traces']} context traces; Hallmarked keeps lessons in the prompt instead",
                details)


# -- tasks -------------------------------------------------------------------------------------

def daemon_state_for_home(home: Path | None) -> tuple[str, str]:
    """('ok' | 'mismatch' | 'unreachable' | 'unknown', detail) for the daemon of `home` (None: the
    home OpenMinion itself resolves, OPENMINION_HOME or its default), by GET /v1/health. Never
    starts anything. 'ok' means a daemon is running with that home's config file."""
    try:
        from openminion.cli.transport.daemon_client import probe_daemon_endpoint, resolve_daemon_endpoint
        endpoint = resolve_daemon_endpoint(str(home / ".openminion" / "agents.json") if home is not None else None)
        state, _ = probe_daemon_endpoint(endpoint)
        return state, f"{endpoint.host}:{endpoint.port}"
    except Exception as exc:  # noqa: BLE001 - an unknown state is reported, not guessed
        return "unknown", f"{type(exc).__name__}: {_one_line(str(exc))[:120]}"


def daemon_state(ctx: ProbeContext, block: str = "daemon") -> tuple[str, str]:
    """daemon_state_for_home(ctx.home), recorded in the probe's findings log."""
    with ctx.log.call(block, "GET /v1/health", ctx.provider, ctx.model) as rec:
        state, where = daemon_state_for_home(ctx.home)
        rec["message"] = state
    return state, where


class TasksProbe(BlockProbe):
    block, name, needs_live = "tasks", "cron_create_run", False

    def check(self, ctx):
        budget = _Budget(ctx.timeout_s)
        state, where = daemon_state(ctx, self.block)
        details: dict[str, Any] = {"daemon": state}
        job = None
        try:
            created = _ok_cli(run_cli(ctx, ctx.home, self.block, "cron create",
                                      ["cron", "create", "--instruction", f"hallmarked probe tick {_nonce()}",
                                       "--every-ms", "3600000", "--name", f"hallmarked-probe-{_nonce()}", "--json"], budget),
                              "cron create").json("cron create")
            data = created.get("data") or {}
            job = data.get("task_id")
            if not created.get("ok") or not job:
                return "failed", f"cron create stored no task: {_one_line(str(created.get('error', '')))}", details
            details["scheduler_state"] = (data.get("scheduler") or {}).get("state")
            ran = _ok_cli(run_cli(ctx, ctx.home, self.block, "cron run", ["cron", "run", "--job-id", str(job), "--json"], budget),
                          "cron run").json("cron run")
            run_state = (ran.get("data") or {}).get("state")
            details["run_state"] = run_state
            if not ran.get("ok"):
                return "failed", f"cron run failed: {_one_line(str(ran.get('error', '')))}", details
        finally:
            if job:
                try:
                    run_cli(ctx, ctx.home, self.block, "cron pause", ["cron", "pause", str(job), "--json"],
                            _Budget(40), cap=35)
                except ProbeStepError:
                    details["pause"] = "failed"
        if state == "ok" and run_state not in (None, "queued"):
            return "worked", "", details
        if state == "ok":
            return "failed", f"a daemon is running for this home but the run stayed {run_state}", details
        return ("worked_with_workaround",
                f"S5: cron create works; cron run only queues the run (state {run_state}) because no daemon is running for this home "
                "(the probe never starts one); scheduled canaries need the daemon or system cron",
                details)


# -- MCP ---------------------------------------------------------------------------------------

@dataclass
class McpRoute:
    """Outcome of one way of publishing tools through `mcp serve` and calling them from a client."""
    route: str
    status: str
    reason: str
    details: dict[str, Any]


def find_key(obj: Any, key: str) -> Any:
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        for v in obj.values():
            hit = find_key(v, key)
            if hit is not None:
                return hit
    elif isinstance(obj, list):
        for v in obj:
            hit = find_key(v, key)
            if hit is not None:
                return hit
    return None


class McpProbe(BlockProbe):
    """Publishing: built-in read-only tools through `mcp serve` with an explicit include_tools (S6),
    and Hallmarked's own two tools through `hallmarked mcp serve` (OpenMinion's entry-point tool
    registrar), each called from a second home with `mcp add` + `tools run`. All homes live under
    ctx.scratch. The cell's status is the weakest route's status."""
    block, name, needs_live = "mcp", "publish_and_call", False
    _ORDER = ("worked", "worked_with_workaround", "not_supported", "failed")

    def routes(self) -> list[Callable[[ProbeContext, _Budget], McpRoute]]:
        return [self.route_builtin_tools, self.route_hallmarked_tools]

    def check(self, ctx):
        budget = _Budget(ctx.timeout_s)
        results = [route(ctx, budget) for route in self.routes()]
        details = {r.route: {"status": r.status, "reason": r.reason, **r.details} for r in results}
        worst = max(results, key=lambda r: self._ORDER.index(r.status) if r.status in self._ORDER else len(self._ORDER))
        reason = " | ".join(r.reason for r in results if r.reason)
        return worst.status, reason, details

    def route_builtin_tools(self, ctx: ProbeContext, budget: _Budget) -> McpRoute:
        route = "builtin_time_tools"
        server, client = ctx.scratch / "mcp-server-home", ctx.scratch / "mcp-client-home"
        server.mkdir(parents=True, exist_ok=True)
        client.mkdir(parents=True, exist_ok=True)
        name = f"hmprobe{_nonce()}"
        details: dict[str, Any] = {"include_tools": ["time.*"], "server_name": name}
        for home, label in ((server, "server"), (client, "client")):
            _ok_cli(run_cli(ctx, home, self.block, f"config init ({label} home)", ["config", "init"], budget), f"config init ({label})")
        try:
            _set_runtime(server, {"mcp_publish": {"enabled": True, "include_tools": ["time.*"]}})
        except Exception as exc:  # noqa: BLE001
            raise ProbeStepError(f"could not enable runtime.mcp_publish: {exc}") from exc
        added = run_cli(ctx, client, self.block, "mcp add", [
            "mcp", "add", name, "--trusted", "--env", f"OPENMINION_HOME={server}", "--command", openminion_cli(), "mcp", "serve"], budget)
        _ok_cli(added, "mcp add")
        # the server is started by the client for this one call; run_cli kills its process group afterwards
        called = run_cli(ctx, client, self.block, "tools run (client calls published tool)", [
            "tools", "run", f"mcp.{name}.openminion_tool_time_now", "--json", "{}", "--runtime-source", "inproc"], budget)
        _ok_cli(called, "tools run")
        data = called.json("tools run")
        unix = find_key(data, "unix_seconds")
        details.update(client_tool=f"mcp.{name}.openminion_tool_time_now", call_ok=bool(data.get("ok")),
                       verified=find_key(data, "verified"), unix_seconds=unix if isinstance(unix, int) else None)
        if not data.get("ok") or not isinstance(unix, int):
            return McpRoute(route, "failed", "the client could not call the published time tool", details)
        return McpRoute(route, "worked_with_workaround",
                        "S6: built-in read-only tools published with an explicit include_tools and called from a second "
                        "home", details)

    def route_hallmarked_tools(self, ctx: ProbeContext, budget: _Budget) -> McpRoute:
        """`hallmarked mcp serve` must publish exactly verify_bundle and request_verified_review, and
        a client home must call both: verify_bundle on a folder that is not a bundle answers
        bundle_ok false; request_verified_review returns a `hallmarked review` command, started false."""
        from hallmarked import mcp_server

        route = "hallmarked_tools"
        server, client = ctx.scratch / "mcp-hm-server-home", ctx.scratch / "mcp-hm-client-home"
        client.mkdir(parents=True, exist_ok=True)
        name = f"hmtools{_nonce()}"
        hallmarked_cli = os.path.join(os.path.dirname(openminion_cli()), "hallmarked")
        details: dict[str, Any] = {"route": mcp_server.ROUTE, "include_tools": list(mcp_server.INCLUDE_TOOLS),
                                   "server_name": name}
        _ok_cli(run_cli(ctx, client, self.block, "config init (client home)", ["config", "init"], budget), "config init (client)")
        _ok_cli(run_cli(ctx, client, self.block, "mcp add (hallmarked mcp serve)", [
            "mcp", "add", name, "--trusted", "--command", hallmarked_cli, "mcp", "serve", "--home", str(server)], budget),
                "mcp add")
        browsed = _ok_cli(run_cli(ctx, client, self.block, "mcp browse", ["mcp", "browse", name], budget),
                          "mcp browse").json("mcp browse")
        listed = sorted(str(t.get("remote_name")) for t in browsed.get("tools") or [] if isinstance(t, dict))
        expected = sorted(mcp_server.published_name(t) for t in mcp_server.TOOL_NAMES)
        details["tools_listed"] = listed
        if listed != expected:
            return McpRoute(route, "failed", f"hallmarked mcp serve listed {len(listed)} tool(s), expected exactly "
                            f"{', '.join(mcp_server.TOOL_NAMES)}", details)

        def call(tool: str, args: dict[str, Any]) -> dict[str, Any]:
            flat = mcp_server.published_name(tool).replace(".", "_")
            res = _ok_cli(run_cli(ctx, client, self.block, f"tools run {tool}", [
                "tools", "run", f"mcp.{name}.{flat}", "--json", json.dumps(args), "--runtime-source", "inproc"], budget),
                f"tools run {tool}").json(f"tools run {tool}")
            structured = find_key(res, "structured_content")  # the client wraps the server's result (0.1.25)
            data = structured.get("data") if isinstance(structured, dict) else None
            return data if res.get("ok") and isinstance(data, dict) else {}

        not_a_bundle = ctx.scratch / "not-a-bundle"
        not_a_bundle.mkdir(parents=True, exist_ok=True)
        verified = call("verify_bundle", {"bundle": str(not_a_bundle), "allow_unpinned": True})
        planned = call("request_verified_review", {"pr": "octo/example#1", "roster": "roster.yaml", "out": "jobs/x"})
        details.update(verify_bundle_ok=verified.get("bundle_ok"), verify_failures=len(verified.get("failures") or []),
                       review_started=planned.get("started"), review_command=planned.get("command"))
        if verified.get("bundle_ok") is not False or not verified.get("failures"):
            return McpRoute(route, "failed", "verify_bundle through MCP did not reject a folder that is not a bundle", details)
        if planned.get("started") is not False or not str(planned.get("command", "")).startswith("hallmarked review "):
            return McpRoute(route, "failed", "request_verified_review through MCP did not return a plan", details)
        return McpRoute(route, "worked_with_workaround",
                        "Hallmarked's two tools published via the entry-point registrar as plugin.hallmarked.* "
                        "(listed with the openminion.tool. prefix)", details)


# -- delegation --------------------------------------------------------------------------------

class DelegationProbe(BlockProbe):
    block, name, needs_live = "delegation", "handoff_subagent", False

    def check(self, ctx):
        from openminion import Agent
        from openminion.api.handoff import Handoff, build_delegate_tool, subagent
        details: dict[str, Any] = {}
        with ctx.log.call(self.block, "subagent().run", ctx.provider, ctx.model) as rec:
            with Agent(name="hm-probe-parent", session_id=f"hm-probe-delegation-{_nonce()}") as parent:
                child = subagent(parent, instructions="Reply briefly.", name="hm-probe-child", timeout_seconds=60)
                sub = child.run(f"subagent probe {_nonce()}")
            rec["run_id"] = sub.run_id
        details["subagent_reply_head"] = (sub.text or "")[:120]
        details["subagent_context"] = bool(getattr(child, "subagent_context", None))
        if not (sub.text or "").strip():
            return "failed", "subagent().run returned an empty reply", details

        def handoff(peer: Any, message: str) -> dict[str, Any]:
            tool = build_delegate_tool(Handoff(target=peer, name="transfer_to_peer"))
            res = tool.handler({"message": message})
            return {"ok": res.get("ok"), "keys": sorted(res), "data_keys": sorted(res.get("data", {})),
                    "content_head": str(res.get("content", ""))[:90], "run_state": res.get("data", {}).get("run_state")}

        with ctx.log.call(self.block, "Handoff tool: normal and over-long task", ctx.provider, ctx.model):
            with Agent(name="hm-probe-peer", session_id=f"hm-probe-handoff-{_nonce()}") as peer:
                good = handoff(peer, "summarise: one two three")
                refused = handoff(peer, "x " * 6500)
        details["handoff_normal"], details["handoff_over_limit"] = good, refused
        if good["ok"] is not True or set(good["keys"]) != {"content", "data", "ok"}:
            return "failed", f"Handoff result shape changed: keys {good['keys']}, ok={good['ok']!r}", details
        if refused["ok"] is True and "too long" in refused["content_head"].lower():
            return ("worked_with_workaround",
                    "S7 (#774): Handoff reports ok:True although the target refused an over-long task "
                    f"(run_state {refused['run_state']!r}); judge the content and run_state, never ok", details)
        return "worked", "", details


# -- daemon ------------------------------------------------------------------------------------

class DaemonProbe(BlockProbe):
    block, name, needs_live = "daemon", "v1_turn", False

    def check(self, ctx):
        state, where = daemon_state(ctx)
        details: dict[str, Any] = {"daemon": state, "endpoint": where}
        if state != "ok":
            why = {"unreachable": "no daemon is running for this home",
                   "mismatch": "a daemon answers on this port but was started with a different config",
                   "unknown": f"the daemon state could not be read ({where})"}.get(state, state)
            return "not_run", f"{why}; probes never start a daemon", details
        from openminion.cli.transport.daemon_client import daemon_request, resolve_daemon_endpoint
        endpoint = resolve_daemon_endpoint(str(ctx.home / ".openminion" / "agents.json"))
        payload = {"agent_id": "openminion", "session_id": f"hm-probe-daemon-{_nonce()}", "input_text": f"daemon probe {_nonce()}",
                   "channel": "console", "target": "api-user"}
        with ctx.log.call(self.block, "POST /v1/turn", ctx.provider, ctx.model) as rec:
            try:
                status, body = daemon_request(endpoint=endpoint, method="POST", path="/v1/turn", payload=payload,
                                              timeout_s=max(5.0, ctx.timeout_s - 15))
            except RuntimeError as exc:
                raise ProbeStepError(str(exc)) from exc
            rec["message"] = f"http {status}"
        turn = body.get("turn") if isinstance(body, dict) else None
        details.update(http_status=status, trace_id=(turn or {}).get("trace_id") if isinstance(turn, dict) else None)
        if status == 200 and body.get("ok") and isinstance(turn, dict) and str(turn.get("final_text") or "").strip():
            details["final_text_head"] = str(turn["final_text"])[:120]
            return "worked", "", details
        err = body.get("error") if isinstance(body, dict) else None
        return "failed", f"POST /v1/turn returned http {status}: {_one_line(json.dumps(err, default=str) if err else 'no turn.final_text')}", details


# -- diagnostics -------------------------------------------------------------------------------

class DiagnosticsProbe(BlockProbe):
    block, name, needs_live = "diagnostics", "doctor", False

    def check(self, ctx):
        budget = _Budget(ctx.timeout_s)
        res = run_cli(ctx, ctx.home, self.block, "doctor --check-turn --json", ["doctor", "--check-turn", "--json"], budget)
        data = res.json("doctor --check-turn --json")  # also proves that stdout is clean, parseable JSON (S1)
        summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
        counts = summary.get("counts") or {}
        turn = next((c for c in data.get("checks", []) if isinstance(c, dict) and c.get("id") == "agent.turn_smoke"), None)
        details = {"exit_code": res.returncode, "summary_ok": summary.get("ok"), "counts": counts,
                   "provider": summary.get("provider"), "turn_smoke": turn.get("status") if turn else None,
                   "warnings": [c.get("id") for c in data.get("checks", []) if isinstance(c, dict) and c.get("status") == "warn"]}
        if turn is None:
            return "failed", "doctor --check-turn ran no agent.turn_smoke check", details
        if turn.get("status") != "ok":
            return "failed", f"agent.turn_smoke is {turn.get('status')}: {_one_line(str(turn.get('summary', '')))[:160]}", details
        if not summary.get("ok") or counts.get("fail"):
            return "failed", f"doctor reports {counts.get('fail')} failing checks", details
        return "worked", "", details


PROBE_CLASSES = (ExecutionProbe, StructuredOutputProbe, ToolsProbe, PermissionsProbe, SessionsProbe, SkillsProbe,
                 MemoryProbe, TasksProbe, McpProbe, DelegationProbe, DaemonProbe, DiagnosticsProbe)
