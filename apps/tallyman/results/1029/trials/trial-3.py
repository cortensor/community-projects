#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #1029 (R_PREV 0.1.25 -> R_FIX 0.1.26).

The *installed* openminion release must project durable ``approval.requested`` /
``approval.resolved`` session events into ``kind="approval"`` timeline entries
with the canonical phase/outcome labels (pending/applied/denied/expired/
cancelled), canonical ids, stable ordering next to legacy and unrelated-event
neighbours, and without leaking the raw consent preview or the raw tool
arguments into the rendered text or the JSON payload path.

These checks observe approval *facts* only: an approval entry records that a
decision was requested/recorded, never that a tool actually executed.
"""

from __future__ import annotations

import dataclasses
import importlib
import importlib.metadata
import inspect
import json
import sys
import traceback

PREVIEW_SECRET = "SYNTHETIC-CONSENT-PREVIEW-SECRET"
ARGS_SECRET = "SYNTHETIC-RAW-ARGUMENTS-SECRET"
TOOL = "apply_workspace_remediation"
REQUESTED_TYPE = "approval.requested"
RESOLVED_TYPE = "approval.resolved"
LABELS = ("pending", "applied", "denied", "expired", "cancelled")
ALTERNATES = {"cancelled": ("cancelled", "canceled")}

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


def call_flexible(fn, primary):
    """Bind `primary` to the first parameter of fn, whatever its kind is."""
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return fn(primary)
    params = list(sig.parameters.values())
    positional = [p for p in params
                  if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
    kwonly = [p for p in params if p.kind == p.KEYWORD_ONLY]
    if positional:
        return fn(primary)
    if kwonly:
        kwargs = {}
        for i, p in enumerate(kwonly):
            if i == 0:
                kwargs[p.name] = primary
            elif p.default is inspect.Parameter.empty:
                kwargs[p.name] = None
        return fn(**kwargs)
    return fn()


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
            if (f.name not in filtered and f.default is dataclasses.MISSING
                    and f.default_factory is dataclasses.MISSING):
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


def render_text(entries, events=None):
    """Render the timeline through the module's text path."""
    fn = mod("openminion.cli.presentation.session_timeline").render_timeline
    errors = []
    candidates = [entries]
    if events is not None:
        candidates.append(events)
    for primary in candidates:
        try:
            text = to_text(call_flexible(fn, primary))
            if text:
                return text
            errors.append("empty output")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{type(exc).__name__}: {exc}")
    raise RuntimeError("render_timeline failed: " + " | ".join(errors))


def collect_entries(obj):
    found = []
    if isinstance(obj, dict):
        if "kind" in obj:
            found.append(obj)
        for value in obj.values():
            found.extend(collect_entries(value))
    elif isinstance(obj, (list, tuple)):
        for value in obj:
            found.extend(collect_entries(value))
    return found


def json_text(entries):
    """Serialize the timeline through the module's JSON payload path."""
    module = mod("openminion.cli.presentation.session_timeline")
    fn = getattr(module, "timeline_payload", None)
    if callable(fn):
        try:
            out = call_flexible(fn, entries)
            return to_text(out), "timeline_payload"
        except Exception as exc:  # noqa: BLE001
            fallback = json.dumps([dataclasses.asdict(e) for e in entries],
                                  default=str)
            return fallback, "asdict(timeline_payload-error:%s)" % type(exc).__name__
    return json.dumps([dataclasses.asdict(e) for e in entries], default=str), "asdict"


def requested_event(aid="apr-1", event_id=1, created="2026-12-06T10:00:00Z",
                    secret=True):
    payload = {
        "phase": "requested",
        "approval_id": aid,
        "session_id": "sess-1",
        "trace_id": "trace-" + aid,
        "agent_id": "cordoctor",
        "tool_name": TOOL,
        "requested_at": created,
        "expires_at": "2026-12-06T10:05:00Z",
    }
    if secret:
        payload["consent_preview"] = (
            f"Write {PREVIEW_SECRET} with raw args {ARGS_SECRET}")
    return make_event(event_id, REQUESTED_TYPE, payload, created,
                      canonical_event_id="approval:%s:requested" % aid)


def resolved_event(aid, outcome, decision, event_id, created, secret=False):
    payload = {
        "phase": "resolved",
        "approval_id": aid,
        "session_id": "sess-1",
        "trace_id": "trace-" + aid,
        "tool_name": TOOL,
        "outcome": outcome,
        "resolved_at": created,
    }
    if decision is not None:
        payload["decision"] = decision
    if secret:
        payload["arguments"] = {"path": "/etc/openminion/agents.json",
                                "raw": ARGS_SECRET}
    return make_event(event_id, RESOLVED_TYPE, payload, created,
                      canonical_event_id="approval:%s:resolved" % aid)


def legacy_event(event_id=90, created="2026-12-06T09:00:00Z"):
    return make_event(event_id, "policy_confirmation_prompt",
                      {"tool_name": TOOL, "prompt": "Allow?", "scope": "write"},
                      created, canonical_event_id="legacy:policy-confirmation")


def unrelated_event(event_id=91, created="2026-12-06T09:30:00Z"):
    return make_event(event_id, "session.note", {"note": "unrelated neighbour"},
                      created, canonical_event_id="note:1")


def all_approval_events():
    return [
        requested_event("apr-1", 1, "2026-12-06T10:00:00Z"),
        resolved_event("apr-2", "applied", "allow_once", 2, "2026-12-06T10:01:00Z"),
        resolved_event("apr-3", "denied", "deny", 3, "2026-12-06T10:02:00Z"),
        resolved_event("apr-4", "expired", None, 4, "2026-12-06T10:03:00Z"),
        resolved_event("apr-5", "cancelled", None, 5, "2026-12-06T10:04:00Z"),
    ]


def missing_labels(low_text):
    missing = []
    for label in LABELS:
        variants = ALTERNATES.get(label, (label,))
        if not any(v in low_text for v in variants):
            missing.append(label)
    return missing


# ---------------------------------------------------------------- checks ----

def check_artifact():
    version = importlib.metadata.version("openminion")
    path = mod("openminion.cli.presentation.session_timeline").__file__
    ok = bool(version) and str(path).endswith("session_timeline.py")
    return ok, "openminion==%s timeline=%s" % (version, path)


def check_requested_projection():
    entries = build([requested_event()])
    if not entries:
        return False, "no timeline entries produced"
    e = entries[0]
    kind = field(e, "kind")
    actor = field(e, "actor")
    status = field(e, "status")
    summary = str(field(e, "summary"))
    ok = (kind == "approval" and actor == "policy" and status == "pending"
          and TOOL in summary)
    return ok, "k=%s a=%s s=%s tool=%s" % (kind, actor, status, TOOL in summary)


def check_resolved_projection():
    events = [resolved_event("apr-2", "applied", "allow_once", 2,
                             "2026-12-06T10:01:00Z")]
    entries = build(events)
    if not entries:
        return False, "no timeline entries produced"
    e = entries[0]
    kind = field(e, "kind")
    status = field(e, "status")
    summary = str(field(e, "summary"))
    ok = (kind == "approval" and status == "applied" and "allow_once" in summary
          and TOOL in summary)
    return ok, "k=%s s=%s dec=%s tool=%s" % (
        kind, status, "allow_once" in summary, TOOL in summary)


def check_all_labels():
    events = all_approval_events()
    entries = build(events)
    statuses = [str(field(e, "status")) for e in entries]
    normalized = [s.replace("canceled", "cancelled") for s in statuses]
    ok = sorted(normalized) == sorted(LABELS) and len(entries) == len(events)
    return ok, "entries=%d statuses=%s" % (len(entries), statuses)


def check_ids_and_order():
    events = [
        unrelated_event(91, "2026-12-06T09:30:00Z"),
        requested_event("apr-1", 1, "2026-12-06T10:00:00Z"),
        legacy_event(90, "2026-12-06T10:00:30Z"),
        resolved_event("apr-1", "applied", "allow_once", 2, "2026-12-06T10:01:00Z"),
    ]
    entries = build(events)
    ids = [str(field(e, "id")) for e in entries]
    have_ids = ("approval:apr-1:requested" in ids
                and "approval:apr-1:resolved" in ids)
    try:
        ordered = (ids.index("approval:apr-1:requested")
                   < ids.index("approval:apr-1:resolved"))
    except ValueError:
        ordered = False
    stamps = []
    for e in entries:
        value = ""
        for name in ("timestamp", "at", "created_at", "time", "ts"):
            value = field(e, name)
            if value:
                break
        stamps.append(str(value))
    if any(stamps):
        ascending = all(stamps[i] <= stamps[i + 1] for i in range(len(stamps) - 1))
    else:
        ascending = True
    ok = have_ids and ordered and ascending
    return ok, "ids=%s ordered=%s asc=%s" % (ids, ordered, ascending)


def check_neighbours():
    entries = build([legacy_event(), unrelated_event()])
    by_id = {str(field(e, "id")): field(e, "kind") for e in entries}
    legacy_kind = by_id.get("legacy:policy-confirmation", "missing")
    unrelated_kind = by_id.get("note:1", "missing")
    ok = legacy_kind == "approval" and unrelated_kind == "event"
    return ok, "legacy=%s unrelated=%s" % (legacy_kind, unrelated_kind)


def check_text_labels():
    events = all_approval_events()
    entries = build(events)
    text = render_text(entries, events)
    missing = missing_labels(text.lower())
    return (not missing), "missing=%s head=%r" % (missing, text[:120])


def check_text_no_leak():
    events = [
        requested_event("apr-1", 1, "2026-12-06T10:00:00Z", secret=True),
        resolved_event("apr-2", "applied", "allow_once", 2,
                       "2026-12-06T10:01:00Z", secret=True),
    ]
    entries = build(events)
    text = render_text(entries, events)
    leaks = [s for s in (PREVIEW_SECRET, ARGS_SECRET) if s in text]
    return (not leaks), "leaks=%s text_len=%d" % (leaks, len(text))


def check_json_projection():
    events = [requested_event("apr-1", 1, "2026-12-06T10:00:00Z")]
    entries = build(events)
    text, how = json_text(entries)
    try:
        parsed = collect_entries(json.loads(text))
    except Exception:  # noqa: BLE001
        parsed = []
    if parsed:
        ok = any(str(p.get("kind")) == "approval"
                 and str(p.get("status")) == "pending" for p in parsed)
        observed = "via=%s entries=%d ok=%s" % (how, len(parsed), ok)
    else:
        ok = '"approval"' in text and '"pending"' in text
        observed = "via=%s substring_ok=%s" % (how, ok)
    return ok, observed


def check_json_no_leak():
    events = [
        requested_event("apr-1", 1, "2026-12-06T10:00:00Z", secret=True),
        resolved_event("apr-2", "applied", "allow_once", 2,
                       "2026-12-06T10:01:00Z", secret=True),
    ]
    entries = build(events)
    text, how = json_text(entries)
    leaks = [s for s in (PREVIEW_SECRET, ARGS_SECRET) if s in text]
    return (not leaks), "via=%s leaks=%s" % (how, leaks)


def check_literal_repro():
    ev = make_event(
        1, "approval.requested",
        {
            "phase": "requested",
            "approval_id": "apr-1",
            "session_id": "sess-1",
            "trace_id": "trace-1",
            "agent_id": "cordoctor",
            "tool_name": "apply_workspace_remediation",
            "consent_preview": "Write agents.json",
            "requested_at": "2026-12-06T10:00:00Z",
            "expires_at": "2026-12-06T10:05:00Z",
        },
        "2026-12-06T10:00:00Z",
        canonical_event_id="approval:apr-1:requested",
    )
    entries = build([ev])
    if not entries:
        return False, "no timeline entries produced"
    e = entries[0]
    kind = field(e, "kind")
    status = field(e, "status")
    return (kind == "approval" and status == "pending"), \
        "literal: k=%s s=%s" % (kind, status)


def check_no_tool_execution_claim():
    events = [
        requested_event("apr-1", 1, "2026-12-06T10:00:00Z"),
        resolved_event("apr-1", "applied", "allow_once", 2, "2026-12-06T10:01:00Z"),
        legacy_event(),
        unrelated_event(),
    ]
    entries = build(events)
    kinds = sorted({str(field(e, "kind")) for e in entries})
    ok = "tool" not in kinds and set(kinds) <= {"approval", "event"}
    return ok, "kinds=%s entries=%d" % (kinds, len(entries))


def check_canonical_constants():
    approval = mod("openminion.modules.session.approval")
    requested = getattr(approval, "APPROVAL_EVENT_REQUESTED", None)
    resolved = getattr(approval, "APPROVAL_EVENT_RESOLVED", None)
    ok = requested == REQUESTED_TYPE and resolved == RESOLVED_TYPE
    return ok, "APPROVAL_EVENT_REQUESTED=%s APPROVAL_EVENT_RESOLVED=%s" % (
        requested, resolved)


run("c0",
    "The installed openminion artifact/version backing the timeline is identified.",
    check_artifact, bug_specific=False)
run("c1",
    "A durable approval.requested session event is projected as kind=approval with actor=policy, status=pending and the bounded tool_name.",
    check_requested_projection, bug_specific=True)
run("c2",
    "A durable approval.resolved session event is projected as kind=approval with status=applied and the recorded decision.",
    check_resolved_projection, bug_specific=True)
run("c3",
    "Durable approval events project the canonical labels pending, applied, denied, expired and cancelled.",
    check_all_labels, bug_specific=True)
run("c4",
    "Durable approval timeline entries keep their canonical event ids and keep requested before resolved in chronological order.",
    check_ids_and_order, bug_specific=False)
run("c5",
    "Legacy policy_confirmation_prompt still projects as kind=approval and unrelated events stay kind=event next to the durable approval entries.",
    check_neighbours, bug_specific=False)
run("c6",
    "The rendered session timeline text shows the canonical pending/applied/denied/expired/cancelled approval labels.",
    check_text_labels, bug_specific=True)
run("c7",
    "The rendered session timeline text contains no raw consent preview and no raw tool arguments.",
    check_text_no_leak, bug_specific=False)
run("c8",
    "The session timeline JSON payload path reports the durable approval event as kind=approval with status=pending.",
    check_json_projection, bug_specific=True)
run("c9",
    "The session timeline JSON payload path contains no raw consent preview and no raw tool arguments.",
    check_json_no_leak, bug_specific=False)
run("c10",
    "The literal reproduction from the issue report projects the durable approval.requested event as kind=approval with status=pending.",
    check_literal_repro, bug_specific=True)
run("c11",
    "Approval entries are recorded as approval facts and are never projected as tool execution.",
    check_no_tool_execution_claim, bug_specific=False)
run("c12",
    "The canonical durable approval event constants in the installed package match the approval.requested/approval.resolved event types used by the timeline.",
    check_canonical_constants, bug_specific=False)

print("DONE")
