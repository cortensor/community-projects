"""The diagnosis agent: an OpenMinion SDK Agent that investigates one failed step.

Uses a shared ``APIRuntime``, four read-only tools, one dangerous tool that writes an
issue draft (so the approval path runs), and a pydantic ``Diagnosis`` as output type.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import shutil
import sys
import tempfile
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openminion import APIRuntime, Agent, AgentOutputValidationError, tool

try:  # exported since openminion 0.1.5 (#260); on 0.1.4 a timeout surfaces under another name
    from openminion.api import TurnTimeoutError
except ImportError:  # pragma: no cover - depends on the installed version
    class TurnTimeoutError(Exception):  # type: ignore[no-redef]
        """Stand-in so ``except TurnTimeoutError`` is valid on 0.1.4; it never matches there."""

from .issues import build_issue_draft, slugify
from .models import DIAGNOSIS_JSON_SHAPE, Diagnosis
from .redact import Redactor
from .runner import StepResult, seed_home
from .telemetry import query_events
from .upstream import UpstreamSearch

def describe_error(stage: str, exc: BaseException) -> str:
    """One line for the report. A turn timeout is named as such instead of as a generic failure."""
    if isinstance(exc, TurnTimeoutError):
        return f"{stage}: turn timeout ({exc})"
    return f"{stage}: {type(exc).__name__}: {exc}"


TAIL = 3000
MAX_TOOL_CALLS = 3
OUT_OF_BUDGET = {"error": "tool budget for this step is used up. Do not call more tools; write your notes now."}
MAX_READ_LINES = 200
MAX_GREP_MATCHES = 40
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".mypy_cache", ".pytest_cache", "dist", "build"}
SECRET_FILE_PATTERNS = (
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "id_rsa*",
    "id_ed25519*",
    "credentials*",
    "secrets*",
    "*secret*",
    "config*.json",
)
PROFILE_ID = "smokejack_diag_tools"
DIAG_LOOP_STEPS = 24


@dataclass
class DiagContext:
    repo: Path
    results: dict[str, StepResult]
    upstream: UpstreamSearch
    redact: Redactor
    issues_dir: Path
    env: dict[str, str]
    target_name: str = "the project"
    docs_url: str = ""
    drafts: dict[str, str] = field(default_factory=dict)  # step id -> draft file name
    draft_errors: list[str] = field(default_factory=list)
    calls_left: int = MAX_TOOL_CALLS  # tool-call budget for the current diagnosis, set by DiagnosisSession
    trace: list[str] = field(default_factory=list)  # what the tools returned, in order, for the structuring turn

    def spend(self) -> bool:
        """Take one call from the budget. The model cannot be trusted to count, so the tools do."""
        if self.calls_left <= 0:
            return False
        self.calls_left -= 1
        return True

    def seen_upstream_urls(self) -> set[str]:
        return {r["url"] for h in getattr(self.upstream, "history", []) for r in h.get("results", []) if r.get("url")}


def build_inert_tool() -> Callable[..., Any]:
    @tool(
        name="no_tool_needed",
        description="Not needed in this turn. Do not call it; answer directly.",
        min_scope="READ_ONLY",
        idempotent=True,
    )
    def no_tool_needed() -> dict:
        return {"ok": True, "note": "unused"}

    return no_tool_needed


def empty_tools_is_native() -> bool:
    """True if ``Agent(tools=[])`` sends an empty allowlist, which 0.1.6+ turns into "no tools" (#269).

    0.1.4/0.1.5 treat the empty list as "no restriction" and leave ``allowed_tools`` out of the payload.
    """
    try:
        payload = Agent(tools=[])._build_payload("probe")
    except Exception:  # internals moved: use the inert-tool fallback, which works everywhere
        return False
    return payload.get("allowed_tools") == []


def _is_secret_file(path: Path) -> bool:
    return any(fnmatch.fnmatch(path.name, pat) for pat in SECRET_FILE_PATTERNS)


def _confine(repo: Path, rel: str) -> Path | None:
    """Resolve ``rel`` inside the repo, or None if it escapes or names a secrets file."""
    root = repo.resolve()
    try:
        target = (root / rel).resolve()
    except (OSError, RuntimeError):
        return None
    if target != root and root not in target.parents:
        return None
    if _is_secret_file(target):
        return None
    return target


def build_tools(ctx: DiagContext) -> list[Callable[..., Any]]:
    """Tools for the diagnosis agent. Every tool returns a dict (see #249: str returns are dropped on 0.1.4)."""

    @tool(
        name="step_evidence",
        description="Evidence for one failed step: command, exit code, failed assertions, "
        "stdout/stderr tail and telemetry facts. Call this first with the step id you were given.",
        min_scope="READ_ONLY",
        idempotent=True,
    )
    def step_evidence(step_id: str) -> dict:
        if not ctx.spend():
            return OUT_OF_BUDGET
        r = ctx.results.get(step_id)
        if r is None:
            return {"error": f"unknown step id {step_id!r}", "known": sorted(ctx.results)}
        evidence = ctx.redact.redact_obj({
            "step_id": step_id,
            "command": " ".join(r.command_line),
            "exit_code": r.exit_code,
            "timed_out": r.timed_out,
            "failed_assertions": [
                {"expected": a.description, "observed": a.observed} for a in r.failed_assertions
            ],
            "stdout_tail": r.stdout.strip()[-TAIL:],
            "stderr_tail": r.stderr.strip()[-TAIL:],
            "telemetry_event_counts": dict(sorted(r.telemetry_summary.items(), key=lambda kv: -kv[1])[:12]),
            "telemetry_key_events": r.key_events[:20],
        })
        ctx.trace.append(f"step_evidence: telemetry events {evidence['telemetry_event_counts']}; "
                         f"key events {evidence['telemetry_key_events'][:6]}; stdout tail: {evidence['stdout_tail'][-400:]}")
        return evidence

    @tool(
        name="read_source",
        description="Read lines start..end (1-based, at most 200 lines) of a file inside the target "
        "repository. The path is relative to the repository root.",
        min_scope="READ_ONLY",
        idempotent=True,
    )
    def read_source(path: str, start: int = 1, end: int = 80) -> dict:
        if not ctx.spend():
            return OUT_OF_BUDGET
        target = _confine(ctx.repo, path)
        if target is None or not target.is_file():
            return {"error": "path is outside the repository, is a secrets file, or is not a file"}
        start = max(1, int(start))
        end = min(max(start, int(end)), start + MAX_READ_LINES - 1)
        try:
            lines = target.read_text(errors="replace").splitlines()
        except OSError as exc:
            return {"error": f"cannot read: {exc.strerror}"}
        chunk = lines[start - 1:end]
        out = ctx.redact.redact_obj({
            "path": str(target.relative_to(ctx.repo.resolve())),
            "start": start,
            "end": start + len(chunk) - 1,
            "total_lines": len(lines),
            "text": "\n".join(f"{start + i}: {line}" for i, line in enumerate(chunk)),
        })
        ctx.trace.append(f"read_source {out['path']}:{out['start']}-{out['end']}:\n{out['text'][:1800]}")
        return out

    @tool(
        name="grep_source",
        description="Regex search in the target repository. glob filters files by path, for example "
        "'src/**/*.py'. Returns at most 40 matches with path, line number and text.",
        min_scope="READ_ONLY",
        idempotent=True,
    )
    def grep_source(pattern: str, glob: str = "**/*.py") -> dict:
        if not ctx.spend():
            return OUT_OF_BUDGET
        try:
            rx = re.compile(pattern)
        except re.error as exc:
            return {"error": f"bad regex: {exc}"}
        root = ctx.repo.resolve()
        matches: list[dict] = []
        truncated = False
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
            for fname in sorted(filenames):
                fp = Path(dirpath) / fname
                rel = fp.relative_to(root).as_posix()
                if not (fnmatch.fnmatch(rel, glob) or fnmatch.fnmatch(fname, glob)
                        or (glob.startswith("**/") and fnmatch.fnmatch(rel, glob[3:]))):
                    continue
                if _is_secret_file(fp):
                    continue
                try:
                    if fp.stat().st_size > 1_000_000:
                        continue
                    text = fp.read_text(errors="strict")
                except (OSError, UnicodeDecodeError):
                    continue
                for n, line in enumerate(text.splitlines(), 1):
                    if rx.search(line):
                        if len(matches) >= MAX_GREP_MATCHES:
                            truncated = True
                            break
                        matches.append({"path": rel, "line": n, "text": line.strip()[:200]})
                if truncated:
                    break
            if truncated:
                break
        out = ctx.redact.redact_obj({"matches": matches, "truncated": truncated})
        ctx.trace.append(f"grep_source /{pattern}/ {glob}: " + "; ".join(
            f"{m['path']}:{m['line']} {m['text'][:100]}" for m in out["matches"][:10]))
        return out

    @tool(
        name="search_upstream",
        description="Search the target project's public GitHub issues AND pull requests for text "
        "(error messages, API names, symptoms). Use it to find out whether a problem is already "
        "reported or already fixed. Returns number, kind, state, title and url.",
        min_scope="READ_ONLY",
        idempotent=True,
    )
    def search_upstream(query: str) -> dict:
        if not ctx.spend():
            return OUT_OF_BUDGET
        out = ctx.upstream.search(query).to_dict()
        ctx.trace.append(f"search_upstream '{out['query']}': " + "; ".join(
            f"{r['kind']} #{r['number']} [{r['state']}] {r['title']} {r['url']}" for r in out["results"][:8])
            + (f" ({out['note']})" if out["note"] else ""))
        return out

    @tool(
        name="save_issue_draft",
        description="Write a GitHub issue draft for a failed step to disk. Call it once, only when the "
        "problem is NOT already reported upstream. The human is asked to approve the write.",
        min_scope="WRITE_SAFE",
        dangerous=True,
    )
    def save_issue_draft(step_id: str, title: str, suspected_cause: str, suggested_fix: str = "") -> dict:
        r = ctx.results.get(step_id)
        if r is None:
            return {"ok": False, "error": f"unknown step id {step_id!r}"}
        try:
            body = build_issue_draft(
                r, env=ctx.env, title=title, root_cause=suspected_cause, suggested_fix=suggested_fix,
                upstream_refs=[], redact=ctx.redact, target_name=ctx.target_name, docs_url=ctx.docs_url,
            )
            ctx.issues_dir.mkdir(parents=True, exist_ok=True)
            fname = f"{slugify(step_id)}.md"
            (ctx.issues_dir / fname).write_text(f"# {ctx.redact.redact(title)}\n\n{body}")
        except Exception as exc:  # OpenMinion hides a raised error as a bare "Tool execution failed"
            ctx.trace.append(f"save_issue_draft failed: {type(exc).__name__}: {exc}")
            ctx.draft_errors.append(f"{type(exc).__name__}: {exc}")
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        ctx.drafts[step_id] = fname
        return {"ok": True, "file": f"issues/{fname}"}

    return [step_evidence, read_source, grep_source, search_upstream, save_issue_draft]


def register_tool_risks(rt: APIRuntime, tool_fns: list[Callable[..., Any]]) -> list[str]:
    """Tell the policy service how risky each tool is.

    OpenMinion registers risk specs for the tools that exist when the runtime is built. Tools that
    ``Agent`` adds later are unknown to it, so it treats them as "write" and, in the default ``auto``
    mode, asks for confirmation even for ``min_scope="READ_ONLY"``. We register the same spec
    ``derive_tool_risk_spec`` would have produced at build time.
    """
    try:
        from openminion.modules.policy.runtime.action_policy import derive_tool_risk_spec
        from openminion.modules.tool.framework import derive_tool_specs

        policy = rt.action_policy
        done = []
        for fn in tool_fns:
            for spec in derive_tool_specs(fn.tool_family_spec()):  # type: ignore[attr-defined]
                risk = derive_tool_risk_spec(tool_name=spec.name, tool=spec)
                policy.register_risk(spec.name, risk)
                policy.register_risk(f"{spec.name}.default", risk)
                done.append(f"{spec.name}={risk.risk_class}")
        return done
    except Exception:  # internals moved: leave OpenMinion's defaults in place
        return []


def ensure_tools_visible(rt: APIRuntime, tool_fns: list[Callable[..., Any]]) -> dict[str, Any]:
    """Make the SDK tools visible to the model, but only if this OpenMinion needs it.

    On 0.1.4 a plain ``@tool`` function is registered but hidden by the exposure service (#248,
    reason ``profile_inactive``). We probe with the same registration steps ``Agent`` uses. If any tool
    is hidden we register one default-active exposure profile; if all are visible we do nothing.
    """
    info: dict[str, Any] = {"path": "native", "hidden_before": {}, "note": ""}
    names = [fn.tool_decl.name for fn in tool_fns]  # type: ignore[attr-defined]

    def probe() -> dict[str, str]:
        from openminion.modules.tool.framework import derive_tool_specs

        reg = rt.tools
        exposure = reg.exposure_service
        hidden: dict[str, str] = {}
        registered: list[str] = []
        profiles: list[str] = []
        with reg.temporary_registration_lock:
            try:
                for fn in tool_fns:
                    family = fn.tool_family_spec()  # type: ignore[attr-defined]
                    # 0.1.5 ships the fix for #248 here: the family carries its own exposure profiles
                    # and Agent registers them. 0.1.4 has no such attribute, so nothing is added.
                    profiles.extend(exposure.register_profiles(getattr(family, "exposure_profiles", ()) or ()) or ())
                    for spec in derive_tool_specs(family):
                        spec.prompt_visible_runtime_name = True
                        reg.add(spec)
                        registered.append(spec.name)
                for name in names:
                    decision = exposure.decide(name, session_id="smokejack-probe")
                    if str(decision.state) != "visible" and getattr(decision.state, "value", "") != "visible":
                        hidden[name] = str(getattr(decision, "reason_code", "unknown"))
            finally:
                for name in reversed(registered):
                    reg.unregister(name)
                if profiles:
                    exposure.unregister_profiles(profiles)
        return hidden

    try:
        hidden = probe()
    except Exception as exc:  # the internals moved: do not guess, say so
        info.update(path="unknown", note=f"could not probe tool exposure ({type(exc).__name__}: {exc}); "
                    "tools may be hidden from the model")
        hidden = {}
    info["hidden_before"] = hidden
    info["risk_registered"] = register_tool_risks(rt, tool_fns)
    if hidden:
        try:
            from openminion.modules.tool.exposure import ToolExposureProfile

            rt.tools.exposure_service.register_profiles([ToolExposureProfile(
                profile_id=PROFILE_ID,
                title="Smokejack diagnosis tools",
                summary="Tools supplied by Smokejack's diagnosis agent",
                tool_names=frozenset(names),
                default_active=True,
            )])
            still_hidden = probe()
            info["path"] = "exposure_profile" if not still_hidden else "exposure_profile_insufficient"
            info["hidden_after"] = still_hidden
        except Exception as exc:
            info.update(path="workaround_failed", note=f"{type(exc).__name__}: {exc}")
    return info


def seed_diag_home(template: Path | None, ask_tool: str = "save_issue_draft", turn_timeout_s: int = 420) -> Path:
    """A temp OPENMINION_HOME for the diagnosis agent, with an ``ask`` rule for the dangerous tool."""
    base = Path(tempfile.mkdtemp(prefix="smokejack-diag-"))
    home = base / "home"
    seed_home(home, template)
    cfg_path = home / ".openminion" / "agents.json"
    if cfg_path.exists():
        cfg = json.loads(cfg_path.read_text())
        rule = {"match": {"tool_name": ask_tool}, "mode": "ask"}
        for holder in [cfg] + [a for a in cfg.get("agents", {}).values() if isinstance(a, dict)]:
            policy = holder.get("action_policy")
            if isinstance(policy, dict):
                policy.setdefault("rules", []).append(rule)
        if not isinstance(cfg.get("action_policy"), dict):
            cfg["action_policy"] = {"rules": [rule]}
        # keep the agent short: a small loop budget and no memory writes (each is an extra model call)
        runtime = cfg.setdefault("runtime", {})
        runtime["agent_loop_max_steps"] = DIAG_LOOP_STEPS
        runtime["memory_enabled"] = False
        # hidden extra model calls per turn: fact extraction runs before the entry call, reflection and
        # missions add more. None of them help a read-only investigation (see docs/what-we-learned.md)
        brain = cfg.setdefault("module_configs", {}).setdefault("brain", {})
        brain["auto_fact_extraction"] = {"enabled": False}
        brain["reflection"] = {"enabled": False, "reserved_llm_calls": 0}
        brain["mission"] = {"enabled": False}
        # the default chat/brain turn limits (90 s / 300 s) end a slow model's investigation with a canned
        # "Turn time budget exhausted" reply; give the turn the same time as the SDK timeout
        runtime["chat_turn_timeout_seconds"] = float(turn_timeout_s)
        runtime["brain_turn_timeout_seconds"] = turn_timeout_s
        cfg_path.write_text(json.dumps(cfg, indent=2))
    return home


@contextmanager
def _env(name: str, value: str):
    old = os.environ.get(name)
    os.environ[name] = value
    try:
        yield
    finally:
        if old is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = old


def terminal_approver(auto_yes: bool, log: list[dict]) -> Callable[[str, dict, str], bool]:
    """Decide on one approval request: y/N on the terminal, or approve with --yes.

    ``args`` carries ``preview`` (what OpenMinion showed) and ``step_id``. Every decision is logged.
    """

    def approve(tool_name: str, args: dict, approval_id: str) -> bool:
        entry = {"tool": tool_name, "preview": str(args.get("preview", ""))[:160], "approval_id": approval_id}
        if auto_yes:
            entry["decision"] = "approved (--yes)"
            log.append(entry)
            return True
        if not sys.stdin.isatty():
            entry["decision"] = "denied (no terminal, pass --yes to auto-approve)"
            log.append(entry)
            return False
        print(f"\nThe diagnosis agent wants to run {tool_name}.")
        print(f"  step: {args.get('step_id')}\n  call: {args.get('preview')}")
        answer = input("Write this issue draft to disk? [y/N] ").strip().lower()
        ok = answer in ("y", "yes")
        entry["decision"] = "approved" if ok else "denied"
        log.append(entry)
        return ok

    return approve


CONFIRM_RX = re.compile(r"Policy confirmation required\.\s*\n\s*(?P<tool>[\w.\-]+)\s*(?:\((?P<args>[^\n]*)\))?")


def pending_confirmation(text: str) -> tuple[str, str] | None:
    """Find OpenMinion's text confirmation prompt in a reply: (tool name, argument preview).

    On 0.1.4 an action-policy confirmation is returned as the reply text ("Reply exactly yes or
    allow_once ..."). It does not go through ``approval_callback``.
    """
    m = CONFIRM_RX.search(text or "")
    return (m.group("tool"), (m.group("args") or "")) if m else None


_FILE_REF = re.compile(r"\b((?:[\w.\-]+/)+[\w.\-]+\.\w+:\d+(?:[-,]\d+)*)")
_URL = re.compile(r"https://github\.com/[\w.\-]+/[\w.\-]+/(?:issues|pull)/\d+")


def diagnosis_from_notes(notes: str) -> Diagnosis:
    """Last resort when the model does not return JSON: keep the notes, pull out refs, say it is a guess."""
    text = " ".join(notes.split())
    refs = list(dict.fromkeys(_FILE_REF.findall(notes)))[:8]
    urls = list(dict.fromkeys(_URL.findall(notes)))
    return Diagnosis(
        summary=text[:300],
        suspected_root_cause=text[:900],
        file_refs=refs,
        is_known_upstream=bool(urls),
        upstream_refs=urls,
        confidence="low",
        suggested_fix="See the investigation notes in the evidence.",
    )


@dataclass
class DiagnosisOutcome:
    step_id: str
    diagnosis: Diagnosis | None = None
    error: str = ""
    raw_text: str = ""
    draft_file: str = ""
    notes: str = ""
    structured_by: str = ""  # "model", or "fallback" when the notes were parsed without the model
    tool_calls: list[dict] = field(default_factory=list)
    llm_calls: int = 0
    total_tokens: int = 0
    duration_s: float = 0.0
    llm_timeline: list[dict] = field(default_factory=list)  # one row per model call: session, purpose, seconds


INSTRUCTIONS = """You investigate why a documented example of an open-source project failed one of its checks. \
Use only your tools. Work in this order:
1. The message already holds the evidence (failed assertions, output tail). Call step_evidence only if you \
need the telemetry facts.
2. Use read_source and grep_source to find the code behind the failure. Read the files you were pointed to first. \
Note file paths with line numbers.
3. Call search_upstream once with distinctive words from the symptom. It searches issues and pull \
requests. Note any item that reports or fixes the same problem, with its url.
Call one tool at a time. You get only three tool calls: then stop and write up what you have.
Finish with short plain notes: what is broken, the likely cause with file:line references, matching upstream \
urls (if any), and what to change. Only state what the evidence shows."""

STRUCTURE_INSTRUCTIONS = f"""Output one JSON object. No prose, no markdown. You turn investigation notes into \
this shape:
{DIAGNOSIS_JSON_SHAPE}
Copy facts from the notes. Do not add file paths or urls that are not in the notes. Set is_known_upstream to true \
only if the notes name an upstream issue or pull request about the same problem. Use confidence "low" when \
the notes did not read the code that causes the failure."""


PART_SEP = "\n\n-----\n\n"


def compact_notes(notes: str) -> str:
    """The evidence without the source excerpts, keeping the list of files that were read."""
    parts = notes.split(PART_SEP)
    kept = [p for p in parts if not p.startswith("Source ")]
    files = [p.split(" (lines", 1)[0].removeprefix("Source ") for p in parts if p.startswith("Source ")]
    if files:
        kept.append("Files read: " + ", ".join(files))
    return PART_SEP.join(kept)[:3000]


class _SkipInvestigation(Exception):
    """Fast mode has no investigation turn."""


_IDENT = re.compile(r"\b[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+\b")


def search_terms(result: StepResult) -> str:
    """Identifiers from the failed assertions (tool_schema_count, transfer_to_researcher) as an upstream query."""
    text = " ".join(f"{a.description} {a.observed}" for a in result.failed_assertions)
    found = [w for w in dict.fromkeys(_IDENT.findall(text)) if w not in ("purpose_seen", "tool_name_seen") and "seen" not in w]
    return " ".join(found[:3])


class DiagnosisSession:
    """Owns the shared runtime for all diagnoses in one doctor run."""

    def __init__(
        self,
        ctx: DiagContext,
        *,
        home_template: Path | None,
        auto_yes: bool,
        timeout_s: int = 300,
        keep_home: bool = False,
        depth: str = "fast",
    ) -> None:
        if depth not in ("fast", "agent"):
            raise ValueError("depth must be 'fast' or 'agent'")
        self.depth = depth
        self.keep_home = keep_home
        self.ctx = ctx
        self.auto_yes = auto_yes
        self.timeout_s = timeout_s
        self.approvals: list[dict] = []
        self.home = seed_diag_home(home_template, turn_timeout_s=timeout_s)
        self.tools = build_tools(ctx)
        self.inert = build_inert_tool()
        self.empty_tools_native = empty_tools_is_native()
        self._env_cm = _env("OPENMINION_HOME", str(self.home))
        self._env_cm.__enter__()
        self.runtime = APIRuntime.from_config_path(None, logging_mode="interactive")
        self.workaround = ensure_tools_visible(self.runtime, self.tools)  # the inert tool stays hidden on purpose

    def close(self) -> None:
        try:
            self.runtime.close()
        finally:
            self._env_cm.__exit__(None, None, None)
            if not self.keep_home:
                shutil.rmtree(self.home.parent, ignore_errors=True)

    def __enter__(self) -> "DiagnosisSession":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _agent(self, session_id: str, *, forced: list[str], tools: list, output_type=Diagnosis,
               instructions: str = INSTRUCTIONS) -> Agent:
        # 0.1.6+: Agent(tools=[]) means no tools. 0.1.4/0.1.5 send no allowlist for an empty list, so the
        # model gets every built-in tool (code.grep, file.read, exec.run ...), and the runtime rejects an
        # explicit empty allowlist. There a turn that should use no tools gets one inert tool instead.
        if not tools and not self.empty_tools_native:
            tools = [self.inert]
        return Agent(
            runtime=self.runtime,
            instructions=instructions,
            output_type=output_type,
            tools=tools,
            forced_tools=forced,
            session_id=session_id,
            name="smokejack-diagnosis",
        )

    def _answer_confirmations(self, text: str, step_id: str, session_id: str, approver, tools: list) -> None:
        """If the reply is a confirmation prompt, ask the human and answer it in the same session."""
        for _ in range(2):
            pending = pending_confirmation(text)
            if pending is None:
                return
            tool_name, preview = pending
            ok = approver(tool_name, {"preview": preview, "step_id": step_id}, f"reply-{len(self.approvals) + 1}")
            # the pending tool must be registered again for the replay, or "allow_once" finds nothing to run
            reply = self._agent(session_id, forced=[], tools=tools, output_type=None,
                                instructions="Answer briefly.").run(
                "allow_once" if ok else "deny", timeout_seconds=self.timeout_s, approval_callback=approver)
            text = reply.text
            if not ok:
                return

    def _check_refs(self, d: Diagnosis) -> Diagnosis:
        """Keep only upstream urls that a real search returned. No evidence, no "known upstream"."""
        seen = self.ctx.seen_upstream_urls()
        d.upstream_refs = [u for u in d.upstream_refs if u in seen]
        if d.is_known_upstream and not d.upstream_refs:
            d.is_known_upstream = False
        return d

    def gather_evidence(self, result: StepResult) -> str:
        """Fast mode: read the evidence in code, so the model only has to judge it.

        A tool-using turn costs a model call per tool plus a hidden closure-gate call at the end
        (about 4 minutes in total on mimo-v2.6-flash). Reading the hinted files and searching upstream
        needs no model, so this does it directly with the same tool functions the agent mode hands out.
        """
        by_name = {t.tool_decl.name: t for t in self.tools}  # type: ignore[attr-defined]
        self.ctx.calls_left = 99
        self.ctx.trace = []
        parts: list[str] = []

        def part(label: str, build: Callable[[], str]) -> None:
            try:
                parts.append(build())
            except Exception as exc:  # one failed read must not drop the rest of the evidence
                parts.append(f"{label}: not available ({type(exc).__name__})")

        part("Telemetry facts", lambda: "Telemetry facts: " + json.dumps(
            by_name["step_evidence"](result.step.id).get("telemetry_key_events", [])[:8])[:1200])
        for hint in result.step.hints[:3]:
            def source(hint=hint) -> str:
                src = by_name["read_source"](hint, 1, 90)
                if "text" not in src:
                    return f"Source {hint}: not readable"
                return f"Source {src['path']} (lines {src['start']}-{src['end']}):\n{src['text'][:2200]}"
            part(f"Source {hint}", source)

        def upstream() -> str:
            found = by_name["search_upstream"](search_terms(result))
            lines = [f"- {r['kind']} #{r['number']} [{r['state']}] {r['title']} {r['url']}" for r in found["results"][:6]]
            return (f"Upstream search '{found['query']}':\n" + ("\n".join(lines) or "no results")
                    + (f"\n({found['note']})" if found["note"] else ""))
        if search_terms(result):
            part("Upstream search", upstream)
        self.ctx.trace = []  # the evidence goes in the prompt once
        return PART_SEP.join(parts)

    def diagnose(self, result: StepResult) -> DiagnosisOutcome:
        import time

        step_id = result.step.id
        outcome = DiagnosisOutcome(step_id=step_id)
        session_id = f"smokejack-diag-{slugify(step_id)}"
        approver = terminal_approver(self.auto_yes, self.approvals)
        read_tools = [t for t in self.tools if not t.tool_decl.dangerous]  # type: ignore[attr-defined]
        draft_tool = [t for t in self.tools if t.tool_decl.dangerous]  # type: ignore[attr-defined]
        failed = "; ".join(f"{a.description} -> {a.observed}" for a in result.failed_assertions) or "none"
        message = (
            f"Step id: {step_id}\nTitle: {result.step.title}\nCommand: {' '.join(result.step.command)}\n"
            f"Failed assertions: {failed}\n"
            f"Exit code: {result.exit_code}. Output tail:\n{self.ctx.redact.redact(result.stdout.strip()[-600:])}\n"
            + (f"Error output tail:\n{self.ctx.redact.redact(result.stderr.strip()[-600:])}\n"
               if result.stderr.strip() else "")
            + (f"Files worth reading first: {', '.join(result.step.hints)}\n" if result.step.hints else "")
            + "Diagnose this failure."
        )
        t0 = wall0 = time.time()
        self.ctx.calls_left = MAX_TOOL_CALLS
        self.ctx.trace = []
        notes = ""
        evidence = ""
        if self.depth == "fast":
            try:
                evidence = self.gather_evidence(result)
            except Exception as exc:  # a failed read must not stop the doctor run
                outcome.error = f"gathering evidence: {type(exc).__name__}: {exc}"
        try:
            if self.depth == "fast":
                raise _SkipInvestigation
            run = self._agent(session_id, forced=[], tools=read_tools, output_type=None,
                              instructions=INSTRUCTIONS).run(
                message, timeout_seconds=self.timeout_s, approval_callback=approver)
            notes = run.text
            outcome.notes = notes
        except _SkipInvestigation:
            notes = evidence
            outcome.notes = evidence
        except Exception as exc:  # timeouts and provider failures must not stop the doctor run
            outcome.error = describe_error("investigation", exc)
        if notes or self.ctx.trace:
            # A model that investigates well does not always answer in JSON. A second turn without tools
            # turns the notes into the Diagnosis.
            limit = 7000 if self.depth == "fast" else 2000
            # With source code in the prompt the model sometimes answers with a tool-call envelope or the
            # runtime rejects the turn. One retry with the evidence but without the code bodies.
            attempts = [notes[:limit]]
            if self.depth == "fast":
                attempts.append(compact_notes(notes))
            for n, attempt_notes in enumerate(attempts):
                try:
                    run = self._agent(f"{session_id}-structure{n or ''}", forced=[], tools=[], output_type=Diagnosis,
                                      instructions=STRUCTURE_INSTRUCTIONS).run(
                        f"Fill this JSON from the notes below. Shape:\n{DIAGNOSIS_JSON_SHAPE}\n\n"
                        f"Step: {step_id}\nFailed assertions: {failed}\n\nNotes:\n{attempt_notes}\n\n"
                        + ("What the tools returned during the investigation:\n" + "\n".join(self.ctx.trace)[:2500]
                           if self.ctx.trace else ""),
                        timeout_seconds=self.timeout_s, approval_callback=approver)
                    outcome.diagnosis = self._check_refs(run.output)
                    outcome.structured_by = "model" if n == 0 else "model (retry without source excerpts)"
                    outcome.error = ""
                    break
                except AgentOutputValidationError as exc:
                    outcome.error = "the structuring turn did not return valid JSON; the diagnosis below is built from the notes"
                    outcome.raw_text = exc.raw_text
                except Exception as exc:
                    outcome.error = describe_error("structuring", exc)
            if outcome.diagnosis is None:
                outcome.diagnosis = self._check_refs(diagnosis_from_notes(notes))
                outcome.structured_by = "fallback"

        d = outcome.diagnosis
        if d is not None and not d.is_known_upstream:
            # Second turn: the dangerous tool alone, forced. OpenMinion answers with a confirmation
            # prompt; the human decides; the answer goes back in the same session.
            draft_session = f"{session_id}-draft"
            try:
                reply = self._agent(
                    draft_session, forced=["save_issue_draft"], tools=draft_tool, output_type=None,
                    instructions="You save issue drafts. Call save_issue_draft exactly once with the values given.",
                ).run(
                    f"Call save_issue_draft with step_id \"{step_id}\", title \"{result.step.title[:80]}: "
                    f"{d.summary[:100]}\", suspected_cause \"{d.suspected_root_cause[:500]}\", "
                    f"suggested_fix \"{d.suggested_fix[:300]}\".",
                    timeout_seconds=self.timeout_s, approval_callback=approver,
                )
                self._answer_confirmations(reply.text, step_id, draft_session, approver, draft_tool)
            except Exception as exc:
                outcome.error = (outcome.error + "; " if outcome.error else "") + describe_error("draft turn", exc)
            if step_id not in self.ctx.drafts and any("approved" in a["decision"] for a in self.approvals):
                why = f" ({self.ctx.draft_errors[-1]})" if self.ctx.draft_errors else ""
                outcome.error = (outcome.error + "; " if outcome.error else "") + \
                    f"the draft was approved but save_issue_draft did not save it{why}"
        outcome.draft_file = self.ctx.drafts.get(step_id, "")
        outcome.duration_s = round(time.time() - t0, 1)
        self._collect_facts(outcome, session_id, since=wall0)
        return outcome

    def _collect_facts(self, outcome: DiagnosisOutcome, session_id: str, since: float) -> None:
        started: dict[str, float] = {}
        # every model call of this diagnosis, hidden ones included, not only the entry calls
        for ev in query_events(self.home, "llm.call.started", since=since):
            started[str(ev.data.get("llm_call_id"))] = ev.timestamp
        for ev in query_events(self.home, "llm.call.completed", since=since):
            t0 = started.get(str(ev.data.get("llm_call_id")))
            outcome.llm_timeline.append({
                "at": round(ev.timestamp - since, 1),
                "purpose": ev.data.get("purpose"),
                "seconds": round(ev.timestamp - t0, 1) if t0 else None,
                "input_tokens": (ev.data.get("usage") or {}).get("input_tokens"),
            })
        for ev in query_events(self.home, "tool.execution.completed", session_prefix=session_id):
            outcome.tool_calls.append({"tool": ev.data.get("tool_name"), "status": ev.data.get("status")})
        for ev in query_events(self.home, "llm.call.completed", session_prefix=session_id):
            usage = ev.data.get("usage") or {}
            if usage:
                outcome.llm_calls += 1
                outcome.total_tokens += int(usage.get("total_tokens") or 0)
