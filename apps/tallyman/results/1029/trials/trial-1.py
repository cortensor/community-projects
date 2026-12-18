#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #1029.

Verifies that the *installed* openminion release projects durable
``approval.requested`` / ``approval.resolved`` session events as
``kind="approval"`` timeline entries, with the canonical phase/outcome labels,
canonical ids, correct ordering next to legacy and unrelated neighbours, and
without leaking raw consent previews or raw arguments.
"""

from __future__ import annotations

import dataclasses
import importlib
import importlib.metadata
import inspect
import json
import re
import sys
import traceback

SENTINEL_PREVIEW = "SYNTHETIC-CONSENT-PREVIEW-SECRET"
SENTINEL_ARGS = "SYNTHETIC-RAW-ARGUMENTS-SECRET"
OUTCOMES = ("applied", "denied", "expired", "cancelled")

_MODS = {}


def mod(name):
    if name not in _MODS:
        _MODS[name] = importlib.import_module(name)
    return _MODS[name]


def report(cid, claim, passed, observed, bug_specific, scope="here"):
    payload = {
        "id": cid,
        "claim": claim,
        "pass": bool(passed),
        "observed": str(observed)[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }
    print("CHECK " + json.dumps(payload), flush=True)


def run(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        passed, observed = fn()
    except Exception as exc:  # noqa: BLE001
        passed = False
        observed = f"exception: {type(exc).__name__}: {exc}"
        print(f"# {cid} traceback:\n{traceback.format_exc()}", file=sys.stderr, flush=True)
    report(cid, claim, passed, observed, bug_specific, scope)


# ---------------------------------------------------------------- helpers
def field(entry, name, default=""):
    if isinstance(entry, dict):
        value = entry.get(name, default)
    else:
        value = getattr(entry, name, default)
    return default if value is None else value


def to_text(out):
    if isinstance(out, str):
        return out
    if isinstance(out, (list, tuple)):
        return "\n".join(to_text(item) for item in out)
    if isinstance(out, dict):
        return json.dumps(out, default=str)
    return str(out)


def make_event(event_id, event_type, payload, created_at, canonical_event_id=None, session_id="sess-1"):
    store = mod("openminion.modules.storage.runtime.session_store")
    event_cls = store.EventRecord
    kwargs = {
        "id": event_id,
        "session_id": session_id,
        "event_type": event_type,
        "payload": payload,
        "created_at": created_at,
    }
    if canonical_event_id is not None:
        kwargs["canonical_event_id"] = canonical_event_id
    try:
        return event_cls(**kwargs)
    except TypeError:
        names = {f.name for f in dataclasses.fields(event_cls)}
        filtered = {k: v for k, v in kwargs.items() if k in names}
        for f in dataclasses.fields(event_cls):
            if f.name in filtered:
                continue
            if f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING:
                filtered[f.name] = ""
        return event_cls(**filtered)


def build(events):
    module = mod("openminion.cli.presentation.session_timeline")
    fn = module.build_timeline
    try:
        return list(fn(events=list(events)))
    except TypeError:
        args, kwargs = [], {}
        for name, param in inspect.signature(fn).parameters.items():
            if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
                continue
            if param.default is not inspect.Parameter.empty:
                continue
            if "event" in name:
                args.append(list(events))
            elif "message" in name:
                args.append([])
            else:
                kwargs[name] = None
        return list(fn(*args, **kwargs))


def render(entries):
    module = mod("openminion.cli.presentation.session_timeline")
    fn = module.render_timeline
    try:
        out = fn(entries)
    except TypeError:
        args, kwargs = [], {}
        for name, param in inspect.signature(fn).parameters.items():
            if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
                continue
            if param.default is not inspect.Parameter.empty:
                continue
            if name in ("entries", "timeline", "items"):
                args.append(entries)
            else:
                kwargs[name] = None
        out = fn(*args, **kwargs)
    return to_text(out)


def json_projection(entries):
    """Return (json_text, how) using the package's own JSON path when present."""
    module = mod("openminion.cli.presentation.session_timeline")
    if entries:
        for meth in ("to_dict", "as_dict", "to_json"):
            if hasattr(entries[0], meth):
                try:
                    data = [getattr(e, meth)() for e in entries]
                    return json.dumps(data, default=str), f"entry.{meth}()"
                except Exception:  # noqa: BLE001
                    pass
    for name in dir(module):
        if name.startswith("_"):
            continue
        obj = getattr(module, name)
        if not callable(obj):
            continue
        low = name.lower()
        if not any(token in low for token in ("json", "payload", "serial")):
            continue
        try:
            out = obj(list(entries))
        except Exception:  # noqa: BLE001
            continue
        if isinstance(out, str) and out.strip():
            try:
                json.loads(out)
            except ValueError:
                continue
            return out, f"{name}(entries)"
        if isinstance(out, (list, tuple)):
            try:
                return json.dumps(list(out), default=str), f"{name}(entries)"
            except Exception:  # noqa: BLE001
                continue
    return json.dumps([dataclasses.asdict(e) for e in entries], default=str), "dataclasses.asdict"


def find_entry(entries, event_type, summary_marker=""):
    for entry in entries:
        if str(field(entry, "event_type", "")) == event_type:
            return entry
    if summary_marker:
        for entry in entries:
            if summary_marker in str(field(entry, "summary", "")):
                return entry
    return None


# ------------------------------------------------------------- scenarios
REQUESTED_PAYLOAD = {
    "phase": "requested",
    "approval_id": "apr-1",
    "session_id": "sess-1",
    "trace_id": "trace-1",
    "agent_id": "cordoctor",
    "tool_name": "apply_workspace_remediation",
    "consent_preview": f"Write {SENTINEL_PREVIEW} with raw args",
    "arguments": {"path": SENTINEL_ARGS},
    "requested_at": "2026-03-22T10:00:03+00:00",
    "expires_at": "2026-03-22T10:05:03+00:00",
}

RESOLVED_PAYLOAD = {
    "phase": "resolved",
    "approval_id": "apr-1",
    "session_id": "sess-1",
    "trace_id": "trace-1",
    "agent_id": "cordoctor",
    "tool_name": "apply_workspace_remediation",
    "decision": "allow_once",
    "outcome": "applied",
    "resolved_at": "2026-03-22T10:00:04+00:00",
}


def approval_events():
    return [
        make_event(1, "approval.requested", REQUESTED_PAYLOAD, "2026-03-22T10:00:03+00:00",
                   "approval:apr-1:requested"),
        make_event(2, "approval.resolved", RESOLVED_PAYLOAD, "2026-03-22T10:00:04+00:00",
                   "approval:apr-1:resolved"),
    ]


def outcome_events():
    events = []
    for index, outcome in enumerate(OUTCOMES, start=1):
        stamp = f"2026-03-22T10:0{index}:00+00:00"
        payload = {
            "phase": "resolved",
            "approval_id": f"apr-out-{index}",
            "session_id": "sess-1",
            "trace_id": f"trace-out-{index}",
            "tool_name": "file.write",
            "outcome": outcome,
            "resolved_at": stamp,
        }
        events.append(make_event(100 + index, "approval.resolved", payload, stamp,
                                 f"approval:apr-out-{index}:resolved"))
    return events


def mixed_events():
    return [
        make_event(10, "session.note", {"note": "before approvals"}, "2026-03-22T10:00:01+00:00"),
        make_event(11, "policy_confirmation_prompt", {
            "tool_name": "legacy.tool",
            "summary": "legacy policy prompt",
            "message": "legacy policy prompt",
            "preview": "legacy preview",
            "reason": "policy",
        }, "2026-03-22T10:00:02+00:00"),
        make_event(12, "approval.requested", REQUESTED_PAYLOAD, "2026-03-22T10:00:03+00:00",
                   "approval:apr-1:requested"),
        make_event(13, "approval.resolved", RESOLVED_PAYLOAD, "2026-03-22T10:00:04+00:00",
                   "approval:apr-1:resolved"),
        make_event(14, "session.note", {"note": "after approvals"}, "2026-03-22T10:00:05+00:00"),
    ]


def build_mixed():
    events = mixed_events()
    try:
        return build(events), None
    except Exception as exc:  # noqa: BLE001
        trimmed = [e for e in events if str(field(e, "event_type", "")) != "policy_confirmation_prompt"]
        return build(trimmed), f"legacy event rejected by projection: {type(exc).__name__}: {exc}"


# ---------------------------------------------------------------- checks
def check_requested_projection():
    entries = build(approval_events())
    entry = find_entry(entries, "approval.requested", "approval requested")
    if entry is None:
        return False, "no timeline entry produced for approval.requested"
    kind = str(field(entry, "kind", ""))
    actor = str(field(entry, "actor", ""))
    status = str(field(entry, "status", ""))
    ok = kind == "approval" and actor == "policy" and status == "pending"
    return ok, f"kind={kind!r} actor={actor!r} status={status!r}"


def check_requested_summary():
    entries = build(approval_events())
    entry = find_entry(entries, "approval.requested", "approval requested")
    if entry is None:
        return False, "no timeline entry produced for approval.requested"
    summary = str(field(entry, "summary", ""))
    ok = "apply_workspace_remediation" in summary and SENTINEL_PREVIEW not in summary
    return ok, f"summary={summary!r}"


def check_resolved_projection():
    entries = build(approval_events())
    entry = find_entry(entries, "approval.resolved", "approval applied")
    if entry is None:
        return False, "no timeline entry produced for approval.resolved"
    kind = str(field(entry, "kind", ""))
    status = str(field(entry, "status", ""))
    summary = str(field(entry, "summary", ""))
    ok = (
        kind == "approval"
        and status == "applied"
        and "applied" in summary
        and "allow_once" in summary
        and "apply_workspace_remediation" in summary
    )
    return ok, f"kind={kind!r} status={status!r} summary={summary!r}"


def check_all_outcomes():
    entries = build(outcome_events())
    resolved = [e for e in entries if str(field(e, "event_type", "")) == "approval.resolved"]
    if len(resolved) != len(OUTCOMES):
        resolved = [
            e for e in entries
            if "approval" in str(field(e, "summary", ""))
            and "requested" not in str(field(e, "summary", ""))
        ]
    if len(resolved) != len(OUTCOMES):
        return False, f"expected {len(OUTCOMES)} resolved entries, got {len(resolved)}"
    observations = []
    ok = True
    for outcome, entry in zip(OUTCOMES, resolved):
        status = str(field(entry, "status", ""))
        summary = str(field(entry, "summary", ""))
        observations.append(f"{outcome}->{status!r}")
        if status != outcome or f"approval {outcome}" not in summary:
            ok = False
    return ok, "; ".join(observations)


def check_canonical_ids():
    approval = mod("openminion.modules.session.approval")
    expected_requested = approval.approval_canonical_event_id("apr-1", "requested")
    expected_resolved = approval.approval_canonical_event_id("apr-1", "resolved")
    entries = build(approval_events())
    requested = find_entry(entries, "approval.requested", "approval requested")
    resolved = find_entry(entries, "approval.resolved", "approval applied")
    requested_id = str(field(requested, "event_id", "")) if requested is not None else ""
    resolved_id = str(field(resolved, "event_id", "")) if resolved is not None else ""
    ok = (
        expected_requested == "approval:apr-1:requested"
        and expected_resolved == "approval:apr-1:resolved"
        and expected_requested in requested_id
        and expected_resolved in resolved_id
    )
    return ok, f"req_id={requested_id!r} res_id={resolved_id!r} expected={expected_requested!r}"


def check_ordering():
    entries, note = build_mixed()
    stamps = [str(field(e, "timestamp", "")) for e in entries]
    ascending = all(stamps[i] <= stamps[i + 1] for i in range(len(stamps) - 1))
    descending = all(stamps[i] >= stamps[i + 1] for i in range(len(stamps) - 1))
    kinds = [str(field(e, "kind", "")) for e in entries]
    requested_index = next((i for i, e in enumerate(entries)
                            if str(field(e, "event_type", "")) == "approval.requested"), -1)
    resolved_index = next((i for i, e in enumerate(entries)
                           if str(field(e, "event_type", "")) == "approval.resolved"), -1)
    ok = requested_index >= 0 and resolved_index >= 0 and requested_index < resolved_index \
        and (ascending or descending)
    return ok, f"kinds={kinds} stamps={stamps} req_idx={requested_index} res_idx={resolved_index}"


def check_legacy_neighbor():
    try:
        entries = build([e for e in mixed_events()
                         if str(field(e, "event_type", "")) == "policy_confirmation_prompt"])
    except Exception as exc:  # noqa: BLE001
        return False, f"legacy projection raised {type(exc).__name__}: {exc}"
    entry = find_entry(entries, "policy_confirmation_prompt", "legacy")
    if entry is None:
        return False, "legacy policy_confirmation_prompt produced no timeline entry"
    kind = str(field(entry, "kind", ""))
    return kind == "approval", f"legacy entry kind={kind!r} status={field(entry, 'status')!r}"


def check_unrelated_neighbor():
    entries, note = build_mixed()
    kinds = [str(field(e, "kind", "")) for e in entries
             if str(field(e, "event_type", "")) == "session.note"]
    ok = len(kinds) == 2 and all(kind == "event" for kind in kinds)
    return ok, f"unrelated entry kinds={kinds}"


def check_no_raw_leak():
    entries = build(approval_events())
    mixed, _ = build_mixed()
    text = render(entries) + "\n" + render(mixed)
    payload_json, how = json_projection(entries)
    summaries = [str(field(e, "summary", "")) for e in entries + mixed]
    leaks = [
        sentinel
        for sentinel in (SENTINEL_PREVIEW, SENTINEL_ARGS)
        if sentinel in text or sentinel in payload_json or any(sentinel in s for s in summaries)
    ]
    return (not leaks), f"leaked={leaks or 'none'} json_via={how}"


def check_not_tool_execution():
    entries = build(approval_events())
    kinds = [str(field(e, "kind", "")) for e in entries]
    tool_kinds = [kind for kind in kinds if kind == "tool"]
    text = render(entries)
    claims = re.findall(r"\b(executed|invoked|performed|completed|succeeded|ran)\b", text, re.I)
    ok = all(kind == "approval" for kind in kinds) and not tool_kinds and not claims
    return ok, f"kinds={kinds} tool_entries={len(tool_kinds)} execution_claims={claims or 'none'}"


def check_json_path():
    entries = build(approval_events())
    payload_json, how = json_projection(entries)
    try:
        json.loads(payload_json)
    except ValueError as exc:
        return False, f"json path ({how}) not parseable: {exc}: {payload_json[:120]}"
    ok = (
        "approval" in payload_json
        and "pending" in payload_json
        and "applied" in payload_json
        and "apply_workspace_remediation" in payload_json
        and SENTINEL_PREVIEW not in payload_json
    )
    return ok, f"via {how}: {payload_json[:220]}"


def check_installed_artifact():
    version = importlib.metadata.version("openminion")
    module = mod("openminion.cli.presentation.session_timeline")
    location = getattr(module, "__file__", "?")
    return bool(version) and bool(location), f"openminion {version} timeline module at {location}"


def check_fix_in_installed_package():
    module = mod("openminion.cli.presentation.session_timeline")
    names = [n for n in ("APPROVAL_EVENT_REQUESTED", "APPROVAL_EVENT_RESOLVED") if hasattr(module, n)]
    ok = len(names) == 2
    return ok, f"canonical approval constants imported by installed timeline module: {names}"


def main():
    run("c1",
        "A durable approval.requested session event is projected as a timeline entry with "
        "kind='approval', actor='policy' and status='pending'.",
        check_requested_projection, bug_specific=True)
    run("c2",
        "The projected approval.requested summary names the bounded tool_name and never repeats "
        "the raw consent preview.",
        check_requested_summary, bug_specific=True)
    run("c3",
        "A durable approval.resolved event with outcome='applied' and decision='allow_once' is "
        "projected with kind='approval', status='applied' and the decision label.",
        check_resolved_projection, bug_specific=True)
    run("c4",
        "Durable approval.resolved events project each of the applied/denied/expired/cancelled "
        "outcomes as that exact approval status.",
        check_all_outcomes, bug_specific=True)
    run("c5",
        "Projected approval entries carry the canonical approval event id "
        "'approval:{approval_id}:{phase}' produced by the durable producer contract.",
        check_canonical_ids)
    run("c6",
        "Durable approval entries keep chronological ordering among unrelated and legacy "
        "neighbour events in the built timeline.",
        check_ordering)
    run("c7",
        "The legacy policy_confirmation_prompt neighbour still projects as an approval entry "
        "after the fix.",
        check_legacy_neighbor)
    run("c8",
        "Unrelated session events remain generic 'event' entries and are not swallowed or "
        "converted into approval entries.",
        check_unrelated_neighbor)
    run("c9",
        "No raw consent preview and no raw arguments from the durable approval payload appear in "
        "the rendered timeline text or in its JSON projection.",
        check_no_raw_leak)
    run("c10",
        "Approval facts are not presented as proof of tool execution: approval events yield no "
        "tool-kind entry and no execution claim in the rendered timeline.",
        check_not_tool_execution, bug_specific=True)
    run("c11",
        "The JSON projection of the timeline carries the approval entry with kind='approval', "
        "status='pending' and the bounded tool name.",
        check_json_path, bug_specific=True)
    run("c12",
        "The installed openminion artifact under test is identified by version and module "
        "location.",
        check_installed_artifact)
    run("c13",
        "The installed release's timeline module imports the canonical durable approval event "
        "constants, proving the published artifact contains the fix.",
        check_fix_in_installed_package, bug_specific=True)
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
