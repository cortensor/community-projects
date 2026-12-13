"""MinionTest pipeline: small, verifiable agent steps orchestrated by plain Python.

    WRITE   agent: read_spec -> write_test_file          (write needs human approval)
    RUN     code : pytest                                 (the only source of truth)
    TRIAGE  agent: get_failure per test -> submit_verdicts (test_bug | source_bug)
    FIX     agent: get_failure -> replace_test_function   (approval; then RUN again)
    REPORT  code : pytest numbers + source_bug verdicts

Design constraints measured on openminion 0.1.25 (see FINDINGS.md):
- Agent instructions are cut at ~150-220 tokens (~600 chars)       -> F11
- each string a tool returns is cut at 1200 chars                   -> F12
- long user messages make the task_update sidecar fail              -> F5
So: instructions <= MAX_INSTRUCTION_CHARS, tool results <= MAX_TOOL_RESULT_CHARS,
one-line user messages, and data served per failing test.
"""

import json
import re
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openminion import Agent, ProviderError, tool

from miniontest.tools import (
    MAX_TOOL_RESULT_CHARS,
    TESTS_DIR,
    changes_documented_example,
    documented_raise_missing,
    extract_call_deps,
    extract_examples,
    extract_spec_entries,
    function_source,
    pytest_run,
    read_spec,
    replace_function,
    unresolved_imports,
    write_test_file,
)

MAX_INSTRUCTION_CHARS = 560
TASK_CONTEXT_REFUSAL = "could not safely update the task conditions"
HINT = ' In any task_update with operation "start", always set "objective".'
MAX_AGENT_ATTEMPTS = 4
MAX_FIX_ROUNDS = 2
RATE_LIMIT_WAIT_S = 60
RETRY_WAIT_S = 5
NETWORK_WAIT_S = 15
TRANSIENT_NETWORK_MARKERS = (
    "getaddrinfo",
    "timed out",
    "timeout",
    "connection reset",
    "connection refused",
    "connecterror",
    "temporarily unavailable",
)

WRITE_INSTRUCTIONS = (
    "You are MinionTest. Call read_spec (docstrings only: test the SPEC, not the code), then "
    "call write_test_file once with a pytest file test_<module>.py importing from "
    "examples.<module>. Cover docstring examples, normal cases, documented errors, and "
    "every docstring threshold exactly AT it and on both sides. One assert per test "
    "function, no parametrize. Write each expected value's arithmetic in a comment."
    + HINT
)

TRIAGE_INSTRUCTIONS = (
    "You are MinionTest's triager. For each failing test call get_failure, then decide: "
    "test_bug (the test contradicts the docstring or has a mistake), source_bug "
    "(the code violates what the docstring states) or spec_gap (the docstring says "
    "nothing about this case). Recompute expected values from the docstring. "
    "Finish with submit_verdicts, one entry per failing test, exact test names, each "
    "with quote: the exact docstring words it relies on." + HINT
)

VERIFY_INSTRUCTIONS = (
    "You are MinionTest's verifier. A triager claims these tests found bugs in the code. "
    "Be skeptical. For each, call get_failure and recompute the expected value step by "
    "step from ALL docstrings shown, including helpers. Verdict: test_bug if the test's "
    "expected value is wrong, spec_gap if the docstrings do not define the case, "
    "source_bug only if the test is exactly right. Finish with submit_verdicts; each "
    "needs quote: exact docstring words it relies on." + HINT
)

FIX_INSTRUCTIONS = (
    "You are MinionTest's fixer. For each test to fix call get_failure, then call "
    "replace_test_function with a corrected version that matches the docstring in "
    "the failure info. Change nothing else." + HINT
)

VERDICTS: list[dict[str, Any]] = []
FAILURES: dict[str, str] = {}
STATE: dict[str, Any] = {
    "spec_entries": {},
    "deps": {},
    "examples": [],
    "test_path": None,
}
GUARDED: dict[str, str] = {}


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 15] + "\n...(clipped)"


def test_key(name: str) -> str:
    """'tests/t.py::TestA::test_b[1-2] - msg' -> 'test_b'."""
    return name.split(" ")[0].split("::")[-1].split("[")[0].split(".")[-1]


@tool(min_scope="READ_ONLY", idempotent=True)
def get_failure(test_name: str) -> str:
    """Get one failing test: the relevant docstrings, the test's source and its pytest error."""
    key = test_key(test_name)
    if key not in FAILURES:
        return f"unknown test {test_name!r}. Failing tests: {', '.join(FAILURES)}"
    src = function_source(STATE["test_path"], key) or "(source not found)"
    entries: dict[str, str] = STATE["spec_entries"]
    names = spec_names_for(src, entries, STATE["deps"])
    spec = "\n".join(entries[n] for n in names) or "\n".join(entries.values())
    head = f"SPEC (docstrings are the truth; includes helpers the code uses):\n{_clip(spec, 520)}\n\n"
    tail = f"\n\nPYTEST ERROR:\n{_clip(FAILURES[key], 230)}"
    room = MAX_TOOL_RESULT_CHARS - len(head) - len(tail) - len("TEST:\n")
    return _clip(
        head + "TEST:\n" + _clip(src, max(200, room)) + tail, MAX_TOOL_RESULT_CHARS
    )


def spec_names_for(
    test_src: str, entries: dict[str, str], deps: dict[str, set[str]]
) -> list[str]:
    """Functions the test calls, plus (transitively) the public helpers they call."""
    todo = [n for n in entries if re.search(rf"\b{n}\(", test_src)]
    seen: list[str] = []
    while todo:
        name = todo.pop(0)
        if name not in seen:
            seen.append(name)
            todo.extend(sorted(deps.get(name, set())))
    return seen


@tool(min_scope="READ_ONLY", idempotent=True)
def submit_verdicts(verdicts: list[dict]) -> str:
    """Submit verdicts: [{"test": str, "verdict": "test_bug"|"source_bug"|"spec_gap",
    "quote": exact docstring words the verdict relies on, "reason": str}]."""
    VERDICTS.clear()
    VERDICTS.extend(v for v in verdicts if isinstance(v, dict))
    return f"received {len(VERDICTS)} verdicts"


@tool
def replace_test_function(test_name: str, new_source: str) -> str:
    """Replace one test function in the test file with new_source (a full def)."""
    key = test_key(test_name)
    old = function_source(STATE["test_path"], key) or ""
    broken = changes_documented_example(old, new_source, STATE["examples"])
    if broken is not None:
        # Guard enforced by code, not by the prompt: a docstring example is the spec.
        function, given, expected = broken
        GUARDED[key] = (
            f"docstring example {function}({given!r}) -> {expected!r} is the spec; "
            "the code does not satisfy it (fixer tried to change the expected value)"
        )
        return (
            f"rejected: {function}({given!r}) -> {expected!r} is a documented example "
            "and cannot be changed. Leave this test as it is."
        )
    missing = unresolved_imports(new_source)
    if missing:
        # Guard enforced by code: a fix must not break the import of the module under test (v6 grades run 3).
        return (
            f"rejected: cannot import {', '.join(missing)}. The file already imports the module "
            "under test at the top; use those names and do not add imports."
        )
    return replace_function(STATE["test_path"], key, new_source)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip(" .,:;'\"`").lower()


def is_grounded(verdict: dict[str, Any]) -> bool:
    """A test_bug/source_bug verdict must quote words that really are in the docstrings.

    Enforced by code: a model that invents spec text (e.g. "over 100.00" for a function
    documented as "100.00 or more") cannot get its verdict accepted.
    """
    kind = verdict.get("verdict")
    if kind == "spec_gap":
        return True
    if kind not in {"test_bug", "source_bug"}:
        return False
    quote = _norm(str(verdict.get("quote", "")))
    corpus = _norm(" ".join(STATE["spec_entries"].values()))
    return len(quote) >= 8 and quote in corpus


def settle(triage: dict[str, Any], verify: dict[str, Any]) -> dict[str, Any]:
    """Final verdict: grounded VERIFY wins, else grounded TRIAGE, else needs human review."""
    if verify and is_grounded(verify):
        return verify | {"triage_verdict": triage.get("verdict")}
    if triage and is_grounded(triage):
        return triage | {"note": "verifier verdict rejected: quote not in docstrings"}
    return {
        "verdict": "needs_review",
        "reason": "no verdict quoted the docstrings correctly; "
        f"triage said {triage.get('verdict')!r} ({triage.get('quote', '')!r}), "
        f"verifier said {verify.get('verdict')!r} ({verify.get('quote', '')!r})",
    }


def verdicts_from_text(text: str) -> None:
    """Fallback when the model answers in text: pull {"verdicts": [...]} out of it."""
    match = re.search(r'\{\s*"verdicts"', text)
    if match is None:
        return
    try:
        data, _ = json.JSONDecoder().raw_decode(text[match.start() :])
    except json.JSONDecodeError:
        return
    items = data.get("verdicts") if isinstance(data, dict) else None
    if isinstance(items, list):
        VERDICTS.clear()
        VERDICTS.extend(v for v in items if isinstance(v, dict))


@dataclass
class RunStats:
    agent_runs: int = 0
    refusals: int = 0
    rate_limits: int = 0
    network_retries: int = 0
    llm_calls: int = 0
    tokens: int = 0
    events: list[str] = field(default_factory=list)


def _as_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


@dataclass
class Report:
    module: str
    test_file: str
    passed: int
    failed: int
    fix_rounds: int
    source_bugs: list[dict[str, Any]]
    spec_gaps: list[dict[str, Any]]
    needs_review: list[dict[str, Any]]
    fixed_test_bugs: list[str]
    stats: RunStats
    elapsed_s: float
    first_draft: str = ""  # the test file as WRITE first produced it, before any FIX


def log(msg: str) -> None:
    print(msg, flush=True)


def redact(text: str) -> str:
    """Hide provider account ids that the SDK puts in error messages (finding F6)."""
    return re.sub(r"org_[A-Za-z0-9]+", "org_***", text)


def run_agent(
    stage: str,
    instructions: str,
    tools: list[Any],
    message: str,
    stats: RunStats,
    approval: Callable[[str, dict[str, Any], str], bool] | None = None,
    done: Callable[[], bool] = lambda: True,
    on_text: Callable[[str], None] | None = None,
) -> bool:
    """Run one agent step with retries until `done()` holds (checked by code, not the model)."""
    for attempt in range(1, MAX_AGENT_ATTEMPTS + 1):
        stats.agent_runs += 1
        try:
            with Agent(
                instructions=instructions,
                tools=tools,
                name=f"miniontest-{stage}",
                session_id=f"miniontest-{stage}-{uuid.uuid4().hex[:8]}",
            ) as agent:
                result = agent.run(
                    message, approval_callback=approval, timeout_seconds=240
                )
        except ProviderError as exc:
            if attempt == MAX_AGENT_ATTEMPTS:
                raise
            if exc.code == "RATE_LIMITED":
                stats.rate_limits += 1
                log(f"  [{stage}] rate limited; waiting {RATE_LIMIT_WAIT_S}s")
                time.sleep(RATE_LIMIT_WAIT_S)
                continue
            if any(m in str(exc).lower() for m in TRANSIENT_NETWORK_MARKERS):
                stats.network_retries += 1
                log(f"  [{stage}] network error; retrying in {NETWORK_WAIT_S}s")
                time.sleep(NETWORK_WAIT_S)
                continue
            raise
        meta = result.metadata or {}
        stats.llm_calls += _as_int(meta.get("llm_calls_count"))
        stats.tokens += _as_int(meta.get("total_tokens_used"))
        if on_text is not None and not done():
            on_text(result.text)
        if done():
            return True
        text = redact(result.text)
        if TASK_CONTEXT_REFUSAL in text:
            stats.refusals += 1
            stats.events.append(f"{stage}: task-context refusal (F5)")
            log(
                f"  [{stage}] SDK task-context refusal (F5); retry {attempt}/{MAX_AGENT_ATTEMPTS}"
            )
        else:
            stats.events.append(f"{stage}: stopped early: {text[:120]}")
            log(
                f"  [{stage}] agent stopped early: {text[:140]}; retry {attempt}/{MAX_AGENT_ATTEMPTS}"
            )
        time.sleep(RETRY_WAIT_S)
    return False


def parse_counts(output: str) -> tuple[int, int]:
    passed = re.search(r"(\d+) passed", output)
    failed = re.search(r"(\d+) failed", output)
    return (
        int(passed.group(1)) if passed else 0,
        int(failed.group(1)) if failed else 0,
    )


def parse_failure_blocks(output: str) -> dict[str, str]:
    """Split pytest --tb=short output into {test_key: traceback block}."""
    blocks: dict[str, str] = {}
    parts = re.split(r"^_{3,} (\S+) _{3,}$", output, flags=re.MULTILINE)
    for name, body in zip(parts[1::2], parts[2::2], strict=False):
        body = body.split("=" * 10)[0].strip()
        key = test_key(name)
        blocks[key] = (blocks[key] + "\n" + body) if key in blocks else body
    for name in re.findall(r"^FAILED \S+::(\S+)", output, flags=re.MULTILINE):
        blocks.setdefault(test_key(name), "(no traceback captured)")
    return blocks


def parse_collection_errors(output: str) -> dict[str, str]:
    """Tests that break collection, e.g. 'In test_x.py::test_a: function uses no argument'."""
    if "error during collection" not in output and "ERROR collecting" not in output:
        return {}
    found: dict[str, str] = {}
    for match in re.finditer(r"In \S+?::(\w+): ([^\n]+)", output):
        found[test_key(match.group(1))] = "COLLECTION ERROR: " + match.group(2)
    return found


def load_error_reason(output: str) -> str:
    """Short reason from a pytest collection error, e.g. 'TypeError: ...'."""
    errors = re.findall(r"^E\s+(.+)$", output, flags=re.MULTILINE)
    return (errors[-1] if errors else output.strip().splitlines()[-1])[:120]


def write_tests(
    source: Path,
    test_path: Path,
    stats: RunStats,
    approval: Callable[[str, dict[str, Any], str], bool],
    avoid: str = "",
) -> None:
    message = f"Write tests for {source.as_posix()}"
    if avoid:
        # one short line: long user messages trigger SDK refusals (F5)
        message += f". The previous file failed to load with: {avoid}"
    if not run_agent(
        "write",
        WRITE_INSTRUCTIONS,
        [read_spec, write_test_file],
        message,
        stats,
        approval=approval,
        done=test_path.exists,
    ):
        raise RuntimeError("the agent did not produce a test file")


def run_verdicts(
    stage: str, instructions: str, tests: list[str], stats: RunStats
) -> dict[str, dict[str, Any]]:
    """Ask an agent for one verdict per test; returns {test_key: verdict dict}."""
    VERDICTS.clear()
    wanted = set(tests)
    run_agent(
        stage,
        instructions,
        [get_failure, submit_verdicts],
        f"{stage.capitalize()} these tests: {', '.join(tests)}",
        stats,
        done=lambda: wanted <= {test_key(str(v.get("test", ""))) for v in VERDICTS},
        on_text=verdicts_from_text,
    )
    return {
        test_key(str(v.get("test", ""))): v
        for v in VERDICTS
        if test_key(str(v.get("test", ""))) in wanted
    }


def run_fix(
    tests: list[str] | dict[str, str],
    round_no: int,
    test_path: Path,
    stats: RunStats,
    approval: Callable[[str, dict[str, Any], str], bool],
) -> bool:
    names = list(tests)
    log(f"[3b]   FIX    round {round_no}: agent corrects {len(names)} test(s)")
    before = test_path.read_text(encoding="utf-8")
    return run_agent(
        "fix",
        FIX_INSTRUCTIONS,
        [get_failure, replace_test_function],
        f"Fix these wrong tests: {', '.join(names)}",
        stats,
        approval=approval,
        done=lambda: test_path.read_text(encoding="utf-8") != before,
    )


def test(source: Path, approval: Callable[[str, dict[str, Any], str], bool]) -> Report:
    started = time.monotonic()
    stats = RunStats()
    test_name = f"test_{source.stem}.py"
    test_path = TESTS_DIR / test_name
    if test_path.exists():
        test_path.unlink()
    STATE["test_path"] = test_path
    source_text = source.read_text(encoding="utf-8")
    STATE["spec_entries"] = extract_spec_entries(source_text)
    STATE["deps"] = extract_call_deps(source_text)
    STATE["examples"] = extract_examples(source_text)
    GUARDED.clear()

    log(
        f"[1/4] WRITE  agent reads the spec of {source.as_posix()} and drafts {test_name}"
    )
    write_tests(source, test_path, stats, approval)
    first_draft = test_path.read_text(encoding="utf-8")
    rewrites = 0

    fixed: list[str] = []
    source_bugs: list[dict[str, Any]] = []
    spec_gaps: list[dict[str, Any]] = []
    needs_review: list[dict[str, Any]] = []
    rounds = 0
    while True:
        log(f"[2/4] RUN    pytest tests/{test_name}")
        output = pytest_run(test_name)
        passed, failed = parse_counts(output)
        FAILURES.clear()
        FAILURES.update(parse_failure_blocks(output))
        broken = parse_collection_errors(output)
        failing = list(FAILURES)
        log(f"       -> {passed} passed, {failed} failed {failing or ''}")
        if broken and not failing:
            # The file does not even load: send the broken tests straight to FIX (no triage).
            log(
                f"       -> test file does not load; broken: {list(broken) or 'unknown'}"
            )
            if not broken or rounds >= MAX_FIX_ROUNDS:
                raise RuntimeError(
                    "generated test file does not load: " + output[-300:]
                )
            FAILURES.update(broken)
            rounds += 1
            changed = run_fix(broken, rounds, test_path, stats, approval)
            if changed:
                fixed.extend(t for t in broken if t not in fixed)
            continue
        if not failing and "error" in output.splitlines()[-1]:
            # Load error outside any test function: ask WRITE for a new file, once.
            reason = load_error_reason(output)
            if rewrites >= 1:
                raise RuntimeError("generated test file does not load: " + reason)
            rewrites += 1
            log(f"       -> test file does not load ({reason}); rewriting it")
            test_path.unlink()
            write_tests(source, test_path, stats, approval, avoid=reason)
            continue
        if not failing:
            break

        log(f"[3/4] TRIAGE agent classifies {len(failing)} failure(s)")
        verdicts = run_verdicts("triage", TRIAGE_INSTRUCTIONS, failing, stats)
        # Re-check every claimed source bug, and every verdict whose quote is not in the docstrings.
        claimed = [
            f
            for f in failing
            if verdicts.get(f, {}).get("verdict") == "source_bug"
            or not is_grounded(verdicts.get(f, {}))
        ]
        if claimed:
            log(f"[3a]   VERIFY second agent re-checks {len(claimed)} verdict(s)")
            checked = run_verdicts("verify", VERIFY_INSTRUCTIONS, claimed, stats)
            for f in claimed:
                verdicts[f] = settle(verdicts.get(f, {}), checked.get(f, {}))
        by_test = verdicts
        for f in failing:
            if f in GUARDED:  # protected docstring example: code decides, not the model
                by_test[f] = {
                    "verdict": "source_bug",
                    "reason": GUARDED[f],
                    "guard": True,
                }
                continue
            missing = documented_raise_missing(
                function_source(test_path, f) or "",
                FAILURES.get(f, ""),
                STATE["spec_entries"],
            )
            if missing is not None:  # documented exception not raised: code decides
                function, exception, sentence = missing
                by_test[f] = {
                    "verdict": "source_bug",
                    "quote": sentence,
                    "reason": f"{function} did not raise {exception}, but its docstring says: "
                    f"{sentence!r} (pytest: DID NOT RAISE)",
                    "guard": True,
                    "model_verdict": verdicts.get(f, {}).get("verdict"),
                }
        source_bugs = [
            by_test[f] | {"test": f}
            for f in failing
            if by_test.get(f, {}).get("verdict") == "source_bug"
        ]
        spec_gaps = [
            by_test[f] | {"test": f}
            for f in failing
            if by_test.get(f, {}).get("verdict") == "spec_gap"
        ]
        needs_review = [
            by_test[f] | {"test": f}
            for f in failing
            if by_test.get(f, {}).get("verdict") == "needs_review"
        ]
        test_bugs = [
            f for f in failing if by_test.get(f, {}).get("verdict") == "test_bug"
        ]
        for f in failing:
            v = by_test.get(f, {})
            log(
                f"       {f}: {v.get('verdict', 'NO VERDICT')} - {str(v.get('reason', ''))[:150]}"
            )

        if test_bugs and rounds >= MAX_FIX_ROUNDS:
            # Still failing after every fix round: never drop it silently from the report.
            needs_review += [
                by_test[f]
                | {
                    "test": f,
                    "verdict": "needs_review",
                    "reason": f"still failing after {rounds} fix rounds; the agents kept "
                    f"calling it a test bug ({str(by_test[f].get('reason', ''))[:120]})",
                }
                for f in test_bugs
            ]
            break
        if not test_bugs:
            break
        rounds += 1
        changed = run_fix(test_bugs, rounds, test_path, stats, approval)
        if changed:
            fixed.extend(t for t in test_bugs if t not in fixed)

    log("[4/4] REPORT")
    return Report(
        module=source.as_posix(),
        test_file=f"tests/{test_name}",
        passed=passed,
        failed=failed,
        fix_rounds=rounds,
        source_bugs=source_bugs,
        spec_gaps=spec_gaps,
        needs_review=needs_review,
        fixed_test_bugs=fixed,
        stats=stats,
        elapsed_s=time.monotonic() - started,
        first_draft=first_draft,
    )
