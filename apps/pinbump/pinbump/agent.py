"""OpenMinion side of PinBump: triage, skeptic review, and the approved pin write."""

from __future__ import annotations

import hashlib
import re
import time
from dataclasses import dataclass, field
from typing import Callable, Literal

from pydantic import BaseModel, Field

from openminion import Agent, subagent, tool

from openminion import AgentOutputValidationError, ProviderError, TurnTimeoutError

from .releases import Candidate
from .scan import Pin, ProjectScan

Severity = Literal["breaking", "behavior", "none"]


class Verdict(BaseModel):
    """What one changelog entry means for this project."""

    severity: Severity = Field(description="breaking = code or config must change; behavior = runs but acts differently; none = no effect")
    affected: list[str] = Field(default_factory=list, description="path:line usage sites that are affected")
    action: str = Field(default="", description="one concrete step the maintainer should take, or empty")
    reason: str = Field(description="one or two sentences citing the changelog wording and the usage")


class Review(BaseModel):
    confirmed: bool = Field(description="true only if the usage really breaks under the new version")
    reason: str


@dataclass
class Finding:
    candidate: Candidate
    verdict: Verdict | None
    reviewed: Review | None = None
    error: str | None = None
    session_id: str = ""
    seconds: float = 0.0
    tool_calls: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)  # one reason code per failed attempt
    notes: str = ""  # the analyst's investigation text, kept for the report
    typed_by: str = ""  # "parsed" (closing lines) or "formatter" (output_type agent)

    @property
    def severity(self) -> str:
        if self.error:
            return "unclassified"
        assert self.verdict is not None
        if self.verdict.severity == "breaking" and self.reviewed and not self.reviewed.confirmed:
            return "behavior"
        return self.verdict.severity


ANALYST = """You are PinBump, an upgrade analyst for Python projects that depend on OpenMinion.
You investigate ONE changelog entry per request.
- First call get_entry with the entry number to read the entry and the project's usage sites.
- Then use find_usages and read_lines to look at the real code. Do not guess file contents.
- Decide: "breaking" (code or config must change or it fails), "behavior" (keeps running but
  output, defaults, errors or timing change in a way the maintainer should know), or "none"
  (no effect, for example a name collision such as a local variable called `tool`).
End with four lines:
SEVERITY: breaking|behavior|none
AFFECTED: path:line, path:line (only sites you saw in tool output)
ACTION: one concrete step, or "none"
REASON: one or two sentences citing the entry wording and the code."""

SKEPTIC = """You double-check upgrade warnings. You receive a changelog entry, an analyst's claim that it BREAKS a project,
and the cited code lines. Confirm only if the code, as written, would fail or need a change under the new version.
Return one JSON object with keys confirmed (boolean) and reason (string), and nothing else."""

FORMATTER = """Convert upgrade-analysis notes into JSON. Copy the analyst's conclusion; do not re-judge it.
Return one JSON object with keys severity ("breaking", "behavior" or "none"), affected (list of "path:line"),
action (string, empty if none) and reason (string), and nothing else."""

WRITER = """You update dependency pins. Call write_pin exactly once with the path, line, old_version and new_version you are given.
Then reply with one short sentence."""


FAILURE_MARKERS = {
    "could not safely update the task conditions": "task_update_rejected",
    "closure judgment unavailable": "closure_judge_unavailable",
    "policy confirmation": "policy_confirmation_prompt",
}


def failure_code(raw: str) -> str:
    """Name the runtime fallback that replaced the model's answer, if we know it."""

    low = raw.lower()
    for marker, code in FAILURE_MARKERS.items():
        if marker in low:
            return code
    return "schema_mismatch"


def make_read_tools(scan: ProjectScan, log: list[str]):
    root = scan.root

    @tool(min_scope="READ_ONLY", idempotent=True)
    def find_usages(symbol: str) -> str:
        """List project lines (path:line: code) where an OpenMinion name or CLI command is used."""

        log.append(f"find_usages({symbol})")
        needle = symbol.lower().removeprefix("openminion.")
        rows = [
            f"{u.path}:{u.line}: {u.text}"
            for u in scan.usages
            if needle in u.symbol.lower() or needle in u.text.lower()
        ]
        return "\n".join(rows[:25]) or f"no usages of {symbol!r}"

    @tool(min_scope="READ_ONLY", idempotent=True)
    def read_lines(path: str, start: int, end: int) -> str:
        """Read numbered lines start..end (max 60 lines) from a project file."""

        log.append(f"read_lines({path},{start},{end})")
        target = (root / path).resolve()
        if root not in target.parents or not target.is_file():
            return f"refused: {path} is not a file inside the project"
        lines = target.read_text(errors="replace").splitlines()
        start = max(1, int(start))
        end = min(len(lines), int(end), start + 59)
        return "\n".join(f"{n}: {lines[n - 1]}" for n in range(start, end + 1))

    return find_usages, read_lines


def _session_base(scan: ProjectScan, old: str, new: str) -> str:
    digest = hashlib.sha1(str(scan.root).encode()).hexdigest()[:8]
    return f"pinbump-{digest}-{old}-{new}"


def _sites(candidate: Candidate, scan: ProjectScan) -> list[str]:
    return [
        f"{u.path}:{u.line}: {u.text}"
        for u in scan.usages
        if any(m.lower() in u.symbol.lower() or m.lower() in u.text.lower() for m in candidate.matched)
    ]


def _alias(i: int) -> str:
    # Model-facing ids carry no date: a date in the user turn makes OpenMinion's
    # freshness classifier demand "exact-date evidence" and replace the answer (FINDINGS F8).
    # Plain numbers, not record-like ids: the closure judge copied an id such as "C1"
    # into memory_use_refs and the runtime then failed the turn (FINDINGS F9).
    return str(i)


def _prompt(alias: str) -> str:
    # Keep the user turn to one short line. OpenMinion's task-entry validator
    # requires the model to quote the user input verbatim (`task_update.user_quote`),
    # and long multi-line inputs made that quote fail on every attempt (FINDINGS F7).
    # The entry text and usage sites are served by the get_entry tool instead.
    return f"Classify changelog entry number {alias} for this project."


def make_entry_tool(candidates: list[Candidate], scan: ProjectScan, log: list[str]):
    by_id = {_alias(i): c for i, c in enumerate(candidates, 1)}

    @tool(min_scope="READ_ONLY", idempotent=True)
    def get_entry(entry_number: int) -> str:
        """Return one changelog entry by number, the project names it mentions, and their usage sites."""

        entry_id = str(entry_number).strip()
        log.append(f"get_entry({entry_id})")
        cand = by_id.get(entry_id)
        if cand is None:
            return f"unknown entry {entry_id!r}; known: {', '.join(by_id)}"
        return (
            f"Entry {entry_id.strip()}:\n{cand.bullet.text}\n\n"
            f"Names this project uses that the entry mentions: {', '.join(cand.matched)}\n"
            "Usage sites (first 12):\n" + "\n".join(_sites(cand, scan)[:12])
        )

    return get_entry


_FIELD = re.compile(r"^\W*(SEVERITY|AFFECTED|ACTION|REASON)\W*:\s*(.*)$", re.I | re.M)


def parse_notes(notes: str) -> Verdict | None:
    """Read the analyst's four closing lines; None if they are not there."""

    fields = {k.upper(): v.strip().strip("*`").strip() for k, v in _FIELD.findall(notes)}
    sev = fields.get("SEVERITY", "").lower().split()[0].strip(".,*`") if fields.get("SEVERITY") else ""
    if sev not in {"breaking", "behavior", "none"} or "REASON" not in fields:
        return None
    affected = [a.strip(" `") for a in re.split(r"[,;]", fields.get("AFFECTED", "")) if re.search(r":\d+", a)]
    action = fields.get("ACTION", "")
    return Verdict(severity=sev, affected=affected, action="" if action.lower() in {"none", "n/a", "-"} else action, reason=fields["REASON"])


def _cited_lines(scan: ProjectScan, refs: list[str], limit: int = 8) -> str:
    out = []
    for ref in refs[:limit]:
        path, _, line = ref.rpartition(":")
        target = (scan.root / path).resolve()
        if not line.isdigit() or scan.root not in target.parents or not target.is_file():
            continue
        lines = target.read_text(errors="replace").splitlines()
        n = int(line)
        lo, hi = max(1, n - 3), min(len(lines), n + 3)
        out.append(f"{path}:\n" + "\n".join(f"{k}: {lines[k - 1]}" for k in range(lo, hi + 1)))
    return "\n\n".join(out) or "(no readable cited lines)"


def triage(
    scan: ProjectScan,
    candidates: list[Candidate],
    old: str,
    new: str,
    *,
    config_path: str | None,
    review: bool = True,
    attempts: int = 3,
    timeout: float = 240,
    progress: Callable[[str], None] = print,
) -> list[Finding]:
    """Investigate each candidate with tools, then type the verdict; skeptic-check 'breaking'.

    Two phases on purpose: in OpenMinion 0.1.25 a tool-using turn ends with the
    closure judge, whose prose final_answer replaces the model's final text, so an
    ``output_type`` on the tool-using agent never validates (FINDINGS F10). The
    tool-free formatter turn has no closure rewrite and validates reliably.
    """

    findings: list[Finding] = []
    base = _session_base(scan, old, new)
    log: list[str] = []
    find_usages, read_lines = make_read_tools(scan, log)
    get_entry = make_entry_tool(candidates, scan, log)
    with Agent(
        name="pinbump-analyst",
        config_path=config_path,
        instructions=ANALYST,
        tools=[get_entry, find_usages, read_lines],
    ) as analyst, Agent(
        name="pinbump-formatter",
        config_path=config_path,
        instructions=FORMATTER,
        output_type=Verdict,
    ) as formatter:
        skeptic = subagent(
            formatter,
            name="pinbump-skeptic",
            instructions=SKEPTIC,
            output_type=Review,
            timeout_seconds=int(timeout),
        ) if review else None
        for i, cand in enumerate(candidates, 1):
            log.clear()
            session_id = f"{base}-{cand.bullet.id.replace('#', '-')}"
            progress(f"[{i}/{len(candidates)}] {cand.bullet.id} ({', '.join(cand.matched)})")
            started = time.monotonic()
            finding = Finding(cand, None, session_id=session_id)
            for attempt in range(1, attempts + 1):
                sid = session_id if attempt == 1 else f"{session_id}-a{attempt}"
                finding.session_id = sid
                try:
                    notes = analyst.run(_prompt(_alias(i)), session_id=sid, timeout_seconds=timeout).text
                    code = failure_code(notes)
                    if code != "schema_mismatch":  # a runtime fallback replaced the answer
                        finding.failures.append(code)
                        finding.error = "analyst turn replaced by runtime fallback: " + " ".join(notes.split())[:200]
                    else:
                        finding.notes = notes.removeprefix("openminion:").strip()
                        parsed = parse_notes(finding.notes)
                        if parsed is not None:
                            finding.verdict, finding.error, finding.typed_by = parsed, None, "parsed"
                            break
                        typed = formatter.run(
                            "Analyst notes:\n" + finding.notes, session_id=f"{sid}-format", timeout_seconds=timeout
                        )
                        finding.verdict, finding.error, finding.typed_by = typed.output, None, "formatter"
                        break
                except AgentOutputValidationError as exc:
                    raw = " ".join(str(getattr(exc, "raw_text", exc)).split())
                    finding.failures.append("formatter_" + failure_code(raw))
                    finding.error = "invalid model output: " + raw[:200]
                except TurnTimeoutError as exc:
                    finding.failures.append("turn_timeout")
                    finding.error = f"turn timeout: {exc}"
                except ProviderError as exc:
                    code = getattr(exc, "code", "provider_error")
                    finding.failures.append(f"provider:{code}")
                    finding.error = f"provider error {code}: {getattr(exc, 'message', exc)}"
                    if code in {"auth", "authentication", "not_found", "connection", "unavailable"}:
                        findings.append(finding)
                        raise
                if attempt < attempts:
                    progress(f"      retry {attempt + 1}/{attempts} in a fresh session ({finding.failures[-1]})")
            if skeptic and finding.verdict and finding.verdict.severity == "breaking":
                try:
                    claim = finding.verdict.model_dump_json()
                    rv = skeptic.run(
                        f"Changelog entry:\n{cand.bullet.text}\n\nAnalyst claim:\n{claim}\n\n"
                        f"Cited code:\n{_cited_lines(scan, finding.verdict.affected)}",
                        session_id=f"{session_id}-review",
                        timeout_seconds=timeout,
                    )
                    finding.reviewed = rv.output
                except (AgentOutputValidationError, TurnTimeoutError, ProviderError) as exc:
                    finding.reviewed = Review(confirmed=True, reason=f"review unavailable ({type(exc).__name__}); kept as breaking")
            finding.seconds = round(time.monotonic() - started, 1)
            finding.tool_calls = list(log)
            progress(f"      -> {finding.severity} in {finding.seconds}s, tools: {', '.join(log) or 'none'}")
            findings.append(finding)
    return findings


@dataclass
class BumpOutcome:
    approved: bool | None  # None = the model never asked to write
    written: bool
    detail: str


def apply_pin(
    scan: ProjectScan,
    pin: Pin,
    new: str,
    *,
    config_path: str | None,
    decide: Callable[[str, dict, str], bool],
    timeout: float = 180,
) -> BumpOutcome:
    """Let the agent request the pin change; the human approval callback decides.

    The write tool is marked dangerous with WRITE_SAFE scope, so OpenMinion's
    policy routes it through ``approval_callback`` before it executes. After the
    turn, PinBump reads the file back instead of trusting the model's reply.
    """

    root = scan.root
    asked: dict[str, bool] = {}

    def gate(tool_name: str, args: dict, approval_id: str) -> bool:
        ok = bool(decide(tool_name, args, approval_id))
        asked[approval_id] = ok
        return ok

    @tool(min_scope="WRITE_SAFE", dangerous=True)
    def write_pin(path: str, line: int, old_version: str, new_version: str) -> str:
        """Replace old_version with new_version for openminion on one line of a dependency file."""

        target = (root / path).resolve()
        if root not in target.parents or not target.is_file():
            return f"refused: {path} is outside the project"
        lines = target.read_text().splitlines(keepends=True)
        idx = int(line) - 1
        if not (0 <= idx < len(lines)) or "openminion" not in lines[idx] or old_version not in lines[idx]:
            return "refused: line does not contain the expected openminion pin"
        lines[idx] = lines[idx].replace(old_version, new_version, 1)
        target.write_text("".join(lines))
        return f"updated {path}:{line} to {new_version}"

    before = (root / pin.path).read_text()
    with Agent(
        name="pinbump-writer",
        config_path=config_path,
        instructions=WRITER,
        tools=[write_pin],
        forced_tools=["write_pin"],
    ) as writer:
        try:
            result = writer.run(
                f"path={pin.path} line={pin.line} old_version={pin.version} new_version={new}",
                session_id=f"{_session_base(scan, pin.version, new)}-write",
                approval_callback=gate,
                timeout_seconds=timeout,
            )
            reply = result.text
        except (ProviderError, TurnTimeoutError) as exc:
            reply = f"{type(exc).__name__}: {exc}"
    after = (root / pin.path).read_text()
    written = before != after
    approved = None if not asked else all(asked.values())
    return BumpOutcome(approved, written, reply.strip()[:300])
