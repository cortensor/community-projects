"""Model-backed review of each tool, run through the OpenMinion SDK.

The model reads one tool's source plus the static evidence and returns a typed
``ToolReview``. Code then reconciles that review with the static findings:

* evidence line numbers outside the tool's own span are dropped;
* a model "consistent" verdict never removes a static HIGH finding;
* a model-only concern becomes a ``SA100`` finding marked for human review,
  and only when at least one cited line is inside the tool.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, Field

from .rules import HIGH, MEDIUM, Finding
from .scan import ToolDecl

Verdict = Literal["consistent", "under_declared", "over_declared", "unclear"]


class ToolReview(BaseModel):
    tool: str
    verdict: Verdict
    recommended_decorator: str = ""
    rationale: str = ""
    evidence_lines: list[int] = Field(default_factory=list)
    hidden_effects: list[str] = Field(default_factory=list)


class Judge(Protocol):
    def review(self, decl: ToolDecl, findings: list[Finding]) -> ToolReview: ...


INSTRUCTIONS = """You review one Python function that is exposed to an agent with the OpenMinion @tool decorator.
Contract: min_scope="READ_ONLY" means a read with no side effects and it runs WITHOUT confirmation.
No min_scope means a local write that is confirmed. dangerous=True means destructive and irreversible.
tags never change the risk class.
Decide whether the declaration matches what the code really does, including effects hidden in helpers,
third-party clients, environment-dependent paths, or arguments that select a write.
Answer with ONE JSON object and nothing else, fields:
tool (string), verdict ("consistent" | "under_declared" | "over_declared" | "unclear"),
recommended_decorator (string), rationale (one or two sentences),
evidence_lines (list of absolute line numbers from the listing), hidden_effects (list of short strings)."""


def build_prompt(decl: ToolDecl, findings: list[Finding]) -> str:
    start = decl.end_line - len(decl.source.splitlines()) + 1
    listing = "\n".join(f"{start + i:5d}| {text}" for i, text in enumerate(decl.source.splitlines()))
    static = [
        {"rule": f.rule, "severity": f.severity, "message": f.message, "lines": f.evidence_lines}
        for f in findings
    ]
    effects = [e.to_dict() for e in decl.effects]
    return (
        f"{INSTRUCTIONS}\nAll six fields are required. Give a nonempty rationale and cite the relevant source lines.\n\n"
        f"Tool: {decl.name}\nFile: {decl.path}\nDeclared: {decl.decorator}\n\n"
        f"Source (line numbers are absolute):\n{listing}\n\n"
        f"Static effects found by the scanner: {json.dumps(effects)}\n"
        f"Static findings: {json.dumps(static)}\n"
    )


def parse_review(value: object, tool: str) -> ToolReview:
    for _ in range(8):
        if isinstance(value, BaseModel):
            value = value.model_dump()
        if isinstance(value, str):
            text = value.strip()
            text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
            try:
                value = json.loads(text)
            except json.JSONDecodeError:
                start = text.find("{")
                if start < 0:
                    raise ValueError("model response contains no JSON object") from None
                value, _ = json.JSONDecoder().raw_decode(text[start:])
            continue
        if not isinstance(value, dict):
            raise ValueError("model response must be a JSON object")
        value = {str(key).strip().casefold(): item for key, item in value.items()}
        if "verdict" in value:
            break
        for key in ("output", "result", "response", "data", "text"):
            if key in value:
                value = value[key]
                break
        else:
            raise ValueError("model response has no verdict")
    else:
        raise ValueError("model response is nested too deeply")
    for field, aliases in {
        "rationale": ("reason", "explanation"),
        "evidence_lines": ("lines", "evidence"),
    }.items():
        if field not in value:
            for alias in aliases:
                if alias in value:
                    value[field] = value[alias]
                    break
    if not isinstance(value.get("rationale"), str) or not value["rationale"].strip():
        raise ValueError("model response has no rationale")
    if "evidence_lines" not in value:
        raise ValueError("model response has no evidence_lines")
    value["tool"] = tool
    if isinstance(value["verdict"], str):
        value["verdict"] = value["verdict"].strip().casefold()
    return ToolReview.model_validate(value)


def response_value(result: object) -> object:
    for name in ("text", "output", "raw"):
        value = getattr(result, name, None)
        if value is not None and value != "":
            return value
    raise ValueError("SDK response has no text or output")


class OpenMinionJudge:
    """Runs one OpenMinion ``Agent`` per audit and reuses it for every tool."""

    def __init__(self, *, agent_id: str | None = None, session_id: str = "scope-audit",
                 timeout_seconds: float = 300.0, debug_raw: str | Path | None = None) -> None:
        from openminion import Agent  # imported lazily so static mode needs no runtime

        self._agent = Agent(
            agent_id=agent_id,
            instructions=INSTRUCTIONS,
            output_type=str,
            session_id=session_id,
        )
        self._timeout = timeout_seconds
        self._debug_raw = Path(debug_raw) if debug_raw is not None else None
        self.last_error: str = ""
        self.runs: list[dict] = []

    def _save_raw(self, value: object) -> None:
        if self._debug_raw is None:
            return
        if isinstance(value, BaseModel):
            value = value.model_dump()
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        self._debug_raw.mkdir(parents=True, exist_ok=True)
        (self._debug_raw / f"{len(self.runs) + 1:04d}.txt").write_text(text, encoding="utf-8")

    def __enter__(self) -> OpenMinionJudge:
        self._agent.__enter__()
        return self

    def __exit__(self, *exc: object) -> None:
        self._agent.__exit__(*exc)

    def review(self, decl: ToolDecl, findings: list[Finding]) -> ToolReview:
        from openminion import (
            AgentOutputValidationError,
            ProviderError,
            TurnTimeoutError,
        )

        try:
            result = self._agent.run(build_prompt(decl, findings), timeout_seconds=self._timeout)
        except AgentOutputValidationError as exc:
            self._save_raw(exc.raw_text)
            self.runs.append({"tool": decl.name, "status": "invalid_output", "raw": exc.raw_text[:400]})
            return ToolReview(tool=decl.name, verdict="unclear", rationale="model output was not valid ToolReview JSON")
        except (ProviderError, TurnTimeoutError) as exc:
            self.runs.append({"tool": decl.name, "status": "provider_error", "error": str(exc)[:400]})
            return ToolReview(tool=decl.name, verdict="unclear", rationale=f"provider failure: {exc.__class__.__name__}")
        try:
            raw = response_value(result)
            self._save_raw(raw)
            review = parse_review(raw, decl.name)
        except ValueError as exc:
            self.runs.append({"tool": decl.name, "status": "invalid_output", "error": str(exc)[:400]})
            return ToolReview(tool=decl.name, verdict="unclear", rationale="model output was not valid ToolReview JSON")
        self.runs.append({
            "tool": decl.name,
            "status": "ok",
            "run_id": result.run_id,
            "session_id": result.session_id,
            "model": (result.metadata or {}).get("model") or (result.stats or {}).get("model"),
        })
        return review


def reconcile(decl: ToolDecl, findings: list[Finding], review: ToolReview) -> tuple[ToolReview, list[Finding], dict]:
    """Apply code-side checks to a model review. Returns (review, extra findings, notes)."""

    start = decl.end_line - len(decl.source.splitlines()) + 1
    inside = [n for n in review.evidence_lines if start <= n <= decl.end_line]
    dropped = [n for n in review.evidence_lines if n not in inside]
    review = review.model_copy(update={"evidence_lines": inside})
    notes: dict = {"dropped_lines": dropped, "disagreement": ""}
    extra: list[Finding] = []

    has_high = any(f.severity == HIGH for f in findings)
    if review.verdict == "consistent" and has_high:
        notes["disagreement"] = "model called the declaration consistent; static HIGH finding kept"
    if review.verdict == "under_declared" and not any(f.rule in {"SA001", "SA003"} for f in findings):
        if inside:
            extra.append(Finding(
                rule="SA100",
                severity=MEDIUM,
                tool=decl.name,
                path=decl.path,
                line=decl.line,
                message="Model review: " + (review.rationale or "declaration looks weaker than the behaviour")
                + " (needs human check)",
                evidence_lines=inside,
                suggestion=review.recommended_decorator or "review the declaration",
            ))
        else:
            notes["disagreement"] = "model flagged under_declared without a line inside the tool; not promoted"
    return review, extra, notes
