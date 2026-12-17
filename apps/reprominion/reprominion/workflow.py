"""The ReproMinion workflow: intake -> draft -> sandbox -> verdict -> report."""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from openminion import (
    Agent,
    AgentOutputValidationError,
    ProviderError,
    TurnTimeoutError,
    subagent,
)

from .agents import (
    INTAKE_INSTRUCTIONS,
    MEMORY_RECALL_INSTRUCTIONS,
    MEMORY_SAVE_INSTRUCTIONS,
    PLANNER_INSTRUCTIONS,
    SKILL_SCOUT_INSTRUCTIONS,
    PUBLISH_INSTRUCTIONS,
    VERIFIER_INSTRUCTIONS,
    VerifyRecorder,
    make_fetch_tool,
    make_publish_tool,
    make_run_script_tool,
)
from .approvals import ApprovalGate, gate_for_tool
from .github_issue import (
    cache_issue,
    fetch_issue,
    issue_for_prompt,
    load_cached_issue,
)
from .models import (
    Criterion,
    DeterminismCheck,
    IssueRef,
    ReproPlan,
    RunResult,
    Verdict,
    VerdictEvaluation,
    VerdictReport,
    utc_now_iso,
)
from .report import write_attempt_artifact, write_outputs
from .runtime_info import (
    ensure_provider_key,
    describe_runtime,
    model_summary,
)
from .sandbox import (
    Sandbox,
    SandboxError,
    format_run_log,
    validate_script,
)
from .verdict import evaluate

PlannerFn = Callable[[str, dict[str, Any] | None], ReproPlan]


def is_rate_limit_error(exc: BaseException) -> bool:
    """True when a provider exception looks like quota / rate limiting."""

    code = str(getattr(exc, "code", "") or "")
    text = f"{code} {exc}".upper()
    return "RATE_LIMITED" in text or "RATE LIMIT" in text or "HTTP 429" in text


def recover_plan_from_text(text: str) -> ReproPlan | None:
    """Best-effort second pass over raw model text after schema validation failed.

    Strips the ``openminion: `` display prefix and, if needed, extracts the first
    JSON object, then validates through ``ReproPlan``'s tolerant before-validator.
    Returns ``None`` if nothing usable is there.
    """

    raw = (text or "").strip()
    if raw.startswith("openminion:"):
        raw = raw.split(":", 1)[1].strip()
    candidates: list[str] = [raw]
    start = raw.find("{")
    end = raw.rfind("}")
    if start >= 0 and end > start:
        candidates.append(raw[start : end + 1])
    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except (json.JSONDecodeError, TypeError):
            continue
        try:
            return ReproPlan.model_validate(data)
        except Exception:  # noqa: BLE001 - validation means "not recoverable"
            continue
    return None


class PlanDraftError(RuntimeError):
    """The planner could not produce a valid ReproPlan this attempt."""

    def __init__(self, message: str, raw_text: str = "") -> None:
        super().__init__(message)
        self.raw_text = raw_text


@dataclass
class AttemptRecord:
    attempt: int
    plan: ReproPlan | None
    run: RunResult | None
    evaluation: VerdictEvaluation
    guard_violations: list[str]
    note: str = ""


class ReproWorkflow:
    """One issue in, one verdict + artifacts out."""

    def __init__(
        self,
        workspace: str | Path,
        ref: IssueRef,
        *,
        version: str = "0.1.27",
        package: str = "openminion",
        max_attempts: int = 3,
        timeout_s: float = 60.0,
        turn_timeout_s: float = 240.0,
        use_agents: bool = True,
        planner: PlannerFn | None = None,
        sandbox: Sandbox | None = None,
        issue: dict[str, Any] | None = None,
        out_root: str | Path | None = None,
        enable_intake: bool = True,
        enable_skill: bool = False,
        enable_memory: bool = True,
        enable_verifier: bool = True,
        openminion_home: str | Path | None = None,
        rate_limit_backoff_s: float | None = None,
    ) -> None:
        self.workspace = Path(workspace).resolve()
        self.ref = ref
        self.package = package
        self.version = version
        self.max_attempts = max(1, int(max_attempts))
        self.timeout_s = float(timeout_s)
        self.turn_timeout_s = float(turn_timeout_s)
        self.use_agents = bool(use_agents)
        self.planner = planner
        self.issue = issue
        self.enable_intake = enable_intake
        self.enable_skill = enable_skill
        self.enable_memory = enable_memory
        self.enable_verifier = enable_verifier
        self.openminion_home = openminion_home
        if rate_limit_backoff_s is None:
            try:
                rate_limit_backoff_s = float(
                    os.environ.get("REPROMINION_RATE_LIMIT_BACKOFF_S", "15")
                )
            except ValueError:
                rate_limit_backoff_s = 15.0
        self.rate_limit_backoff_s = max(0.0, float(rate_limit_backoff_s))

        root = Path(out_root).resolve() if out_root else self.workspace / "out"
        self.out_root = root
        self.out_dir = root / str(ref.number)
        self.issue_key = f"{ref.repo.replace('/', '-')}-{ref.number}"
        self.log_path = self.out_dir / "run.log"
        self.session_id = f"reprominion-{self.issue_key}"
        self.sandbox_root = root / "_sandboxes"
        self.env_cache = root / "_envs"

        self.runtime = describe_runtime(self.openminion_home)
        self.model_meta = model_summary(self.openminion_home)
        self.sandbox = sandbox or Sandbox(self.sandbox_root, self.env_cache)

        self.degraded: list[str] = []
        self.notes: list[str] = []
        self.extras: dict[str, Any] = {"model_calls": [], "sdk_usage": []}
        self._log_queue: list[str] = []
        self._planner_agent: Agent[Any, ReproPlan] | None = None
        self._started = time.monotonic()

    # ------------------------------------------------------------------ log
    def log(self, message: str) -> None:
        elapsed = time.monotonic() - self._started
        line = f"[{elapsed:7.1f}s] {message}"
        self._log_queue.append(line)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")

    def _on_progress(self, event: Any) -> None:
        kind = type(event).__name__
        status = getattr(event, "status_key", None) or getattr(event, "kind", None)
        label = getattr(event, "label", None) or getattr(event, "message", None)
        trace = getattr(event, "trace_id", None)
        bits = [kind]
        if status:
            bits.append(f"status={status}")
        if label:
            bits.append(f"label={str(label)[:80]}")
        if trace:
            bits.append(f"trace={str(trace)[:16]}")
        self.log("progress: " + " ".join(bits))

    def _record_model_call(
        self,
        phase: str,
        *,
        result: Any | None,
        latency_s: float,
        attempt: int | None = None,
    ) -> None:
        stats = getattr(result, "stats", {}) or {}
        entry = {
            "phase": phase,
            "attempt": attempt,
            "latency_s": round(latency_s, 2),
            "llm_calls": stats.get("llm_calls"),
            "tool_calls": stats.get("tool_calls"),
            "tool_errors": stats.get("tool_errors"),
            "input_tokens": stats.get("input_tokens"),
            "output_tokens": stats.get("output_tokens"),
            "session_id": getattr(result, "session_id", None),
        }
        self.extras["model_calls"].append(entry)
        self.log(
            f"model_call phase={phase} attempt={attempt} latency={entry['latency_s']}s "
            f"llm_calls={entry['llm_calls']} tool_calls={entry['tool_calls']} "
            f"tokens={entry['input_tokens']}+{entry['output_tokens']}"
        )

    # --------------------------------------------------------------- intake
    def _run_intake(self) -> None:
        if self.issue is not None:
            return
        cached_path = self.out_dir / "issue.json"
        if self.use_agents and self.enable_intake:
            fetch_tool = make_fetch_tool(self.out_dir, token=os.environ.get("GITHUB_TOKEN"))
            prompt = (
                f"Fetch GitHub issue repo={self.ref.repo!r} number={self.ref.number} "
                "with fetch_github_issue, then give the three-bullet triage."
            )
            t0 = time.monotonic()
            try:
                with Agent(
                    instructions=INTAKE_INSTRUCTIONS,
                    tools=[fetch_tool],
                    forced_tools=["fetch_github_issue"],
                    session_id=f"{self.session_id}-intake",
                ) as agent:
                    result = agent.run_stream(
                        prompt,
                        on_delta=self._on_progress,
                        timeout_seconds=self.turn_timeout_s,
                    )
                latency = time.monotonic() - t0
                self._record_model_call("intake", result=result, latency_s=latency)
                self.extras["intake"] = {
                    "tool_calls": result.stats.get("tool_calls"),
                    "llm_calls": result.stats.get("llm_calls"),
                    "latency_s": round(latency, 2),
                    "reply_excerpt": result.text[:400],
                    "fetched_via_tool": cached_path.exists(),
                    "session_id": result.session_id,
                }
                self.log(f"intake reply: {result.text[:200]!r}")
            except (ProviderError, TurnTimeoutError) as exc:
                self.degraded.append(
                    f"intake agent provider failure: {type(exc).__name__}: {str(exc)[:200]}"
                )
                self.log(f"intake failed: {type(exc).__name__}: {exc}")
            except Exception as exc:  # noqa: BLE001 - intake degrades gracefully
                self.degraded.append(
                    f"intake agent failed: {type(exc).__name__}: {str(exc)[:200]}"
                )
                self.log(f"intake failed: {type(exc).__name__}: {exc}")
        cached = load_cached_issue(cached_path)
        if cached is not None:
            self.issue = cached
            self.log(
                f"issue loaded: {cached.get('repo')}#{cached.get('number')} "
                f"{cached.get('title')!r}"
            )
            return
        self.log("fetching issue directly through the GitHub REST API")
        self.issue = fetch_issue(self.ref.repo, self.ref.number)
        cache_issue(self.issue, cached_path)
        self.log(f"issue fetched: {self.issue.get('title')!r}")

    # ---------------------------------------------------------------- skill
    def run_skill_scout(self) -> dict[str, Any]:
        """Load the stored issue-reproduction skill through the SDK skill.get tool."""

        if not self.use_agents:
            return {"loaded": False, "error": "agents disabled"}
        t0 = time.monotonic()
        try:
            with Agent(
                instructions=SKILL_SCOUT_INSTRUCTIONS,
                tools=["skill.get"],
                forced_tools=["skill.get"],
                session_id="reprominion-skill-scout",
            ) as agent:
                result = agent.run_stream(
                    "Load the skill with skill_id 'issue-reproduction' using skill.get "
                    "(omit version_hash) and return its Hard rules and Procedure step titles.",
                    on_delta=self._on_progress,
                    timeout_seconds=self.turn_timeout_s,
                )
            latency = time.monotonic() - t0
            self._record_model_call("skill_scout", result=result, latency_s=latency)
            loaded = "SKILL_UNAVAILABLE" not in result.text
            info = {
                "loaded": loaded,
                "tool_calls": result.stats.get("tool_calls"),
                "tool_errors": result.stats.get("tool_errors"),
                "llm_calls": result.stats.get("llm_calls"),
                "latency_s": round(latency, 2),
                "reply_excerpt": result.text[:1200],
            }
            self.extras["skill"] = info
            self.log(f"skill scout: loaded={loaded} tool_calls={info['tool_calls']}")
            return info
        except Exception as exc:  # noqa: BLE001 - skill loading is informative
            self.degraded.append(
                f"skill scout failed: {type(exc).__name__}: {str(exc)[:200]}"
            )
            self.log(f"skill scout failed: {type(exc).__name__}: {exc}")
            self.extras["skill"] = {"loaded": False, "error": str(exc)[:300]}
            return self.extras["skill"]

    # --------------------------------------------------------------- memory
    def _memory_recall(self) -> None:
        if not (self.use_agents and self.enable_memory and self.issue is not None):
            return
        prompt = (
            f"Search memory for a prior reproduction recipe for {self.ref.repo} "
            f"issue {self.ref.number} (package {self.package}=={self.version}). "
            "Use memory.search. If memory says there is nothing, reply exactly: no prior recipe."
        )
        t0 = time.monotonic()
        try:
            with Agent(
                instructions=MEMORY_RECALL_INSTRUCTIONS,
                tools=["memory.search"],
                forced_tools=["memory.search"],
                session_id=f"{self.session_id}-memory-recall",
            ) as agent:
                result = agent.run_stream(
                    prompt, on_delta=self._on_progress, timeout_seconds=self.turn_timeout_s
                )
            latency = time.monotonic() - t0
            self._record_model_call("memory_recall", result=result, latency_s=latency)
            info = {
                "tool_calls": result.stats.get("tool_calls"),
                "tool_errors": result.stats.get("tool_errors"),
                "latency_s": round(latency, 2),
                "reply_excerpt": result.text[:600],
            }
            self.extras["memory_recall"] = info
            self.log(f"memory recall: {info['reply_excerpt'][:200]!r}")
        except Exception as exc:  # noqa: BLE001 - memory is optional
            self.degraded.append(
                f"memory recall failed: {type(exc).__name__}: {str(exc)[:200]}"
            )
            self.log(f"memory recall failed: {type(exc).__name__}: {exc}")

    def _memory_save(self, plan: ReproPlan, report_reason: str) -> None:
        if not (self.use_agents and self.enable_memory and self.issue is not None):
            return
        slug = self.ref.repo.replace("/", "-")
        key = f"fact:repro-{slug}-{self.ref.number}"
        criteria = ", ".join(c.kind for c in plan.criteria)
        summary = (
            f"Package {self.package}=={self.version}. Verdict REPRODUCED ({report_reason[:200]}). "
            f"Bug: {plan.bug_summary[:300]}. Hypothesis: {plan.hypothesis[:200]}. "
            f"Criteria: {criteria}. Script saved at out/{self.ref.number}/repro.py."
        )
        prompt = (
            "Save this verified reproduction recipe with memory.write.\n"
            f"key: {key}\n"
            "record_type: fact\n"
            f"title: Repro recipe {self.ref.repo}#{self.ref.number}\n"
            f"tags: [reprominion, repro, {slug}]\n"
            f"content: {summary}"
        )
        gate = gate_for_tool("memory.write", log_path=self.out_dir / "approval_memory.jsonl")
        t0 = time.monotonic()
        try:
            with Agent(
                instructions=MEMORY_SAVE_INSTRUCTIONS,
                tools=["memory.write"],
                forced_tools=["memory.write"],
                session_id=f"{self.session_id}-memory-save",
            ) as agent:
                result = agent.run(
                    prompt,
                    approval_callback=gate,
                    timeout_seconds=self.turn_timeout_s,
                )
            latency = time.monotonic() - t0
            self._record_model_call("memory_save", result=result, latency_s=latency)
            info = {
                "key": key,
                "tool_calls": result.stats.get("tool_calls"),
                "tool_errors": result.stats.get("tool_errors"),
                "latency_s": round(latency, 2),
                "approval": gate.records,
                "reply_excerpt": result.text[:400],
            }
            self.extras["memory_save"] = info
            self.log(
                f"memory save: tool_calls={info['tool_calls']} approval={gate.records}"
            )
        except Exception as exc:  # noqa: BLE001 - memory is optional
            self.degraded.append(
                f"memory save failed: {type(exc).__name__}: {str(exc)[:200]}"
            )
            self.log(f"memory save failed: {type(exc).__name__}: {exc}")

    # --------------------------------------------------------------- planner
    def _planner_prompt(self, attempt: int, previous: dict[str, Any] | None) -> str:
        assert self.issue is not None
        parts = [
            f"Attempt {attempt} of {self.max_attempts} for {self.ref.repo}#{self.ref.number}.",
            f"Pinned package: {self.package}=={self.version}. The script runs offline in a "
            f"clean Python environment containing {self.package}=={self.version} and its "
            f"dependencies (including pydantic), cwd is a scratch directory, timeout is "
            f"{self.timeout_s:.0f}s.",
            "",
            issue_for_prompt(self.issue),
        ]
        if self.extras.get("memory_recall", {}).get("reply_excerpt"):
            excerpt = self.extras["memory_recall"]["reply_excerpt"]
            if "no prior recipe" not in excerpt.lower():
                parts += ["", "Prior repro recipe from memory (may help):", excerpt[:800]]
        if previous:
            run_log = (previous.get("run_log") or "")[-3500:]
            parts += [
                "",
                "--- Previous attempt (did NOT produce REPRODUCED) ---",
                f"Verdict: {previous.get('verdict')} — {previous.get('reason')}",
                f"Exit code: {previous.get('exit_code')} | timed_out: {previous.get('timed_out')}",
            ]
            guard = previous.get("guard") or []
            if guard:
                parts.append("Static guard violations: " + "; ".join(guard))
            if previous.get("script"):
                parts += [
                    "Previous script:",
                    "```python",
                    str(previous["script"])[:6000],
                    "```",
                ]
            if run_log:
                parts += ["Previous sandbox run log:", "```text", run_log, "```"]
            parts += [
                "",
                "Revise the plan using this evidence. Keep the same package/version pin. "
                "If the issue's bug does not reproduce with this script, fix the script so "
                "it exercises the documented expected behaviour more directly; never weaken "
                "the criteria or add an unconditional assertion just to match.",
            ]
        parts += [
            "",
            "Return the ReproPlan JSON object now. Remember: the script must assert the "
            "EXPECTED behaviour and fail on the buggy build.",
        ]
        return "\n".join(parts)

    def _draft_plan(self, prompt: str, previous: dict[str, Any] | None, attempt: int) -> ReproPlan:
        if self.planner is not None:
            return self.planner(prompt, previous)
        if not self.use_agents:
            raise PlanDraftError("no planner is configured (agents disabled)")
        if self._planner_agent is None:
            self._planner_agent = Agent(
                instructions=PLANNER_INSTRUCTIONS,
                output_type=ReproPlan,
                tools=[],
                session_id=self.session_id,
            )
        t0 = time.monotonic()
        rate_limit_retries = 0
        while True:
            try:
                result = self._planner_agent.run_stream(
                    prompt,
                    on_delta=self._on_progress,
                    timeout_seconds=self.turn_timeout_s,
                )
                break
            except AgentOutputValidationError as exc:
                latency = time.monotonic() - t0
                recovered = recover_plan_from_text(exc.raw_text)
                if recovered is not None:
                    self._record_model_call("planner_recovered", result=None, latency_s=latency, attempt=attempt)
                    self.notes.append(
                        "planner reply did not match ReproPlan field names exactly; "
                        "recovered with the tolerant parser (raw text in attempts/)"
                    )
                    self.extras["planner_last"] = {
                        "attempt": attempt,
                        "latency_s": round(latency, 2),
                        "recovered": True,
                        "session_id": getattr(self._planner_agent, "session_id", self.session_id),
                        "llm_calls": None,
                        "text_excerpt": (exc.raw_text or "")[:300],
                    }
                    self.log(
                        "planner reply recovered with the tolerant ReproPlan parser "
                        f"(script {len(recovered.script)} chars)"
                    )
                    return recovered
                self._record_model_call("planner_invalid", result=None, latency_s=latency, attempt=attempt)
                self.log(f"planner returned invalid ReproPlan: {str(exc)[:200]}")
                raise PlanDraftError(
                    f"planner returned invalid ReproPlan JSON: {str(exc)[:300]}",
                    raw_text=exc.raw_text,
                ) from exc
            except (ProviderError, TurnTimeoutError) as exc:
                latency = time.monotonic() - t0
                if (
                    is_rate_limit_error(exc)
                    and rate_limit_retries < 1
                    and self.rate_limit_backoff_s > 0
                ):
                    rate_limit_retries += 1
                    self._record_model_call("planner_rate_limited", result=None, latency_s=latency, attempt=attempt)
                    self.log(
                        "primary planner was rate limited; backing off "
                        f"{self.rate_limit_backoff_s:.0f}s before one retry"
                    )
                    time.sleep(self.rate_limit_backoff_s)
                    continue
                self._record_model_call("planner_primary_error", result=None, latency_s=latency, attempt=attempt)
                self.log(
                    f"primary planner failed: {type(exc).__name__}: {str(exc)[:200]}; "
                    "trying fallback agent profile"
                )
                return self._draft_plan_fallback(prompt, attempt, exc)
        latency = time.monotonic() - t0
        self._record_model_call("planner", result=result, latency_s=latency, attempt=attempt)
        self.extras.setdefault("planner_last", {})
        self.extras["planner_last"] = {
            "attempt": attempt,
            "latency_s": round(latency, 2),
            "session_id": result.session_id,
            "llm_calls": result.stats.get("llm_calls"),
            "text_excerpt": result.text[:300],
        }
        return result.output

    def _draft_plan_fallback(
        self, prompt: str, attempt: int, primary_exc: Exception
    ) -> ReproPlan:
        fallback_model = self.runtime.get("fallback_model") or ""
        if not fallback_model:
            raise PlanDraftError(
                "primary planner failed with "
                f"{type(primary_exc).__name__} and no fallback agent profile is configured"
            ) from primary_exc
        self.extras.setdefault("fallback", {})
        self.extras["fallback"].update(
            {
                "used": True,
                "phase": "planner",
                "trigger": f"{type(primary_exc).__name__}: {str(primary_exc)[:200]}",
                "fallback_model": fallback_model,
            }
        )
        t0 = time.monotonic()
        try:
            with Agent(
                agent_id="fallback",
                instructions=PLANNER_INSTRUCTIONS,
                output_type=ReproPlan,
                tools=[],
                # Sessions are owned by the agent profile that created them, so a
                # fallback agent needs its own session id (observed in 0.1.27).
                session_id=f"{self.session_id}-fallback",
            ) as agent:
                result = agent.run_stream(
                    prompt,
                    on_delta=self._on_progress,
                    timeout_seconds=self.turn_timeout_s,
                )
        except AgentOutputValidationError as exc:
            self._record_model_call("planner_fallback_invalid", result=None, latency_s=time.monotonic() - t0, attempt=attempt)
            raise PlanDraftError(
                f"fallback planner returned invalid ReproPlan JSON: {str(exc)[:300]}",
                raw_text=exc.raw_text,
            ) from exc
        except Exception as exc:  # noqa: BLE001 - surface a combined error
            self._record_model_call("planner_fallback_error", result=None, latency_s=time.monotonic() - t0, attempt=attempt)
            raise PlanDraftError(
                f"primary ({type(primary_exc).__name__}) and fallback "
                f"({type(exc).__name__}) planners both failed: {str(exc)[:300]}"
            ) from exc
        latency = time.monotonic() - t0
        self._record_model_call("planner_fallback", result=result, latency_s=latency, attempt=attempt)
        self.extras["fallback"]["latency_s"] = round(latency, 2)
        return result.output

    # -------------------------------------------------------- determinism
    def _determinism_check(
        self,
        plan: ReproPlan,
        attempt: int,
        python_path: str | Path,
    ) -> DeterminismCheck:
        run_dir = self.sandbox_root / self.issue_key / f"attempt-{attempt}-verify"
        log_path = self.out_dir / "run2.log"
        recorder = VerifyRecorder()
        record: RunResult | None = None
        source = "deterministic-fallback"
        if self.use_agents and self.enable_verifier:
            try:
                tool_fn = make_run_script_tool(
                    sandbox=self.sandbox,
                    python_path=str(python_path),
                    script=plan.script,
                    timeout_s=self.timeout_s,
                    run_dir=run_dir,
                    log_path=log_path,
                    recorder=recorder,
                )
                gate = gate_for_tool(
                    "run_repro_script",
                    log_path=self.out_dir / "approval_verifier.jsonl",
                )
                prompt = (
                    "First run summary: exit_code="
                    f"{getattr(self, '_first_exit_code', 'unknown')}. "
                    "First run output tail:\n"
                    f"{getattr(self, '_first_output_tail', '')[-2000:]}\n"
                    "Call run_repro_script(run_label='verify') once, compare the second "
                    "run with this first run, and reply DETERMINISTIC or NON_DETERMINISTIC."
                )
                t0 = time.monotonic()
                with Agent(
                    name="coordinator",
                    instructions="You coordinate one bounded determinism verification.",
                    tools=[],
                ) as parent:
                    verifier = subagent(
                        parent,
                        name="determinism-verifier",
                        instructions=VERIFIER_INSTRUCTIONS,
                        tools=[tool_fn],
                        timeout_seconds=int(min(150, self.turn_timeout_s)),
                    )
                    # subagent() has no forced_tools parameter (SDK gap); set it directly.
                    verifier.forced_tools = ["run_repro_script"]
                    result = verifier.run(
                        prompt,
                        approval_callback=gate,
                        timeout_seconds=min(150, self.turn_timeout_s),
                    )
                latency = time.monotonic() - t0
                self._record_model_call("verifier_subagent", result=result, latency_s=latency, attempt=attempt)
                self.extras["verifier"] = {
                    "mode": "subagent",
                    "reply_excerpt": result.text[:500],
                    "tool_calls": result.stats.get("tool_calls"),
                    "tool_errors": result.stats.get("tool_errors"),
                    "llm_calls": result.stats.get("llm_calls"),
                    "latency_s": round(latency, 2),
                    "approval": gate.records,
                    "forced_tools_note": "set verifier.forced_tools directly; subagent() lacks the parameter",
                }
                record = recorder.result
                source = "subagent"
                self.log(
                    f"verifier subagent: tool_calls={result.stats.get('tool_calls')} "
                    f"reply={result.text[:180]!r}"
                )
                if record is None:
                    self.degraded.append(
                        "verifier subagent finished without running run_repro_script"
                    )
            except Exception as exc:  # noqa: BLE001 - verifier degrades to parent re-run
                self.degraded.append(
                    f"verifier subagent failed: {type(exc).__name__}: {str(exc)[:200]}"
                )
                self.log(f"verifier subagent failed: {type(exc).__name__}: {exc}")
        if record is None:
            source = "deterministic-fallback"
            self.log("re-running the script deterministically in the parent sandbox")
            record = self.sandbox.run_script(
                python_path, run_dir, plan.script, self.timeout_s, log_path=log_path
            )
        second_eval = evaluate(plan.criteria, record, timeout_s=self.timeout_s)
        identical = second_eval.verdict == Verdict.REPRODUCED
        self.extras.setdefault("verifier", {})
        self.extras["verifier"]["second_run_source"] = source
        detail = (
            f"second run: {second_eval.verdict.value} — {second_eval.reason}"
        )
        self.log(f"determinism: identical={identical} ({detail[:200]})")
        return DeterminismCheck(
            runs=2,
            identical=identical,
            second_exit_code=record.exit_code,
            second_timed_out=record.timed_out,
            detail=detail,
        )

    # ------------------------------------------------------------------ run
    def run(self) -> VerdictReport:
        self.out_dir.mkdir(parents=True, exist_ok=True)
        if self.log_path.exists():
            self.log_path.unlink()
        self._started = time.monotonic()
        self.log(
            f"ReproMinion start: {self.ref.repo}#{self.ref.number} "
            f"package={self.package}=={self.version} max_attempts={self.max_attempts} "
            f"timeout={self.timeout_s:.0f}s agents={self.use_agents}"
        )
        if self.use_agents and self.planner is None:
            ensure_provider_key(self.runtime)
            self.log(
                f"runtime: sdk={self.model_meta['sdk_version']} "
                f"model={self.model_meta['primary_model']} "
                f"fallback={self.model_meta['fallback_model'] or 'none'} "
                f"host={self.model_meta['provider_host']}"
            )
        if self.use_agents and self.enable_skill:
            self.run_skill_scout()

        self._run_intake()
        assert self.issue is not None
        self.log(f"issue: {self.issue.get('title')!r} state={self.issue.get('state')}")
        if self.log_path is not None:
            cache_issue(self.issue, self.out_dir / "issue.json")

        if self.use_agents and self.enable_memory:
            self._memory_recall()

        attempts_detail: list[dict[str, Any]] = []
        last_plan: ReproPlan | None = None
        last_run: RunResult | None = None
        last_python: str | Path | None = None
        final_eval = VerdictEvaluation(verdict=Verdict.INCONCLUSIVE, reason="no attempt ran")
        final_plan: ReproPlan | None = None
        final_run: RunResult | None = None
        determinism: DeterminismCheck | None = None
        previous: dict[str, Any] | None = None
        attempts_used = 0

        for attempt in range(1, self.max_attempts + 1):
            attempts_used = attempt
            self.log(f"--- attempt {attempt}/{self.max_attempts} ---")
            prompt = self._planner_prompt(attempt, previous)
            try:
                plan = self._draft_plan(prompt, previous, attempt)
            except PlanDraftError as exc:
                evaluation = VerdictEvaluation(
                    verdict=Verdict.INCONCLUSIVE,
                    reason=f"planning failed: {str(exc)[:500]}",
                )
                self.log(f"attempt {attempt}: {evaluation.reason}")
                attempts_detail.append(
                    {
                        "attempt": attempt,
                        "verdict": Verdict.INCONCLUSIVE.value,
                        "exit_code": None,
                        "duration_s": None,
                        "note": evaluation.reason[:300],
                        "phase": "planning",
                    }
                )
                write_attempt_artifact(
                    self.out_dir,
                    attempt,
                    {
                        "attempt": attempt,
                        "phase": "planning",
                        "error": str(exc)[:1000],
                        "raw_text": exc.raw_text[:4000],
                    },
                )
                previous = {
                    "attempt": attempt,
                    "verdict": Verdict.INCONCLUSIVE.value,
                    "reason": evaluation.reason,
                    "script": "",
                    "run_log": "",
                    "guard": [],
                    "criteria": [],
                }
                final_eval = evaluation
                continue

            model_pin = f"{plan.package}=={plan.version}"
            if (plan.package, plan.version) != (self.package, self.version):
                self.notes.append(
                    f"planner proposed {model_pin}; pinned to {self.package}=={self.version} for the sandbox"
                )
                plan.package = self.package
                plan.version = self.version
            last_plan = plan

            guard = validate_script(plan.script)
            install_ok = True
            install_error: str | None = None
            run: RunResult | None = None
            python_path: str | Path | None = None
            run_log_text = ""
            sdir = self.sandbox.attempt_dir(self.issue_key, attempt)

            if guard:
                evaluation = evaluate(plan.criteria, RunResult(), guard_violations=guard)
                self.log(f"attempt {attempt}: static guard rejected script: {guard}")
            else:
                try:
                    python_path = self.sandbox.ensure_env(self.package, self.version)
                except SandboxError as exc:
                    install_ok = False
                    install_error = str(exc)
                    self.log(f"attempt {attempt}: sandbox env error: {exc}")
                if install_ok and python_path is not None:
                    run = self.sandbox.run_script(
                        python_path,
                        sdir,
                        plan.script,
                        self.timeout_s,
                        log_path=self.out_dir / f"attempt-{attempt}.run.log",
                    )
                    run_log_text = format_run_log(
                        run, python=str(python_path), sandbox_dir=str(sdir)
                    )
                    self.log(
                        f"attempt {attempt}: sandbox exit={run.exit_code} "
                        f"timed_out={run.timed_out} duration={run.duration_s}s"
                    )
                evaluation = evaluate(
                    plan.criteria,
                    run or RunResult(),
                    install_ok=install_ok,
                    install_error=install_error,
                    guard_violations=guard,
                    timeout_s=self.timeout_s,
                )
            self.log(
                f"attempt {attempt}: verdict={evaluation.verdict.value} — "
                f"{evaluation.reason[:300]}"
            )
            last_run = run
            last_python = python_path
            final_eval = evaluation
            final_plan = plan
            final_run = run

            attempt_payload = {
                "attempt": attempt,
                "package": self.package,
                "version": self.version,
                "model_pin": model_pin,
                "evaluation": evaluation.model_dump(mode="json"),
                "run": (
                    {
                        "exit_code": run.exit_code,
                        "timed_out": run.timed_out,
                        "duration_s": run.duration_s,
                        "script_sha256": run.script_sha256,
                        "stdout_tail": run.stdout[-4000:],
                        "stderr_tail": run.stderr[-4000:],
                    }
                    if run
                    else None
                ),
                "guard_violations": guard,
                "install_ok": install_ok,
                "install_error": install_error,
                "env_cached": self.sandbox.last_env_cached,
                "sandbox_python": str(python_path) if python_path else "",
                "plan": plan.model_dump(mode="json"),
            }
            write_attempt_artifact(self.out_dir, attempt, attempt_payload)
            attempts_detail.append(
                {
                    "attempt": attempt,
                    "verdict": evaluation.verdict.value,
                    "exit_code": run.exit_code if run else None,
                    "duration_s": run.duration_s if run else None,
                    "note": evaluation.reason[:300],
                    "phase": "sandbox",
                }
            )
            previous = {
                "attempt": attempt,
                "verdict": evaluation.verdict.value,
                "reason": evaluation.reason,
                "script": plan.script,
                "criteria": [c.model_dump() for c in plan.criteria],
                "exit_code": run.exit_code if run else None,
                "timed_out": run.timed_out if run else None,
                "guard": guard,
                "run_log": run_log_text,
            }

            if evaluation.verdict == Verdict.REPRODUCED and run is not None and python_path is not None:
                self._first_exit_code = run.exit_code
                self._first_output_tail = (
                    f"stdout:\n{run.stdout[-1200:]}\nstderr:\n{run.stderr[-1200:]}"
                )
                if self.enable_verifier:
                    determinism = self._determinism_check(plan, attempt, python_path)
                    if determinism.identical is False:
                        evaluation = VerdictEvaluation(
                            verdict=Verdict.INCONCLUSIVE,
                            reason=(
                                "first run matched the criteria but the determinism re-run did not: "
                                f"{determinism.detail}"
                            ),
                        )
                        final_eval = evaluation
                        previous["verdict"] = evaluation.verdict.value
                        previous["reason"] = evaluation.reason
                        attempts_detail[-1]["verdict"] = evaluation.verdict.value
                        attempts_detail[-1]["note"] = evaluation.reason[:300]
                        self.log(
                            f"attempt {attempt}: downgraded to INCONCLUSIVE after non-deterministic re-run"
                        )
                        continue
                break

        report = VerdictReport(
            issue=f"{self.ref.repo}#{self.ref.number}",
            repo=self.ref.repo,
            issue_number=self.ref.number,
            issue_title=str(self.issue.get("title") or ""),
            verdict=final_eval.verdict,
            reason=final_eval.reason,
            attempts=attempts_used,
            max_attempts=self.max_attempts,
            package=self.package,
            version=self.version,
            criteria=final_plan.criteria if final_plan else [],
            criterion_results=final_eval.criterion_results,
            exit_code=final_run.exit_code if final_run else None,
            timed_out=final_run.timed_out if final_run else False,
            run_duration_s=final_run.duration_s if final_run else 0.0,
            script_sha256=final_run.script_sha256 if final_run else "",
            sandbox_python=str(last_python or ""),
            env_cached=bool(self.sandbox.last_env_cached),
            determinism=determinism,
            attempts_detail=attempts_detail,
            model=self.model_meta,
            timing={"total_s": round(time.monotonic() - self._started, 2)},
            degraded=self.degraded,
            notes=self.notes,
            extras=self.extras,
            generated_at=utc_now_iso(),
        )
        if report.verdict == Verdict.REPRODUCED and final_plan is not None:
            if self.use_agents and self.enable_memory:
                self._memory_save(final_plan, report.reason)
            # refresh extras with memory_save record
            report.extras = self.extras
        report.extras["sdk_usage"] = self._sdk_usage_evidence(report)
        report.notes = self.notes
        report.degraded = self.degraded

        write_outputs(self.out_dir, report, self.issue, final_plan, final_run)
        self.log(
            f"done: verdict={report.verdict.value} attempts={report.attempts} "
            f"total={report.timing['total_s']}s out_dir={self.out_dir}"
        )
        return report

    # -------------------------------------------------------------- evidence
    def _sdk_usage_evidence(self, report: VerdictReport) -> list[dict[str, str]]:
        ev = self.extras
        blocks: list[dict[str, str]] = []
        intake = ev.get("intake") or {}
        if intake:
            blocks.append(
                {
                    "block": "Agent + @tool + READ_ONLY scope + forced_tools",
                    "evidence": (
                        "fetch_github_issue (READ_ONLY, idempotent) fetched the issue in the "
                        f"intake turn; tool_calls={intake.get('tool_calls')}, "
                        f"llm_calls={intake.get('llm_calls')}, latency={intake.get('latency_s')}s."
                    ),
                }
            )
        if ev.get("planner_last") or self.planner is not None:
            planner = ev.get("planner_last") or {}
            blocks.append(
                {
                    "block": "Structured output (Pydantic ReproPlan) + sessions",
                    "evidence": (
                        "Planner Agent(output_type=ReproPlan, tools=[]) on issue-scoped "
                        f"session_id={self.session_id}; attempts={report.attempts} reuse the same "
                        f"Agent/session. Last plan: llm_calls={planner.get('llm_calls')}, "
                        f"latency={planner.get('latency_s')}s."
                    ),
                }
            )
        if ev.get("skill"):
            skill = ev["skill"]
            blocks.append(
                {
                    "block": "Skills (ingest -> admit -> skill.get)",
                    "evidence": (
                        "issue-reproduction SKILL.md ingested/admitted with the openminion skill CLI; "
                        f"skill.get tool_calls={skill.get('tool_calls')}, loaded={skill.get('loaded')}."
                    ),
                }
            )
        memory_bits = []
        if ev.get("memory_recall"):
            memory_bits.append(
                f"recall tool_calls={ev['memory_recall'].get('tool_calls')}"
            )
        if ev.get("memory_save"):
            memory_bits.append(
                f"save tool_calls={ev['memory_save'].get('tool_calls')} "
                f"(approval={ev['memory_save'].get('approval')})"
            )
        if memory_bits:
            blocks.append(
                {
                    "block": "Memory (memory.search / memory.write)",
                    "evidence": "Native OpenMinion memory tools: " + "; ".join(memory_bits) + ".",
                }
            )
        if ev.get("verifier"):
            verifier = ev["verifier"]
            blocks.append(
                {
                    "block": "Delegation (bounded subagent) + approval_callback",
                    "evidence": (
                        "determinism-verifier subagent re-ran the script through run_repro_script "
                        f"(WRITE_SAFE, approval-gated); source={verifier.get('second_run_source')}, "
                        f"reply={str(verifier.get('reply_excerpt', ''))[:160]!r}."
                    ),
                }
            )
        if ev.get("publish_gate"):
            blocks.append(
                {
                    "block": "Approval-gated publish_comment (dangerous tool)",
                    "evidence": str(ev["publish_gate"])[:400],
                }
            )
        if ev.get("fallback"):
            blocks.append(
                {
                    "block": "ProviderError handling + fallback agent profile",
                    "evidence": f"fallback triggered: {ev['fallback']}.",
                }
            )
        blocks.append(
            {
                "block": "Streaming/progress callback + diagnostics",
                "evidence": (
                    "Agent.run_stream(on_delta=...) captured PhaseStatus progress events into "
                    "run.log; `openminion doctor --check-turn --json` recorded in the demo manifest."
                ),
            }
        )
        return blocks


# ---------------------------------------------------------------------------
# Publish gate (approval demo / CLI)
# ---------------------------------------------------------------------------


def run_publish_gate(
    workspace: str | Path,
    ref: IssueRef,
    *,
    decision: str = "deny",
    report: VerdictReport | None = None,
    context: str = "",
    out_dir: str | Path | None = None,
    turn_timeout_s: float = 120.0,
) -> dict[str, Any]:
    """Exercise the dangerous publish_comment tool behind an approval callback.

    ``decision='deny'`` refuses in the callback (tool never runs).
    ``decision='allow'`` allows the tool, which still dry-runs unless
    REPROMINION_ALLOW_POST=1 -- so the demo can show both paths without posting.
    """

    from openminion import Agent

    workspace = Path(workspace)
    target_dir = Path(out_dir) if out_dir else workspace / "out" / str(ref.number)
    target_dir.mkdir(parents=True, exist_ok=True)
    publish_tool = make_publish_tool(target_dir)
    gate = ApprovalGate(
        default="allow" if decision == "allow" else "deny",
        log_path=target_dir / f"approval_publish_{decision}.jsonl",
    )
    verdict_line = ""
    if report is not None:
        verdict_line = (
            f"Verdict: {report.verdict.value} on {report.package}=={report.version}. "
            f"Reason: {report.reason}. "
        )
    prompt = (
        f"Call publish_comment for repo={ref.repo!r} issue_number={ref.number} with a "
        "short Markdown comment that reports the reproduction result. "
        f"Use this result: {verdict_line}{context}".strip()
    )
    t0 = time.monotonic()
    with Agent(
        instructions=PUBLISH_INSTRUCTIONS,
        tools=[publish_tool],
        forced_tools=["publish_comment"],
        session_id=f"reprominion-publish-{ref.repo.replace('/', '-')}-{ref.number}-{decision}",
    ) as agent:
        result = agent.run(
            prompt,
            approval_callback=gate,
            timeout_seconds=turn_timeout_s,
        )
    latency = time.monotonic() - t0
    draft = target_dir / "comment.draft.md"
    info = {
        "decision": decision,
        "allowed": decision == "allow",
        "approval_callback_records": gate.records,
        "tool_calls": result.stats.get("tool_calls"),
        "tool_errors": result.stats.get("tool_errors"),
        "llm_calls": result.stats.get("llm_calls"),
        "latency_s": round(latency, 2),
        "reply": result.text[:600],
        "draft_path": str(draft) if draft.exists() else "",
        "draft_excerpt": draft.read_text(encoding="utf-8")[:800] if draft.exists() else "",
        "posted": False,
    }
    (target_dir / f"publish_gate_{decision}.json").write_text(
        json.dumps(info, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return info
