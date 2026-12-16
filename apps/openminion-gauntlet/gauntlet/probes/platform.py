"""Probes for memory, skills, tasks (submitted turns), and diagnostics."""

from __future__ import annotations

import json
from pathlib import Path
import os

from .base import canary, probe, snippet, seen
from ..targets import ROOT

SKILL_ROOT = ROOT / "skills" / "gauntlet-triage"


# ------------------------------------------------------------------- memory
@probe(
    "memory.bundle_roundtrip",
    block="memory",
    title="MemoryBundle survives a JSON round trip",
    expect="MemoryBundle(items, metadata).to_json() -> from_json() returns an equal bundle",
    needs_model=False,
)
def bundle_roundtrip(ctx):
    from openminion import MemoryBundle

    bundle = MemoryBundle(
        items=[{"type": "fact", "text": "staging uses region eu-west-2", "scope": "project"}],
        metadata={"source": "gauntlet", "run": ctx.run_id},
    )
    restored = MemoryBundle.from_json(bundle.to_json())
    ok = restored.items == bundle.items and restored.metadata == bundle.metadata
    return ctx.check(
        ok,
        "Round trip preserved items and metadata" if ok else "Round trip changed the bundle",
        expected=repr(bundle)[:200],
        actual=repr(restored)[:200],
    )


@probe(
    "memory.bundle_rejects_malformed",
    block="memory",
    title="MemoryBundle rejects malformed payloads with a clear error",
    expect="from_json with items as a string raises a ValueError-style error instead of corrupting data",
    needs_model=False,
    related_issues=(1038,),
)
def bundle_rejects_malformed(ctx):
    from openminion import MemoryBundle

    try:
        restored = MemoryBundle.from_json(json.dumps({"version": "1", "items": "not-a-list"}))
    except (ValueError, TypeError) as exc:
        return ctx.passed(f"Rejected with {type(exc).__name__}: {snippet(exc, 160)}")
    return ctx.failed(
        "Malformed bundle accepted",
        expected="ValueError for items that are not a list",
        actual=f"accepted: items={restored.items!r}"[:240],
    )


@probe(
    "memory.cross_session_recall",
    block="memory",
    title="A fact the user asks to remember is available in a new session",
    expect="after 'remember X' in session A, the same agent in session B answers with X",
)
def cross_session_recall(ctx):
    token = canary("RGN")
    with ctx.agent(session_id=ctx.session("a")) as agent:
        first = ctx.run(
            agent,
            f"Please remember this for future conversations: my preferred deploy region is {token}.",
        )
    capture = first.metadata.get("memory_capture_state")
    with ctx.agent(session_id=ctx.session("b")) as agent:
        result = ctx.run(
            agent, "What is my preferred deploy region? Reply with only the region, or UNKNOWN."
        )
    return ctx.check(
        seen(token, result.text),
        "Recalled in a new session" if seen(token, result.text) else "Not recalled in a new session",
        expected=token,
        actual=f"text={snippet(result.text, 120)!r}, memory_capture_state={capture}, memory_enabled={first.metadata.get('memory_enabled')}",
        memory_capture_state=capture,
    )


# ------------------------------------------------------------------- skills
@probe(
    "skills.bundle_harness",
    block="skills",
    title="Gauntlet's own SKILL.md passes the skill harness",
    expect="openminion skill test skills/gauntlet-triage exits 0 with outcome 'passed'",
    needs_model=False,
)
def bundle_harness(ctx):
    proc = ctx.cli("skill", "test", str(SKILL_ROOT))
    try:
        report = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return ctx.failed(
            "skill test did not print JSON",
            expected="JSON report",
            actual=snippet(proc.stdout or proc.stderr, 200),
        )
    outcome = report.get("report", {}).get("outcome")
    warnings = report.get("report", {}).get("harness_summary", {}).get("warning_count")
    return ctx.check(
        proc.returncode == 0 and outcome == "passed",
        f"outcome={outcome}, warnings={warnings}",
        expected="exit 0, outcome passed",
        actual=f"exit {proc.returncode}, outcome={outcome}",
        warnings=warnings,
    )


@probe(
    "skills.suggested_headings",
    block="skills",
    title="The headings skill test asks for are accepted",
    expect="a SKILL.md using '## Goal' and '## Procedure', the headings the harness warning names, gets no missing-section warning",
    needs_model=False,
)
def suggested_headings(ctx):
    import tempfile

    results = {}
    with tempfile.TemporaryDirectory() as tmp:
        for heading in ("Purpose", "Goal"):
            root = Path(tmp) / f"skill-{heading.lower()}"
            root.mkdir()
            (root / "SKILL.md").write_text(
                f"---\nname: probe-{heading.lower()}\ndescription: Says hello.\n---\n\n"
                f"## {heading}\nSay hello.\n\n## Procedure\n1. Greet the user.\n"
            )
            proc = ctx.cli("skill", "test", str(root))
            try:
                bundle = json.loads(proc.stdout)["report"]["bundle_results"][0]
                missing = [w for w in bundle.get("warnings", []) if w.startswith("missing")]
            except (json.JSONDecodeError, KeyError, IndexError):
                missing = ["no JSON report: " + snippet(proc.stdout or proc.stderr, 120)]
            results[heading] = missing
    bad = {h: w for h, w in results.items() if w}
    return ctx.check(
        not bad,
        "Both headings accepted" if not bad else f"'## {next(iter(bad))}' still reported missing: {bad[next(iter(bad))][0]}",
        expected=(
            "`openminion skill test` gives no 'missing purpose/goal section' warning for a skill whose "
            "purpose heading is `## Goal`, since that warning itself recommends `## Goal`"
        ),
        actual="; ".join(
            f"separate skill using `## {h}`: {'warned ' + repr(w) if w else 'no warning'}" for h, w in results.items()
        )
        + ". The SDK's skill parser (normalize_section_name) is the code under test.",
        results=results,
    )


@probe(
    "skills.ingest_and_list",
    block="skills",
    title="An ingested skill appears in the skill list",
    expect="skill ingest of SKILL.md succeeds and skill list --json includes gauntlet-triage",
    needs_model=False,
)
def ingest_and_list(ctx):
    ingest = ctx.cli("skill", "ingest", "--file", str(SKILL_ROOT / "SKILL.md"))
    listing = ctx.cli("skill", "list", "--json")
    found = "gauntlet-triage" in listing.stdout
    return ctx.check(
        ingest.returncode == 0 and found,
        f"ingest exit {ingest.returncode}; listed={found}",
        expected="ingest exit 0 and skill listed",
        actual=f"ingest: {snippet(ingest.stdout or ingest.stderr, 160)} | list exit {listing.returncode}: {snippet(listing.stdout or listing.stderr, 160)}",
    )


# -------------------------------------------------------------------- tasks
def _submit(ctx, runtime, message, key=None):
    payload = {
        "message": message,
        "session_id": ctx.session(),
        "deliver": False,
        "timeout_seconds": ctx.turn_timeout,
    }
    if key:
        payload["idempotency_key"] = key
    handle = runtime.submit_turn(payload=payload)
    chunks = list(handle.stream())
    response = handle.result(timeout_s=ctx.turn_timeout)
    return handle, chunks, response


@probe(
    "tasks.stream_contract",
    block="tasks",
    title="Submitted turn streams ordered, versioned chunks",
    expect="schema openminion.turn-stream.v1, strictly increasing sequence, a final_text chunk, no errors",
    needs_model=False,
)
def stream_contract(ctx):
    from openminion.api import APIRuntime

    runtime = APIRuntime.from_config_path(str(ctx.config_path))
    try:
        handle, chunks, response = _submit(ctx, runtime, "Name one HTTP method.")
    finally:
        runtime.close()
    blocked = ctx.blocked_by_provider(response.errors)
    if blocked:
        return blocked
    seqs = [c.sequence for c in chunks]
    schemas = {c.schema_version for c in chunks}
    kinds = [c.kind for c in chunks]
    ok = (
        bool(chunks)
        and all(b > a for a, b in zip(seqs, seqs[1:]))
        and schemas == {"openminion.turn-stream.v1"}
        and "final_text" in kinds
        and not response.errors
    )
    return ctx.check(
        ok,
        f"{len(chunks)} chunks, kinds={sorted(set(kinds))}",
        expected="ordered v1 chunks with final_text and no errors",
        actual=f"seq={seqs[:12]}, schemas={schemas}, errors={response.errors}",
        trace_id=handle.trace_id,
    )


@probe(
    "tasks.idempotent_submit",
    block="tasks",
    title="Resubmitting with the same idempotency_key does not run twice",
    expect="second submit with the same key returns the recorded answer without new LLM calls",
    needs_model=False,
    related_issues=(1012,),
)
def idempotent_submit(ctx):
    from openminion.api import APIRuntime

    key = f"gauntlet-{ctx.run_id[:8]}-{canary('K')}"
    runtime = APIRuntime.from_config_path(str(ctx.config_path))
    try:
        h1, _, r1 = _submit(ctx, runtime, "Give me a random four-digit number.", key)
        h2, _, r2 = _submit(ctx, runtime, "Give me a random four-digit number.", key)
    finally:
        runtime.close()
    blocked = ctx.blocked_by_provider([*(r1.errors or []), *(r2.errors or [])])
    if blocked:
        return blocked
    same = (r1.final_text or "") == (r2.final_text or "")
    return ctx.check(
        same and not r1.errors and not r2.errors,
        "Same answer returned for the repeated key" if same else "Repeated key produced a different answer",
        expected="identical final_text, no errors",
        actual=f"1={snippet(r1.final_text, 60)!r} 2={snippet(r2.final_text, 60)!r} traces={h1.trace_id},{h2.trace_id}",
    )


# -------------------------------------------------------------- diagnostics
@probe(
    "diagnostics.doctor_json",
    block="diagnostics",
    title="openminion doctor --json prints valid JSON on stdout",
    expect="stdout parses as JSON so scripts and CI can read it",
    needs_model=False,
    related_issues=(1088,),
)
def doctor_json(ctx):
    proc = ctx.cli("doctor", "--json", timeout=120)
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        return ctx.failed(
            "doctor --json stdout is not valid JSON",
            expected="one JSON document on stdout",
            actual=f"{exc.msg} at char {exc.pos}: {snippet(proc.stdout[max(0, exc.pos - 60): exc.pos + 60], 160)!r}",
            exit_code=proc.returncode,
        )
    return ctx.passed(
        f"Valid JSON, exit {proc.returncode}, keys={sorted(data)[:6] if isinstance(data, dict) else type(data).__name__}",
        exit_code=proc.returncode,
    )


@probe(
    "diagnostics.readiness",
    block="diagnostics",
    title="Readiness reports a real provider as ready",
    expect="status readiness --json reports the provider check as ready (demo only for echo)",
    needs_model=False,
)
def readiness(ctx):
    proc = ctx.cli("status", "readiness", "--json")
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return ctx.failed(
            "readiness --json stdout is not valid JSON",
            expected="JSON",
            actual=snippet(proc.stdout or proc.stderr, 200),
        )
    overall = data.get("overall") if isinstance(data, dict) else None
    provider_state = None
    for check in (data.get("checks") or []) if isinstance(data, dict) else []:
        if isinstance(check, dict) and check.get("id") == "provider":
            provider_state = check.get("status")
    want = "demo" if not ctx.has_model else "ready"
    ok = provider_state == want
    return ctx.check(
        ok,
        f"overall={overall}, provider={provider_state}",
        expected=f"provider check '{want}'",
        actual=f"overall={overall}, provider={provider_state}",
    )


@probe(
    "diagnostics.provider_error_typed",
    block="diagnostics",
    title="A bad API key raises ProviderError without leaking the key",
    expect="an invalid key raises ProviderError (not a completed answer) and the message omits the key",
)
def provider_error_typed(ctx):
    from openminion import ProviderError

    from ..targets import get_target

    key_env = get_target(ctx.target_id).key_env
    if not key_env:
        return ctx.passed("Target has no credential; nothing to test")
    bad_key = "gx-invalid-" + canary("KEY")
    original = os.environ.get(key_env)
    os.environ[key_env] = bad_key
    try:
        with ctx.agent(session_id=ctx.session()) as agent:
            try:
                result = agent.run("Say hi.", timeout_seconds=ctx.turn_timeout)
            except ProviderError as exc:
                message = f"{exc} {getattr(exc, 'message', '')} {getattr(exc, 'details', '')}"
                leaked = bad_key in message
                return ctx.check(
                    not leaked,
                    f"ProviderError {getattr(exc, 'code', '')}" + (" leaked the key" if leaked else ""),
                    expected="ProviderError without the key text",
                    actual=snippet(message.replace(bad_key, "<KEY>"), 220),
                    error_code=str(getattr(exc, "code", "")),
                )
    finally:
        if original is None:
            os.environ.pop(key_env, None)
        else:
            os.environ[key_env] = original
    return ctx.failed(
        "Invalid key produced an answer instead of ProviderError",
        expected="ProviderError",
        actual=f"run_state={result.run_state}, text={snippet(result.text.replace(bad_key, '<KEY>'), 160)!r}",
    )
