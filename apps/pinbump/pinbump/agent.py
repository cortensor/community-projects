"""OpenMinion side of PinBump: triage, skeptic review, and the approved pin write."""

from __future__ import annotations

import hashlib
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

    @property
    def severity(self) -> str:
        if self.error:
            return "unclassified"
        assert self.verdict is not None
        if self.verdict.severity == "breaking" and self.reviewed and not self.reviewed.confirmed:
            return "behavior"
        return self.verdict.severity


ANALYST = """You are PinBump, an upgrade analyst for Python projects that depend on OpenMinion.
You get ONE changelog entry and the project's usage sites that mention the same names.
Rules:
- Use find_usages and read_lines to look at the real code before you decide. Do not guess file contents.
- "breaking": the project's code or config must change or it will fail.
- "behavior": it keeps running but output, defaults, errors, or timing change in a way the maintainer should know.
- "none": the entry does not affect how this project uses OpenMinion (for example a name collision such as a local variable called `tool`).
- Cite only path:line values you saw in tool output.
Return JSON only."""

SKEPTIC = """You double-check upgrade warnings. You receive a changelog entry and an analyst's claim that it BREAKS a project.
Use read_lines to read the cited lines. Confirm only if the code, as written, would fail or need a change under the new version.
Return JSON only."""

WRITER = """You update dependency pins. Call write_pin exactly once with the path, line, old_version and new_version you are given.
Then reply with one short sentence."""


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


def _prompt(candidate: Candidate, scan: ProjectScan) -> str:
    sites = [f"{u.path}:{u.line}: {u.text}" for u in scan.usages if any(m.lower() in u.symbol.lower() or m.lower() in u.text.lower() for m in candidate.matched)]
    return (
        f"Changelog entry {candidate.bullet.id} (published {candidate.bullet.date}):\n"
        f"{candidate.bullet.text}\n\n"
        f"Names this project uses that the entry mentions: {', '.join(candidate.matched)}\n"
        f"Known usage sites (first 12):\n" + "\n".join(sites[:12]) + "\n\n"
        "Classify the effect on this project."
    )


def triage(
    scan: ProjectScan,
    candidates: list[Candidate],
    old: str,
    new: str,
    *,
    config_path: str | None,
    review: bool = True,
    timeout: float = 240,
    progress: Callable[[str], None] = print,
) -> list[Finding]:
    """Run the analyst on each candidate and the skeptic on each 'breaking' verdict."""

    findings: list[Finding] = []
    base = _session_base(scan, old, new)
    log: list[str] = []
    find_usages, read_lines = make_read_tools(scan, log)
    with Agent(
        name="pinbump-analyst",
        config_path=config_path,
        instructions=ANALYST,
        tools=[find_usages, read_lines],
        output_type=Verdict,
    ) as analyst:
        skeptic = subagent(
            analyst,
            name="pinbump-skeptic",
            instructions=SKEPTIC,
            tools=[read_lines],
            output_type=Review,
            timeout_seconds=int(timeout),
        ) if review else None
        for i, cand in enumerate(candidates, 1):
            log.clear()
            session_id = f"{base}-{cand.bullet.id.replace('#', '-')}"
            progress(f"[{i}/{len(candidates)}] {cand.bullet.id} ({', '.join(cand.matched)})")
            started = time.monotonic()
            finding = Finding(cand, None, session_id=session_id)
            try:
                result = analyst.run(_prompt(cand, scan), session_id=session_id, timeout_seconds=timeout)
                finding.verdict = result.output
            except AgentOutputValidationError as exc:
                finding.error = "invalid model output: " + " ".join(str(getattr(exc, "raw_text", exc)).split())[:200]
            except TurnTimeoutError as exc:
                finding.error = f"turn timeout: {exc}"
            except ProviderError as exc:
                code = getattr(exc, "code", "provider_error")
                finding.error = f"provider error {code}: {getattr(exc, 'message', exc)}"
                if code in {"auth", "authentication", "not_found", "connection", "unavailable"}:
                    findings.append(finding)
                    raise
            if skeptic and finding.verdict and finding.verdict.severity == "breaking":
                try:
                    claim = finding.verdict.model_dump_json()
                    rv = skeptic.run(
                        f"Changelog entry:\n{cand.bullet.text}\n\nAnalyst claim:\n{claim}",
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
