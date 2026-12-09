"""Parse a check file: the list of runnable steps and their deterministic assertions."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .telemetry import OPS

ASSERT_KINDS = ("exit_code", "stdout", "stderr", "output", "telemetry")
DEFAULT_TIMEOUT = 300


class CheckFileError(ValueError):
    """The check file is malformed. The message names the step and the field."""


@dataclass
class Condition:
    field: str
    op: str
    value: Any


@dataclass
class Assertion:
    kind: str
    why: str = ""
    # exit_code
    equals: int | None = None
    # stdout / stderr / output (stdout+stderr)
    matches: str | None = None
    not_matches: str | None = None
    # telemetry
    event: str | None = None
    where: list[Condition] = field(default_factory=list)
    expect: str = "present"  # present | absent
    min_count: int = 1
    session_prefix: str | None = None
    # ref of a known upstream issue that explains a failure of this assertion, e.g. "#248"
    known: str = ""

    def describe(self) -> str:
        if self.kind == "exit_code":
            return f"exit code == {self.equals}"
        if self.kind in ("stdout", "stderr", "output"):
            parts = []
            if self.matches is not None:
                parts.append(f"{self.kind} matches /{self.matches}/")
            if self.not_matches is not None:
                parts.append(f"{self.kind} does not match /{self.not_matches}/")
            return " and ".join(parts)
        conds = ", ".join(f"{c.field} {c.op} {c.value!r}" for c in self.where)
        base = f"telemetry {self.event}"
        if conds:
            base += f" where {conds}"
        if self.expect == "absent":
            return base + " is absent"
        return base + (f" present (>= {self.min_count})" if self.min_count != 1 else " present")


@dataclass
class Step:
    id: str
    title: str
    command: list[str]
    cwd: str = "."
    timeout: int = DEFAULT_TIMEOUT
    env: dict[str, str] = field(default_factory=dict)
    uses_model: bool = True
    assertions: list[Assertion] = field(default_factory=list)
    doc: str = ""  # where the step is documented, for the issue draft
    hints: list[str] = field(default_factory=list)  # repo files the diagnosis agent should read first
    # dotted agents.json keys set in the step's fresh home, e.g. {"runtime.chat_turn_timeout_seconds": 240}
    config: dict[str, Any] = field(default_factory=dict)
    # the outcome depends on what the model chooses to do; a failure is not blamed on the project
    model_dependent: str = ""  # the reason, empty when the step is deterministic


SYMPTOMS = ("", "tool_hidden")


@dataclass
class KnownIssue:
    ref: str  # "#248"
    title: str
    url: str
    status: str = ""  # free text such as "fixed on dev, not released"
    fixed_in: str = ""  # first release without the problem, e.g. "0.1.5"; empty while unfixed
    # what the problem looks like in telemetry; "tool_hidden" means a regression needs the step's tools hidden
    # from the model (no entry LLM call with exposed_tool_count / tool_schema_count >= 1)
    symptom: str = ""

    def fixed_by(self, version: str) -> bool:
        """True when the installed version already has the fix."""
        return bool(self.fixed_in) and version_at_least(version, self.fixed_in)


def _version_key(v: str) -> tuple[int, ...]:
    nums = []
    for part in v.split("+")[0].split("."):
        m = re.match(r"\d+", part)
        if not m:
            break
        nums.append(int(m.group()))
    return tuple(nums)


def version_at_least(version: str, minimum: str) -> bool:
    """Compare release numbers like 0.1.5. An unknown version never counts as fixed."""
    have = _version_key(version)
    return bool(have) and have >= _version_key(minimum)


@dataclass
class CheckFile:
    name: str
    repo: str  # "owner/name" on GitHub, used for upstream search
    steps: list[Step]
    docs_url: str = ""
    source: Path | None = None
    known: dict[str, KnownIssue] = field(default_factory=dict)


def _require(table: dict, key: str, where: str, typ: type):
    if key not in table:
        raise CheckFileError(f"{where}: missing required field '{key}'")
    if not isinstance(table[key], typ):
        raise CheckFileError(f"{where}: '{key}' must be {typ.__name__}")
    return table[key]


def _parse_assertion(raw: dict, where: str) -> Assertion:
    kind = _require(raw, "kind", where, str)
    if kind not in ASSERT_KINDS:
        raise CheckFileError(f"{where}: unknown kind '{kind}' (use one of {', '.join(ASSERT_KINDS)})")
    a = Assertion(kind=kind, why=str(raw.get("why", "")), known=str(raw.get("known", "")))
    if kind == "exit_code":
        a.equals = int(_require(raw, "equals", where, int))
    elif kind in ("stdout", "stderr", "output"):
        a.matches = raw.get("matches")
        a.not_matches = raw.get("not_matches")
        if a.matches is None and a.not_matches is None:
            raise CheckFileError(f"{where}: give 'matches' and/or 'not_matches'")
        import re

        for key in ("matches", "not_matches"):
            pat = getattr(a, key)
            if pat is not None:
                try:
                    re.compile(pat)
                except re.error as exc:
                    raise CheckFileError(f"{where}: bad regex in '{key}': {exc}") from exc
    else:
        a.event = _require(raw, "event", where, str)
        a.expect = raw.get("expect", "present")
        if a.expect not in ("present", "absent"):
            raise CheckFileError(f"{where}: 'expect' must be 'present' or 'absent'")
        a.min_count = int(raw.get("min_count", 1))
        a.session_prefix = raw.get("session_prefix")
        for i, c in enumerate(raw.get("where", [])):
            cw = f"{where}.where[{i}]"
            op = _require(c, "op", cw, str)
            if op not in OPS:
                raise CheckFileError(f"{cw}: unknown op '{op}' (use one of {', '.join(OPS)})")
            if "value" not in c:
                raise CheckFileError(f"{cw}: missing required field 'value'")
            a.where.append(Condition(_require(c, "field", cw, str), op, c["value"]))
    return a


def parse_checks(data: dict, source: Path | None = None) -> CheckFile:
    target = data.get("target", {})
    if not isinstance(target, dict):
        raise CheckFileError("[target] must be a table")
    steps_raw = data.get("step", [])
    if not steps_raw:
        raise CheckFileError("no [[step]] entries")
    steps: list[Step] = []
    seen: set[str] = set()
    for i, raw in enumerate(steps_raw):
        sid = _require(raw, "id", f"step[{i}]", str)
        where = f"step '{sid}'"
        if sid in seen:
            raise CheckFileError(f"{where}: duplicate step id")
        seen.add(sid)
        command = _require(raw, "command", where, list)
        if not command or not all(isinstance(c, str) for c in command):
            raise CheckFileError(f"{where}: 'command' must be a non-empty list of strings")
        step = Step(
            id=sid,
            title=str(raw.get("title", sid)),
            command=list(command),
            cwd=str(raw.get("cwd", ".")),
            timeout=int(raw.get("timeout", DEFAULT_TIMEOUT)),
            env={str(k): str(v) for k, v in raw.get("env", {}).items()},
            uses_model=bool(raw.get("uses_model", True)),
            doc=str(raw.get("doc", "")),
            hints=[str(h) for h in raw.get("hints", [])],
            config=dict(raw.get("config", {})),
            model_dependent=str(raw.get("model_dependent", "")),
        )
        if step.timeout <= 0:
            raise CheckFileError(f"{where}: 'timeout' must be positive")
        for j, a in enumerate(raw.get("assert", [])):
            step.assertions.append(_parse_assertion(a, f"{where}.assert[{j}]"))
        if not step.assertions:
            raise CheckFileError(f"{where}: needs at least one assertion")
        steps.append(step)
    known: dict[str, KnownIssue] = {}
    for i, raw in enumerate(data.get("known", [])):
        ref = _require(raw, "ref", f"known[{i}]", str)
        known[ref] = KnownIssue(ref, str(raw.get("title", "")), _require(raw, "url", f"known[{i}]", str),
                                str(raw.get("status", "")), str(raw.get("fixed_in", "")),
                                str(raw.get("symptom", "")))
        if known[ref].symptom not in SYMPTOMS:
            raise CheckFileError(f"known[{i}]: unknown symptom '{known[ref].symptom}' "
                                 f"(use one of {', '.join(s for s in SYMPTOMS if s)})")
    for st in steps:
        for a in st.assertions:
            if a.known and a.known not in known:
                raise CheckFileError(f"step '{st.id}': assertion points at unknown issue '{a.known}' "
                                     "(add a [[known]] entry)")
    return CheckFile(
        name=str(target.get("name", "target")),
        repo=str(target.get("repo", "")),
        docs_url=str(target.get("docs_url", "")),
        steps=steps,
        source=source,
        known=known,
    )


def load_checks(path: str | Path) -> CheckFile:
    p = Path(path)
    try:
        with p.open("rb") as fh:
            data = tomllib.load(fh)
    except FileNotFoundError as exc:
        raise CheckFileError(f"check file not found: {p}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise CheckFileError(f"{p.name}: invalid TOML: {exc}") from exc
    return parse_checks(data, source=p)
