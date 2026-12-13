"""Audit orchestration and report rendering."""

from __future__ import annotations

import datetime as _dt
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .judge import Judge, ToolReview, reconcile
from .rules import (
    HIGH,
    LOW,
    MEDIUM,
    SEVERITY_ORDER,
    Finding,
    evaluate,
    recommended_decorator,
)
from .scan import ToolDecl, scan_tree


@dataclass
class AuditResult:
    target: str
    tools: list[ToolDecl]
    findings: list[Finding]
    reviews: dict[str, ToolReview] = field(default_factory=dict)
    notes: dict[str, dict] = field(default_factory=dict)
    parse_errors: list[str] = field(default_factory=list)
    judge_runs: list[dict] = field(default_factory=list)
    mode: str = "static"

    def counts(self) -> dict[str, int]:
        out = {HIGH: 0, MEDIUM: 0, LOW: 0}
        for f in self.findings:
            out[f.severity] += 1
        return out

    def exit_code(self, fail_on: str) -> int:
        if fail_on == "none":
            return 0
        threshold = SEVERITY_ORDER[fail_on]
        return 1 if any(SEVERITY_ORDER[f.severity] <= threshold for f in self.findings) else 0


def run_audit(root: Path, judge: Judge | None = None, *, review: str = "flagged") -> AuditResult:
    """Scan ``root``; optionally ask ``judge`` to review tools.

    ``review`` selects which tools go to the model: ``flagged`` (tools with a
    static HIGH/MEDIUM finding or with any detected effect), ``all`` or ``none``.
    """

    tools, errors = scan_tree(root)
    findings: list[Finding] = []
    result = AuditResult(target=str(root), tools=tools, findings=findings, parse_errors=errors,
                         mode="static" if judge is None or review == "none" else "model-assisted")
    for decl in tools:
        own = evaluate(decl)
        findings.extend(own)
        if judge is None or review == "none":
            continue
        if review == "flagged" and not decl.effects and not any(f.severity in {HIGH, MEDIUM} for f in own):
            continue
        rv = judge.review(decl, own)
        rv, extra, notes = reconcile(decl, own, rv)
        findings.extend(extra)
        key = f"{decl.path}:{decl.name}"
        result.reviews[key] = rv
        result.notes[key] = notes
    findings.sort(key=lambda f: (SEVERITY_ORDER[f.severity], f.path, f.line, f.rule))
    if judge is not None and hasattr(judge, "runs"):
        result.judge_runs = list(judge.runs)
    return result


def to_json(result: AuditResult) -> str:
    payload = {
        "target": result.target,
        "mode": result.mode,
        "generated_at": _dt.datetime.now(_dt.UTC).isoformat(timespec="seconds"),
        "counts": result.counts(),
        "tools": [t.to_dict() for t in result.tools],
        "findings": [f.to_dict() for f in result.findings],
        "reviews": {k: v.model_dump() for k, v in result.reviews.items()},
        "review_notes": result.notes,
        "judge_runs": result.judge_runs,
        "parse_errors": result.parse_errors,
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)


def to_markdown(result: AuditResult) -> str:
    c = result.counts()
    lines = [
        "# Tool scope audit",
        "",
        f"- Target: `{result.target}`",
        f"- Mode: {result.mode}",
        f"- Tools found: {len(result.tools)}",
        f"- Findings: {c[HIGH]} high / {c[MEDIUM]} medium / {c[LOW]} low",
    ]
    if result.parse_errors:
        lines.append(f"- Files not parsed: {len(result.parse_errors)}")
    lines += ["", "## Findings", ""]
    if not result.findings:
        lines.append("No findings.")
    for f in result.findings:
        where = f"{f.path}:{f.line}"
        lines.append(f"- **{f.severity.upper()} {f.rule}** `{f.tool}` ({where}) - {f.message}")
        lines.append(f"  - evidence lines: {', '.join(map(str, f.evidence_lines)) or '-'}")
        lines.append(f"  - suggested: `{f.suggestion}`")
    if result.reviews:
        lines += ["", "## Model reviews", ""]
        for key, rv in result.reviews.items():
            note = result.notes.get(key, {})
            lines.append(f"- `{key}`: **{rv.verdict}** - {rv.rationale}")
            if rv.recommended_decorator:
                lines.append(f"  - recommended: `{rv.recommended_decorator}`")
            if rv.hidden_effects:
                lines.append(f"  - hidden effects: {', '.join(rv.hidden_effects)}")
            if note.get("dropped_lines"):
                lines.append(f"  - dropped out-of-range lines: {note['dropped_lines']}")
            if note.get("disagreement"):
                lines.append(f"  - note: {note['disagreement']}")
    lines += ["", "## Tool inventory", "", "| Tool | File | Declared | Effects | Recommended |", "|---|---|---|---|---|"]
    for t in result.tools:
        kinds = ", ".join(sorted({e.kind for e in t.effects})) or "none"
        lines.append(f"| `{t.name}` | {t.path}:{t.line} | `{t.decorator}` | {kinds} | `{recommended_decorator(t)}` |")
    return "\n".join(lines) + "\n"


_DECORATOR_RE = re.compile(r"@(?:openminion\.)?tool\b(\([^\n]*\))?")


def suggested_patch(result: AuditResult, root: Path) -> str:
    """Unified diff that rewrites decorators flagged SA001/SA002/SA003. Never applied."""

    import difflib

    targets = {(f.path, f.tool) for f in result.findings if f.rule in {"SA001", "SA002", "SA003"}}
    base = root if root.is_dir() else root.parent
    chunks: list[str] = []
    by_file: dict[str, list[ToolDecl]] = {}
    for t in result.tools:
        if (t.path, t.name) in targets:
            by_file.setdefault(t.path, []).append(t)
    for rel, decls in sorted(by_file.items()):
        original = (base / rel).read_text(encoding="utf-8").splitlines(keepends=True)
        updated = list(original)
        for d in decls:
            start = d.end_line - len(d.source.splitlines())
            for i in range(start, d.line):
                line = updated[i]
                if line.count("(") != line.count(")"):
                    break  # multi-line decorator: leave it to a human
                if _DECORATOR_RE.search(line) and not line.lstrip().startswith("#"):
                    indent = updated[i][: len(updated[i]) - len(updated[i].lstrip())]
                    updated[i] = indent + recommended_decorator(d) + "\n"
                    break
        chunks.extend(difflib.unified_diff(original, updated, fromfile=f"a/{rel}", tofile=f"b/{rel}"))
    return "".join(chunks)
