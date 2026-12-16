#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #1029 (R_PREV 0.1.25 -> R_FIX 0.1.26).

The *installed* openminion release must project durable ``approval.requested`` /
``approval.resolved`` session events into ``kind="approval"`` timeline entries
with the canonical phase/outcome labels (pending/applied/denied/expired/
cancelled), the canonical event ids, stable ordering next to legacy and
unrelated-event neighbours, and without leaking the raw consent preview or the
raw tool arguments into the rendered timeline text or the JSON payload path.

These checks observe approval *facts* only: an approval entry records that a
decision was requested/recorded, never that a tool actually executed.
"""

from __future__ import annotations

import ast
import dataclasses
import importlib
import importlib.metadata
import inspect
import json
import sys
import textwrap
import traceback

PREVIEW_SECRET = "SYNTHETIC-CONSENT-PREVIEW-SECRET"
ARGS_SECRET = "SYNTHETIC-RAW-ARGUMENTS-SECRET"
TOOL = "apply_workspace_remediation"
REQUESTED_TYPE = "approval.requested"
RESOLVED_TYPE = "approval.resolved"
LABELS = ("pending", "applied", "denied", "expired", "cancelled")
OUTCOME_LABELS = ("applied", "denied", "expired", "cancelled")
PENDING_MARKERS = ("pending", "requested", "awaiting")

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


def entry_attrs(entry) -> dict:
    try:
        if dataclasses.is_dataclass(entry):
            return {f.name: getattr(entry, f.name, None)
                    for f in dataclasses.fields(entry)}
    except Exception:  # noqa: BLE001
        pass
    if isinstance(entry, dict):
        return dict(entry)
    if hasattr(entry, "__dict__"):
        return dict(vars(entry))
    return {}


def to_text(out) -> str:
    if isinstance(out, str):
        return out
    if isinstance(out, (list, tuple)):
        return "\n".join(to_text(i) for i in out)
    if isinstance(out, dict):
        return json.dumps(out, default=str)
    return str(out)


def tb_hint(exc) -> str:
    frames = traceback.extract_tb(exc.__traceback__)
    if not frames:
        return type(exc).__name__
    last = frames[-1]
    where = last.filename.replace("\\", "/")
    if "site-packages/" in where:
        where = where.split("site-packages/")[-1]
    return "%s:%s %s" % (where, last.lineno, (last.line or "")[:60].strip())


def ast_container_param(fn):
    """Name of the parameter the function iterates over (if detectable)."""
    try:
        src = textwrap.dedent(inspect.getsource(fn))
        tree = ast.parse(src)
    except Exception:  # noqa: BLE001
        return None
    if not tree.body or not isinstance(tree.body[0], ast.FunctionDef):
        return None
    fndef = tree.body[0]
    params = [a.arg for a in (list(fndef.args.posonlyargs) + list(fndef.args.args)
                              + list(fndef.args.kwonlyargs))]
    iterated = set()
    for node in ast.walk(fndef):
        if isinstance(node, ast.For) and isinstance(node.iter, ast.Name):
            iterated.add(node.iter.id)
        elif isinstance(node, ast.comprehension) and isinstance(node.iter, ast.Name):
            iterated.add(node.iter.id)
    hits = [p for p in params if p in iterated]
    return hits[0] if hits else None


def call_flex(fn, primary):
    """Call fn binding `primary` to the parameter it actually consumes."""
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        sig = None
    errors = []
    if sig is None:
        try:
            text = to_text(fn(primary))
            if text and text.strip():
                return True, text, "positional"
        except Exception as exc:  # noqa: BLE001
            errors.append("%s %s" % (type(exc).__name__, tb_hint(exc)))
        return False, None, "; ".join(errors[:3])
    params = [p for p in sig.parameters.values()
              if p.kind not in (p.VAR_POSITIONAL, p.VAR_KEYWORD)]
    required = [p for p in params if p.default is inspect.Parameter.empty]
    names = [p.name for p in params]
    container = ast_container_param(fn)
    targets = []
    if container and container in names:
        targets.append(container)
    for n in names:
        if n not in targets and any(t in n.lower() for t in
                                    ("entr", "timeline", "item", "row", "event")):
            targets.append(n)
    for n in names:
        if n not in targets:
            targets.append(n)
    for target in targets:
        for filler in (None, "sess-1", [], 0, ""):
            args, kwargs = [], {}
            for p in required:
                value = primary if p.name == target else filler
                if p.kind == p.POSITIONAL_ONLY:
                    args.append(value)
                else:
                    kwargs[p.name] = value
            try:
                text = to_text(fn(*args, **kwargs))
                if text and text.strip():
                    return True, text, "%s(%s=..)" % (getattr(fn, "__name__", "fn"), target)
            except Exception as exc:  # noqa: BLE001
                errors.append("%s %s %s" % (target, type(exc).__name__, tb_hint(exc)))
    return False, None, "; ".join(errors[:4])


def canonical_ids(aid: str):
    """Canonical event ids as defined by the installed package itself."""
    approval = mod("openminion.modules.session.approval")
    fn = getattr(approval, "approval_canonical_event_id", None)
    if callable(fn):
        for phases in (("requested", "resolved"), ("request", "resolve"),
                       ("requested", "resolution")):
            try:
                req = fn(aid, phases[0])
                res = fn(aid, phases[1])
            except Exception:  # noqa: BLE001
                continue
            if (isinstance(req, str) and isinstance(res, str) and req != res
                    and aid in req and aid in res):
                return req, res
    return "approval:%s:requested" % aid, "approval:%s:resolved" % aid


def make_event(event_id, event_type, payload, created_at, canonical_event_id=None):
    store = mod("openminion.modules.storage.runtime.session_store")
    fields = dataclasses.fields(store.EventRecord)
    names = {f.name for f in fields}
    canon_name = "canonical_event_id"
    if canon_name not in names:
        alt = next((n for n in names if "canonical" in n), None)
        if alt:
            canon_name = alt
    kwargs = {
        "id": event_id,
        "session_id": "sess-1",
        "event_type": event_type,
        "payload": payload,
        "created_at": created_at,
    }
    if canonical_event_id is not None and canon_name in names:
        kwargs[canon_name] = canonical_event_id
    if set(kwargs) <= names:
        try:
            return store.EventRecord(**kwargs)
        except TypeError:
            pass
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


def render_text(entries, events):
    fn = mod("openminion.cli.presentation.session_timeline").render_timeline
    ok, text, how = call_flex(fn, entries)
    if not ok:
        ok, text, how = call_flex(fn, events)
    if not ok:
        raise RuntimeError("render_timeline: " + how)
    return text, how


def json_payload(entries):
    """Serialize through the module's JSON payload path (timeline_payload)."""
    module = mod("openminion.cli.presentation.session_timeline")
    fn = getattr(module, "timeline_payload", None)
    if callable(fn):
        ok, text, how = call_flex(fn, entries)
        if ok:
            return text, "timeline_payload " + how
    fallback = json.dumps([dataclasses.asdict(e) for e in entries], default=str)
    return fallback, "asdict-fallback"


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
    req_id, _ = canonical_ids(aid)
    return make_event(event_id, REQUESTED_TYPE, payload, created,
                      canonical_event_id=req_id)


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
    _, res_id = canonical_ids(aid)
    return make_event(event_id, RESOLVED_TYPE, payload, created,
                      canonical_event_id=res_id)


def legacy_event(event_id=90, created="2026-12-06T10:00:30Z"):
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


def kind_column_counts(text):
    """Count rendered lines whose kind column is approval / event."""
    approval = 0
    event = 0
    for line in text.splitlines():
        tokens = line.split()
        for token in tokens[:4]:
            if token == "approval":
                approval += 1
                break
            if token == "event":
                event += 1
                break
    return approval, event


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
    kind = str(field(e, "kind"))
    actor = str(field(e, "actor"))
    status = str(field(e, "status"))
    summary = str(field(e, "summary"))
    ok = (kind == "approval" and actor == "policy" and status == "pending"
          and TOOL in summary)
    return ok, "k=%s a=%s s=%s tool=%s" % (kind, actor, status, TOOL in summary)


def check_resolved_projection():
    entries = build([resolved_event("apr-2", "applied", "allow_once", 2,
                                    "2026-12-06T10:01:00Z")])
    if not entries:
        return False, "no timeline entries produced"
    e = entries[0]
    kind = str(field(e, "kind"))
    status = str(field(e, "status"))
    summary = str(field(e, "summary"))
    ok = (kind == "approval" and status == "applied" and "allow_once" in summary
          and TOOL in summary)
    return ok, "k=%s s=%s dec=%s tool=%s" % (
        kind, status, "allow_once" in summary, TOOL in summary)


def check_all_labels():
    entries = build(all_approval_events())
    statuses = [str(field(e, "status")) for e in entries]
    normalized = sorted(s.replace("canceled", "cancelled") for s in statuses)
    ok = normalized == sorted(LABELS) and len(entries) == 5
    return ok, "entries=%d statuses=%s" % (len(entries), statuses)


def check_canonical_ids_and_order():
    req_id, res_id = canonical_ids("apr-1")
    events = [
        unrelated_event(),
        requested_event("apr-1", 1, "2026-12-06T10:00:00Z"),
        legacy_event(),
        resolved_event("apr-1", "applied", "allow_once", 2, "2026-12-06T10:01:00Z"),
    ]
    entries = build(events)

    def index_of(wanted):
        for idx, entry in enumerate(entries):
            for value in entry_attrs(entry).values():
                if isinstance(value, str) and value == wanted:
                    return idx
        return -1

    req_idx = index_of(req_id)
    res_idx = index_of(res_id)
    stamps = [str(field(e, "timestamp")) for e in entries]
    ascending = (all(stamps[i] <= stamps[i + 1] for i in range(len(stamps) - 1))
                 if all(stamps) else False)
    ordered = req_idx >= 0 and res_idx >= 0 and req_idx < res_idx
    ok = req_idx >= 0 and res_idx >= 0 and ordered and ascending
    return ok, "req_id=%s@%s res_id=%s@%s ordered=%s asc=%s" % (
        req_id, req_idx, res_id, res_idx, ordered, ascending)


def check_legacy_neighbour():
    entries = build([legacy_event()])
    kind = str(field(entries[0], "kind")) if entries else "missing"
    return kind == "approval", "legacy kind=%s" % kind


def check_unrelated_neighbour():
    entries = build([unrelated_event()])
    kind = str(field(entries[0], "kind")) if entries else "missing"
    return kind == "event", "unrelated kind=%s" % kind


def check_mixed_neighbours():
    events = [
        unrelated_event(),
        requested_event("apr-1", 1, "2026-12-06T10:00:00Z"),
        legacy_event(),
        resolved_event("apr-1", "applied", "allow_once", 2, "2026-12-06T10:01:00Z"),
    ]
    entries = build(events)
    kinds = [str(field(e, "kind")) for e in entries]
    ok = kinds == ["event", "approval", "approval", "approval"]
    return ok, "kinds=%s" % kinds


def check_text_labels():
    events = all_approval_events()
    entries = build(events)
    text, how = render_text(entries, events)
    low = text.lower()
    approvals, events_kind = kind_column_counts(text)
    found = [lab for lab in OUTCOME_LABELS if lab in low]
    marker = next((m for m in PENDING_MARKERS if m in low), "")
    ok = (approvals >= 5 and len(found) == len(OUTCOME_LABELS) and bool(marker)
          and TOOL in text)
    return ok, ("via=%s kind_approval_lines=%d outcome_labels=%s pending_marker=%r "
                "tool=%s pending_label_in_text=%s"
                % (how, approvals, found, marker, TOOL in text,
                   "pending" in low))


def check_text_no_leak():
    events = [
        requested_event("apr-1", 1, "2026-12-06T10:00:00Z", secret=True),
        resolved_event("apr-2", "applied", "allow_once", 2,
                       "2026-12-06T10:01:00Z", secret=True),
    ]
    entries = build(events)
    text, how = render_text(entries, events)
    leaks = [s for s in (PREVIEW_SECRET, ARGS_SECRET) if s in text]
    return (not leaks), "via=%s leaks=%s len=%d" % (how, leaks, len(text))


def check_json_projection():
    req_id, _ = canonical_ids("apr-1")
    entries = build([requested_event("apr-1", 1, "2026-12-06T10:00:00Z")])
    text, how = json_payload(entries)
    try:
        parsed = collect_entries(json.loads(text))
    except Exception:  # noqa: BLE001
        parsed = []
    if parsed:
        hit = [p for p in parsed
               if str(p.get("kind")) == "approval"
               and str(p.get("status")) == "pending"
               and str(p.get("event_id")) == req_id]
        ok = bool(hit)
        observed = "via=%s entries=%d approval_pending=%s id_match=%s" % (
            how, len(parsed), bool(hit), bool(hit))
    else:
        ok = '"approval"' in text and '"pending"' in text and req_id in text
        observed = "via=%s substring_ok=%s" % (how, ok)
    return ok, observed


def check_json_no_leak():
    events = [
        requested_event("apr-1", 1, "2026-12-06T10:00:00Z", secret=True),
        resolved_event("apr-2", "applied", "allow_once", 2,
                       "2026-12-06T10:01:00Z", secret=True),
    ]
    entries = build(events)
    text, how = json_payload(entries)
    leaks = [s for s in (PREVIEW_SECRET, ARGS_SECRET) if s in text]
    return (not leaks), "via=%s leaks=%s" % (how, leaks)


def check_literal_repro():
    req_id, _ = canonical_ids("apr-1")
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
        canonical_event_id=req_id,
    )
    entries = build([ev])
    if not entries:
        return False, "no timeline entries produced"
    e = entries[0]
    kind = str(field(e, "kind"))
    status = str(field(e, "status"))
    return (kind == "approval" and status == "pending"), \
        "literal: k=%s s=%s" % (kind, status)


def check_entry_bounds():
    events = [
        requested_event("apr-1", 1, "2026-12-06T10:00:00Z", secret=True),
        resolved_event("apr-2", "applied", "allow_once", 2,
                       "2026-12-06T10:01:00Z", secret=True),
    ]
    entries = build(events)
    summaries = " ".join(str(field(e, "summary")) for e in entries)
    leaks = [s for s in (PREVIEW_SECRET, ARGS_SECRET) if s in summaries]
    ok = TOOL in summaries and not leaks
    return ok, "tool_in_summary=%s leaks=%s" % (TOOL in summaries, leaks)


def check_no_tool_execution_claim():
    events = [
        requested_event("apr-1", 1, "2026-12-06T10:00:00Z"),
        resolved_event("apr-1", "applied", "allow_once", 2, "2026-12-06T10:01:00Z"),
        legacy_event(),
        unrelated_event(),
    ]
    entries = build(events)
    kinds = sorted({str(field(e, "kind")) for e in entries})
    approval_text = " ".join(
        str(field(e, "summary")) + " " + str(field(e, "status"))
        for e in entries if str(field(e, "kind")) == "approval").lower()
    claims = [w for w in ("execut", "ran ", "succeeded", "completed")
              if w in approval_text]
    ok = (set(kinds) <= {"approval", "event"} and not claims)
    return ok, "kinds=%s execution_words=%s" % (kinds, claims)


def check_canonical_constants():
    approval = mod("openminion.modules.session.approval")
    requested = getattr(approval, "APPROVAL_EVENT_REQUESTED", None)
    resolved = getattr(approval, "APPROVAL_EVENT_RESOLVED", None)
    ok = requested == REQUESTED_TYPE and resolved == RESOLVED_TYPE
    return ok, "APPROVAL_EVENT_REQUESTED=%s APPROVAL_EVENT_RESOLVED=%s" % (
        requested, resolved)


run("c0",
    "The installed openminion artifact/version backing the session timeline is identified.",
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
    "Durable approval timeline entries carry the canonical approval event ids and keep requested before resolved in timeline order.",
    check_canonical_ids_and_order, bug_specific=False)
run("c5",
    "A legacy policy_confirmation_prompt event still projects as kind=approval next to the durable approval events.",
    check_legacy_neighbour, bug_specific=False)
run("c6",
    "An unrelated session event still projects as kind=event next to the durable approval events.",
    check_unrelated_neighbour, bug_specific=False)
run("c7",
    "In a mixed session the unrelated, durable and legacy neighbours project in order as event, approval, approval, approval.",
    check_mixed_neighbours, bug_specific=True)
run("c8",
    "The rendered session timeline text shows the durable approval entries in the approval kind column with the canonical outcome labels and a pending-approval marker.",
    check_text_labels, bug_specific=True)
run("c9",
    "The rendered session timeline text contains no raw consent preview and no raw tool arguments.",
    check_text_no_leak, bug_specific=False)
run("c10",
    "The session timeline JSON payload path reports the durable approval event as kind=approval with status=pending and its canonical event id.",
    check_json_projection, bug_specific=True)
run("c11",
    "The session timeline JSON payload path contains no raw consent preview and no raw tool arguments.",
    check_json_no_leak, bug_specific=False)
run("c12",
    "The literal reproduction from the issue report projects the durable approval.requested event as kind=approval with status=pending.",
    check_literal_repro, bug_specific=True)
run("c13",
    "The durable approval entry summary exposes the bounded tool_name and never carries the raw consent preview or raw tool arguments.",
    check_entry_bounds, bug_specific=True)
run("c14",
    "Durable approval entries are recorded as approval facts and are never projected as tool execution.",
    check_no_tool_execution_claim, bug_specific=False)
run("c15",
    "The canonical durable approval event constants in the installed package match the approval.requested/approval.resolved event types used by the timeline.",
    check_canonical_constants, bug_specific=False)

print("DONE")
