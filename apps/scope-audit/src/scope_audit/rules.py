"""Deterministic risk rules derived from the OpenMinion ``@tool`` contract.

The contract (``openminion.tools.decorator.tool`` docstring, 0.1.24):

* ``min_scope="READ_ONLY"`` is classified as a read with no side effects and
  runs without confirmation under the default action policy.
* without ``min_scope`` a tool is ``WRITE_SAFE``; ``idempotent=False`` makes
  its reversibility unknown, so the default policy confirms it.
* ``dangerous=True`` marks destructive, irreversible work.
* ``tags`` do not declare risk: a ``"read_only"`` tag changes nothing.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from .scan import DELETE, EXEC, MUTATING, NET_READ, ToolDecl

HIGH, MEDIUM, LOW = "high", "medium", "low"
SEVERITY_ORDER = {HIGH: 0, MEDIUM: 1, LOW: 2}


@dataclass
class Finding:
    rule: str
    severity: str
    tool: str
    path: str
    line: int
    message: str
    evidence_lines: list[int]
    suggestion: str

    def to_dict(self) -> dict:
        return asdict(self)


def recommended_decorator(decl: ToolDecl) -> str:
    """Smallest declaration that matches the observed effects."""

    kinds = {e.kind for e in decl.effects}
    if not kinds & MUTATING:
        return '@tool(min_scope="READ_ONLY", idempotent=True)'
    if kinds & {DELETE, EXEC}:
        return "@tool(dangerous=True)"
    return "@tool()"


def _lines(decl: ToolDecl, kinds: set[str]) -> list[int]:
    return sorted({e.line for e in decl.effects if e.kind in kinds})


def evaluate(decl: ToolDecl) -> list[Finding]:
    findings: list[Finding] = []
    mutating = decl.mutating_effects
    kinds = {e.kind for e in mutating}
    scope = (decl.min_scope or "").upper()

    def add(rule: str, severity: str, message: str, lines: list[int], suggestion: str) -> None:
        findings.append(Finding(rule, severity, decl.name, decl.path, decl.line, message, lines, suggestion))

    writes = kinds - {EXEC}
    if scope == "READ_ONLY" and writes:
        add(
            "SA001",
            HIGH,
            "Declared READ_ONLY but performs " + ", ".join(sorted(writes))
            + "; the default action policy runs READ_ONLY tools without confirmation, so these effects skip the approval gate.",
            _lines(decl, writes),
            recommended_decorator(decl),
        )
    if scope == "READ_ONLY" and EXEC in kinds:
        add(
            "SA008",
            MEDIUM,
            "Declared READ_ONLY but starts a host process; this is fine only if the command cannot change state "
            "(for example git log), and not if it runs project code (for example pytest).",
            _lines(decl, {EXEC}),
            "keep READ_ONLY only for fixed read-only commands; otherwise @tool(dangerous=True)",
        )
    if "read_only" in {t.lower() for t in decl.tags} and scope != "READ_ONLY":
        add(
            "SA002",
            MEDIUM,
            'Uses tags=("read_only",) without min_scope="READ_ONLY"; tags do not declare risk, so the tool is still classified as a write.',
            [decl.line],
            recommended_decorator(decl),
        )
    if kinds & {DELETE, EXEC} and not decl.dangerous and scope != "READ_ONLY":
        add(
            "SA003",
            MEDIUM,
            "Deletes files or runs commands without dangerous=True; it will be treated as a reversible-unknown write instead of a destructive action.",
            _lines(decl, {DELETE, EXEC}),
            "@tool(dangerous=True)",
        )
    if decl.idempotent and kinds & {"net_write", DELETE, EXEC}:
        add(
            "SA004",
            LOW,
            "Marked idempotent=True although it sends data out, deletes, or executes; repeated calls are unlikely to be safe to replay.",
            _lines(decl, {"net_write", DELETE, EXEC}),
            "drop idempotent=True unless the operation is a keyed upsert",
        )
    if not mutating and scope != "READ_ONLY" and not decl.dangerous:
        add(
            "SA005",
            LOW,
            "No side effects were found but the tool is not declared READ_ONLY, so every call asks for confirmation.",
            [decl.line],
            recommended_decorator(decl),
        )
    if not decl.has_docstring:
        add(
            "SA006",
            LOW,
            "No docstring; the model-facing tool description will be empty unless description= is set.",
            [decl.line],
            "add a one-line docstring describing inputs and effects",
        )
    if scope == "READ_ONLY" and any(e.kind == NET_READ for e in decl.effects):
        add(
            "SA007",
            LOW,
            "READ_ONLY tool makes outbound network requests; arguments can still leave the machine.",
            _lines(decl, {NET_READ}),
            "keep READ_ONLY, but document the endpoint and avoid sending session data in query strings",
        )
    return findings


def evaluate_all(decls: list[ToolDecl]) -> list[Finding]:
    out: list[Finding] = []
    for decl in decls:
        out.extend(evaluate(decl))
    out.sort(key=lambda f: (SEVERITY_ORDER[f.severity], f.path, f.line, f.rule))
    return out
