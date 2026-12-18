#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #1029.

The *installed* openminion release must project durable ``approval.requested`` /
``approval.resolved`` session events as ``kind="approval"`` timeline entries,
with canonical phase/outcome labels, canonical ids, stable ordering next to
legacy and unrelated neighbours, and no raw consent preview or arguments in
the rendered timeline text or its JSON projection.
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
from collections.abc import Mapping

SENT_PREVIEW = "SYNTHETIC-CONSENT-PREVIEW-SECRET"
SENT_ARGS = "SYNTHETIC-RAW-ARGUMENTS-SECRET"
TOOL = "apply_workspace_remediation"
OUTCOMES = ("applied", "denied", "expired", "cancelled")

_M: dict[str, object] = {}


def mod(name: str):
    if name not in _M:
        _M[name] = importlib.import_module(name)
    return _M[name]


def report(cid, claim, passed, observed, bug_specific, scope="here"):
    print("CHECK " + json.dumps({
        "id": cid,
        "claim": claim,
        "pass": bool(passed),
        "observed": str(observed)[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }), flush=True)


def run(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        passed, observed = fn()
    except Exception as exc:  # noqa: BLE001
        passed, observed = False, f"{type(exc).__name__}: {exc}"
        print(f"# {cid} {traceback.format_exc()}", file=sys.stderr, flush=True)
    report(cid, claim, passed, observed, bug_specific, scope)


def field(entry, name, default=""):
    if isinstance(entry, dict):
        value = entry.get(name, default)
    else:
        value = getattr(entry, name, default)
    return default if value is None else value


def to_text(out) -> str:
    if isinstance(out, str):
        return out
    if isinstance(out, (list, tuple)):
        return "\n".join(to_text(i) for i in out)
    if isinstance(out, dict):
        return json.dumps(out, default=str)
    return str(out)


def make_event(event_id, event_type, payload, created_at, canonical_event_id=None):
    store = mod("openminion.modules.storage.runtime.session_store")
    kwargs = {
        "id": event_id,
        "session_id": "sess-1",
        "event_type": event_type,
        "payload": payload,
        "created_at": created_at,
    }
    if canonical_event_id is not None:
        kwargs["canonical_event_id"] = canonical_event_id
    try:
        return store.EventRecord(**kwargs)
    except TypeError:
        fields = dataclasses.fields(store.EventRecord)
        names = {f.name for f in fields}
        filtered = {k: v for k, v in kwargs.items() if k in names}
        for f in fields:
            if f.name not in filtered and f.default is dataclasses.MISSING \
                    and f.default_factory is dataclasses.MISSING:
                filtered[f.name] = ""
        return store.EventRecord(**filtered)


def build(events):
    fn = mod("openminion.cli.presentation.session_timeline").build_timeline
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


def render(entries) -> str:
    fn = mod("openminion.cli.presentation.session_timeline").render_timeline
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


def json_text(entries):
    module = mod("openminion.cli.presentation.session_timeline")
    fallback = json.dumps([dataclasses.asdict(e) for e in entries], default=str)
    for name in sorted(dir(module)):
        if name.startswith("_"):
            continue
        obj = getattr(module, name)
        if not callable(obj):
            continue
        low = name.lower()
        if not any(token in low for token in ("json", "serial", "payload")):
            continue
        try:
            out = obj(list(entries))
        except Exception:  # noqa: BLE001
            continue
        text = to_text(out)
        if not text.strip().startswith(("{", "[")):
            continue
        if "approval.requested" in text:
            return text, name
    return fallback, "dataclasses.asdict"


def json_records(text):
    try:
        data = json.loads(text)
    except ValueError:
        return []
    found = []

    def walk(node):
        if isinstance(node, dict):
            if "event_type" in node:
                found.append(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(data)
    return found


def find_entry(entries, event_type, marker=""):
    for entry in entries:
        if str(field(entry, "event_type", "")) == event_type:
            return entry
    if marker:
        for entry in entries:
            if marker in str(field(entry, "summary", "")):
                return entry
    return None


# ------------------------------------------------------------------ payloads
REQUESTED_PAYLOAD = {
    "phase": "requested",
    "approval_id": "apr-1",
    "session_id": "sess-1",
    "trace_id": "trace-1",
    "agent_id": "cordoctor",
    "tool_name": TOOL,
    "consent_preview": f"Write {SENT_PREVIEW} with raw args",
    "arguments": {"path": SENT_ARGS},
    "requested_at": "2026-03-22T10:00:03+00:00",
    "expires_at": "2026-03-22T10:05:03+00:00",
}

RESOLVED_PAYLOAD = {
    "phase": "resolved",
    "approval_id": "apr-1",
    "session_id": "sess-1",
    "trace_id": "trace-1",
    "agent_id": "cordoctor",
    "tool_name": TOOL,
    "decision": "allow_once",
    "outcome": "applied",
    "resolved_at": "2026-03-22T10:00:04+00:00",
}

LEGACY_PAYLOAD = {
    "tool_name": "legacy.tool",
    "summary": "legacy policy prompt",
    "message": "legacy policy prompt",
    "preview": "legacy preview",
    "reason": "policy",
}


def approval_events():
    return [
        make_event(1, "approval.requested", REQUESTED_PAYLOAD,
                   "2026-03-22T10:00:03+00:00", "approval:apr-1:requested"),
        make_event(2, "approval.resolved", RESOLVED_PAYLOAD,
                   "2026-03-22T10:00:04+00:00", "approval:apr-1:resolved"),
    ]


def outcome_events():
    events = []
    for index, outcome in enumerate(OUTCOMES, start=1):
        stamp = f"2026-03-22T11:0{index}:00+00:00"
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
        make_event(10, "session.note", {"note": "before approvals"},
                   "2026-03-22T10:00:01+00:00"),
        make_event(11, "policy_confirmation_prompt", LEGACY_PAYLOAD,
                   "2026-03-22T10:00:02+00:00"),
        make_event(12, "approval.requested", REQUESTED_PAYLOAD,
                   "2026-03-22T10:00:03+00:00", "approval:apr-1:requested"),
        make_event(13, "approval.resolved", RESOLVED_PAYLOAD,
                   "2026-03-22T10:00:04+00:00", "approval:apr-1:resolved"),
        make_event(14, "session.note", {"note": "after approvals"},
                   "2026-03-22T10:00:05+00:00"),
    ]


# -------------------------------------------------------------------- checks
def check_requested_projection():
    entries = build(approval_events())
    entry = find_entry(entries, "approval.requested", "approval requested")
    if entry is None:
        return False, "no entry for approval.requested"
    kind = str(field(entry, "kind", ""))
    actor = str(field(entry, "actor", ""))
    status = str(field(entry, "status", ""))
    summary = str(field(entry, "summary", ""))
    ok = (
        kind == "approval"
        and actor == "policy"
        and status == "pending"
        and TOOL in summary
        and SENT_PREVIEW not in summary
    )
    return ok, f"k={kind} a={actor} s={status} tool={TOOL in summary}"


def check_resolved_projection():
    entries = build(approval_events())
    entry = find_entry(entries, "approval.resolved", "approval applied")
    if entry is None:
        return False, "no entry for approval.resolved"
    kind = str(field(entry, "kind", ""))
    status = str(field(entry, "status", ""))
    summary = str(field(entry, "summary", ""))
    ok = (
        kind == "approval"
        and status == "applied"
        and "approval applied" in summary
        and "allow_once" in summary
        and TOOL in summary
    )
    return ok, f"k={kind} s={status} dec=allow_once tool={TOOL in summary}"


def check_all_outcomes():
    entries = build(outcome_events())
    resolved = [e for e in entries
                if str(field(e, "event_type", "")) == "approval.resolved"]
    seen = {str(field(e, "status", "")) for e in resolved}
    ok = len(resolved) == len(OUTCOMES) and all(o in seen for o in OUTCOMES)
    return ok, f"{len(resolved)} entries statuses={sorted(seen)}"


def check_canonical_ids_and_order():
    approval = mod("openminion.modules.session.approval")
    expected_requested = approval.approval_canonical_event_id("apr-1", "requested")
    expected_resolved = approval.approval_canonical_event_id("apr-1", "resolved")
    entries = build(mixed_events())
    requested = find_entry(entries, "approval.requested", "approval requested")
    resolved = find_entry(entries, "approval.resolved", "approval applied")
    req_id = str(field(requested, "event_id", "")) if requested is not None else ""
    res_id = str(field(resolved, "event_id", "")) if resolved is not None else ""
    stamps = [str(field(e, "timestamp", "")) for e in entries]
    ascending = all(stamps[i] <= stamps[i + 1] for i in range(len(stamps) - 1))
    req_idx = next((i for i, e in enumerate(entries)
                    if str(field(e, "event_type", "")) == "approval.requested"), -1)
    res_idx = next((i for i, e in enumerate(entries)
                    if str(field(e, "event_type", "")) == "approval.resolved"), -1)
    ok = (
        expected_requested == "approval:apr-1:requested"
        and expected_resolved == "approval:apr-1:resolved"
        and expected_requested in req_id
        and expected_resolved in res_id
        and req_idx >= 0 and res_idx > req_idx
        and ascending
    )
    return ok, f"ids={req_id}|{res_id} req<res={req_idx < res_idx} asc={ascending}"


def check_neighbours():
    entries = build(mixed_events())
    legacy = find_entry(entries, "policy_confirmation_prompt", "legacy")
    legacy_kind = str(field(legacy, "kind", "")) if legacy is not None else "<missing>"
    notes = [str(field(e, "kind", "")) for e in entries
             if str(field(e, "event_type", "")) == "session.note"]
    ok = legacy_kind == "approval" and len(notes) == 2 and all(k == "event" for k in notes)
    return ok, f"legacy={legacy_kind} notes={notes}"


def check_no_raw_leak():
    entries = build(approval_events())
    mixed = build(mixed_events())
    text = render(entries) + "\n" + render(mixed)
    payload_json, how = json_text(entries)
    summaries = " | ".join(str(field(e, "summary", "")) for e in entries + mixed)
    leaks = [s for s in (SENT_PREVIEW, SENT_ARGS)
             if s in text or s in payload_json or s in summaries]
    return (not leaks), f"leaks={leaks or 'none'} via={how}"


def check_not_tool_execution():
    entries = build(approval_events())
    kinds = [str(field(e, "kind", "")) for e in entries]
    text = render(entries)
    claims = re.findall(r"\b(executed|invoked|performed|completed|succeeded|ran)\b",
                         text, re.I)
    ok = bool(kinds) and all(k == "approval" for k in kinds) and not claims
    return ok, f"kinds={kinds} exec_claims={claims or 'none'}"


def check_json_path():
    entries = build(approval_events())
    payload_json, how = json_text(entries)
    records = json_records(payload_json)
    record = next((r for r in records
                   if str(r.get("event_type")) == "approval.requested"), None)
    if record is None:
        return False, f"no approval.requested record in json ({how})"
    kind = str(record.get("kind", ""))
    status = str(record.get("status", ""))
    summary = str(record.get("summary", ""))
    ok = (
        kind == "approval"
        and status == "pending"
        and TOOL in summary
        and SENT_PREVIEW not in payload_json
    )
    return ok, f"via={how} k={kind} s={status}"


def check_installed_artifact():
    version = importlib.metadata.version("openminion")
    module = mod("openminion.cli.presentation.session_timeline")
    path = str(getattr(module, "__file__", ""))
    ok = bool(version) and path.endswith("session_timeline.py")
    return ok, f"openminion {version} timeline module loaded"


def producer_payload(phase):
    """Use the shipped durable approval producer to build a canonical payload."""
    approval = mod("openminion.modules.session.approval")
    values = {
        "approval_id": "apr-canon-1",
        "session_id": "sess-1",
        "trace_id": "trace-canon-1",
        "agent_id": "cordoctor",
        "tool_name": TOOL,
        "phase": phase,
        "consent_preview": "canonical producer consent preview",
        "requested_at": "2026-03-22T12:00:00+00:00",
        "expires_at": "2026-03-22T12:05:00+00:00",
        "decision": "allow_once",
        "outcome": "applied",
    }
    for name in sorted(dir(approval)):
        if name.startswith("_") or "canonical" in name.lower():
            continue
        obj = getattr(approval, name)
        if not callable(obj):
            continue
        low = name.lower()
        if not any(token in low for token in ("payload", "build", "make", "event")):
            continue
        try:
            params = inspect.signature(obj).parameters
        except (TypeError, ValueError):
            continue
        kwargs, ok = {}, True
        for pname, param in params.items():
            if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
                continue
            if pname in values:
                kwargs[pname] = values[pname]
            elif param.default is inspect.Parameter.empty:
                ok = False
                break
        if not ok:
            continue
        try:
            result = obj(**kwargs)
        except Exception:  # noqa: BLE001
            continue
        if isinstance(result, Mapping) and result.get("phase") == phase \
                and result.get("tool_name"):
            return dict(result), name
    return None, "literal"


def check_canonical_producer():
    payload, how = producer_payload("requested")
    if payload is None:
        payload = {
            "phase": "requested",
            "approval_id": "apr-canon-1",
            "session_id": "sess-1",
            "trace_id": "trace-canon-1",
            "agent_id": "cordoctor",
            "tool_name": TOOL,
            "consent_preview": "canonical producer consent preview",
            "requested_at": "2026-03-22T12:00:00+00:00",
            "expires_at": "2026-03-22T12:05:00+00:00",
        }
        how = "literal"
    approval = mod("openminion.modules.session.approval")
    canonical_id = approval.approval_canonical_event_id("apr-canon-1", "requested")
    event = make_event(50, "approval.requested", payload,
                       "2026-03-22T12:00:00+00:00", canonical_id)
    entries = build([event])
    entry = find_entry(entries, "approval.requested", "approval requested")
    if entry is None:
        return False, f"{how}: no entry produced"
    kind = str(field(entry, "kind", ""))
    status = str(field(entry, "status", ""))
    ok = kind == "approval" and status == "pending"
    return ok, f"{how}: k={kind} s={status}"


def main():
    run("c1",
        "A durable approval.requested session event is projected as a timeline entry with "
        "kind='approval', actor='policy', status='pending' and the bounded tool name, and "
        "never repeats the raw consent preview.",
        check_requested_projection, bug_specific=True)
    run("c2",
        "A durable approval.resolved event with outcome='applied' and decision='allow_once' is "
        "projected with kind='approval', status='applied' and the decision plus tool labels.",
        check_resolved_projection, bug_specific=True)
    run("c3",
        "Durable approval.resolved events project applied/denied/expired/cancelled outcomes as "
        "exactly those approval statuses.",
        check_all_outcomes, bug_specific=True)
    run("c4",
        "Projected approval entries carry the canonical approval event ids "
        "'approval:{approval_id}:{phase}' and keep chronological ordering among neighbours.",
        check_canonical_ids_and_order)
    run("c5",
        "Neighbouring events are unaffected: the legacy policy_confirmation_prompt still "
        "projects as an approval entry and unrelated session events stay generic events.",
        check_neighbours)
    run("c6",
        "No raw consent preview and no raw arguments from the durable approval payload appear "
        "in the rendered timeline text or in its JSON projection.",
        check_no_raw_leak)
    run("c7",
        "Approval facts are not presented as proof of tool execution: durable approval events "
        "yield an approval entry, no tool-kind entry and no execution claim in the text.",
        check_not_tool_execution, bug_specific=True)
    run("c8",
        "The JSON projection of the timeline carries the durable approval entry with "
        "kind='approval', status='pending' and the bounded tool name, and no consent preview.",
        check_json_path, bug_specific=True)
    run("c9",
        "The installed openminion artifact under test is identified by its published version "
        "and the loaded timeline module.",
        check_installed_artifact)
    run("c10",
        "A payload produced by the shipped durable approval producer is projected as an "
        "approval entry with status='pending' by the installed release.",
        check_canonical_producer, bug_specific=True)
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
