#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #790.

Contract under test (from the maintainer acceptance note / fix PR #802):
the prompt-facing tool-message compactor must report bounded per-field
truncation facts (kept/total) plus supported canonical reference hints, keep
ordinary / error / approval neighbours untouched, keep screenshot vision
attachments separate, and leave the configured caps unchanged.
"""
from __future__ import annotations

import asyncio
import base64
import inspect
import json
import re
import tempfile
import typing
from pathlib import Path

PNG_B64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="


def _clean(value, n=110):
    return " ".join(str(value).split())[:n]


def check(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        ok, observed = fn()
    except Exception as exc:  # noqa: BLE001
        ok, observed = False, f"EXC {type(exc).__name__}: {exc}"
    print(
        "CHECK "
        + json.dumps(
            {
                "id": cid,
                "claim": claim,
                "pass": bool(ok),
                "observed": _clean(observed),
                "bug_specific": bool(bug_specific),
                "scope": scope,
            }
        )
    )


# --------------------------------------------------------------------------- loaders
def load():
    from openminion.modules.brain import constants as C
    from openminion.modules.brain.loop.tools import messages as M
    from openminion.modules.brain.schemas import ActionError, ActionResult

    return {
        "AR": ActionResult,
        "AE": ActionError,
        "conv": M.action_result_to_tool_message,
        "mod": M,
        "limit": C.TOOL_MESSAGE_STRING_LIMIT,
        "seq": C.TOOL_MESSAGE_SEQUENCE_LIMIT,
        "depth": C.TOOL_MESSAGE_DEPTH_LIMIT,
    }


def _default_for(ann):
    args = typing.get_args(ann)
    types = [a for a in args if isinstance(a, type)]
    if not types and isinstance(ann, type):
        types = [ann]
    for t in types:
        if t is bool:
            return False
        if t is int:
            return 0
        if t is float:
            return 0.0
        if t is str:
            return ""
        if t is dict:
            return {}
        if t is list:
            return []
    return None


def status_values(AR):
    field = AR.model_fields.get("status")
    if field is None:
        return []
    ann = field.annotation
    out = []
    if hasattr(ann, "__members__"):
        out.extend(getattr(m, "value", m) for m in ann)
    for a in typing.get_args(ann):
        if isinstance(a, str):
            out.append(a)
        elif hasattr(a, "__members__"):
            out.extend(getattr(x, "value", x) for x in a)
    seen = []
    for v in out:
        if v not in seen:
            seen.append(v)
    return seen


def pick_status(AR, kind):
    vals = status_values(AR)
    for v in vals:
        low = str(v).lower()
        if kind == "success" and ("success" in low or low == "ok"):
            return v
        if kind == "error" and ("error" in low or "fail" in low):
            return v
        if kind == "approval" and "approv" in low:
            return v
    if kind == "success" and vals:
        return vals[0]
    return None


def make_result(L, status=None, summary="", outputs=None, error=None, extra=None):
    AR = L["AR"]
    fields = AR.model_fields
    kwargs = {}
    if status is not None and "status" in fields:
        kwargs["status"] = status
    if "summary" in fields:
        kwargs["summary"] = summary
    if "outputs" in fields:
        kwargs["outputs"] = outputs if outputs is not None else {}
    if "error" in fields and error is not None:
        kwargs["error"] = error
    for k, v in (extra or {}).items():
        if k in fields:
            kwargs[k] = v
    for name, field in fields.items():
        if name in kwargs or not field.is_required():
            continue
        kwargs[name] = _default_for(field.annotation)
    return AR(**kwargs)


def make_error(L, code, message, details=None):
    AE = L["AE"]
    kwargs = {}
    for name, field in AE.model_fields.items():
        if name == "code":
            kwargs[name] = code
        elif name == "message":
            kwargs[name] = message
        elif name == "details":
            kwargs[name] = details if details is not None else {}
        elif field.is_required():
            kwargs[name] = _default_for(field.annotation)
    return AE(**kwargs)


def call_conv(L, ar):
    conv = L["conv"]
    try:
        return conv("probe_tool", ar)
    except TypeError:
        return conv(tool_name="probe_tool", action_result=ar)


def message_text(msg):
    dump = msg.model_dump() if hasattr(msg, "model_dump") else dict(msg)
    content = dump.get("content")
    if isinstance(content, str):
        return content, dump
    if isinstance(content, list):
        return "\n".join(p.get("text", "") for p in content if isinstance(p, dict)), dump
    for value in dump.values():
        if isinstance(value, list) and value and isinstance(value[0], dict) and "text" in value[0]:
            return "\n".join(p.get("text", "") for p in value if isinstance(p, dict)), dump
    return json.dumps(dump, default=str), dump


def payload_of(msg):
    text, dump = message_text(msg)
    try:
        obj = json.loads(text)
    except Exception:
        obj = {}
    return obj, text, dump


def find_truncation(obj):
    if isinstance(obj, dict):
        tr = obj.get("truncation")
        if isinstance(tr, dict):
            return tr
        for value in obj.values():
            found = find_truncation(value)
            if found:
                return found
    elif isinstance(obj, list):
        for value in obj:
            found = find_truncation(value)
            if found:
                return found
    return None


def find_image_part(obj):
    if isinstance(obj, dict):
        if "image_url" in obj:
            return obj
        for value in obj.values():
            found = find_image_part(value)
            if found:
                return found
    elif isinstance(obj, list):
        for value in obj:
            found = find_image_part(value)
            if found:
                return found
    return None


def png_file():
    directory = Path(tempfile.mkdtemp(prefix="probe-shot-"))
    path = directory / "screenshot.png"
    path.write_bytes(base64.b64decode(PNG_B64))
    return str(path)


def image_key_candidates(L):
    mod = L["mod"]
    AR = L["AR"]
    keys = set()
    try:
        src = inspect.getsource(mod)
    except Exception:
        src = ""
    for m in re.findall(r"[\"']([A-Za-z_][A-Za-z0-9_]*)[\"']", src):
        low = m.lower()
        if any(w in low for w in ("image", "screenshot", "attachment", "vision")):
            if "/" not in m and not low.endswith("_url"):
                keys.add(m)
    for name in dir(mod):
        val = getattr(mod, name, None)
        if isinstance(val, (tuple, list, set, frozenset)) and val and all(isinstance(v, str) for v in val):
            for v in val:
                low = v.lower()
                if any(w in low for w in ("image", "screenshot", "attachment", "vision")):
                    keys.add(v)
    for name in AR.model_fields:
        low = name.lower()
        if any(w in low for w in ("image", "screenshot", "attachment", "vision")):
            keys.add(name)
    keys.update(
        {
            "image",
            "image_path",
            "image_paths",
            "images",
            "screenshot",
            "screenshot_path",
            "screenshot_paths",
            "screenshots",
            "attachments",
            "file_path",
            "files",
        }
    )
    return sorted(keys)


# --------------------------------------------------------------------------- checks
def c1():
    L = load()
    total = 5000
    ar = make_result(
        L,
        status=pick_status(L["AR"], "success"),
        summary="probe",
        outputs={"data": "X" * total},
    )
    payload, text, _dump = payload_of(call_conv(L, ar))
    tr = find_truncation(payload)
    assert isinstance(tr, dict), f"no truncation block: {text[:120]}"
    assert tr.get("truncated") is True, f"not flagged truncated: {tr}"
    fields = tr.get("fields") or []
    hits = [f for f in fields if f.get("kept") == L["limit"] and f.get("total") == total]
    assert hits, f"no kept={L['limit']} total={total} field; fields={fields[:3]}"
    return True, f"path={hits[0].get('path')} kept={hits[0].get('kept')} total={hits[0].get('total')}"


def c2():
    L = load()
    items = [f"item-{i}" for i in range(5000)]
    ar = make_result(
        L,
        status=pick_status(L["AR"], "success"),
        summary="probe",
        outputs={"data": items},
    )
    payload, text, _dump = payload_of(call_conv(L, ar))
    tr = find_truncation(payload)
    assert isinstance(tr, dict), f"no truncation block for long sequence: {text[:120]}"
    fields = tr.get("fields") or []
    hits = [f for f in fields if f.get("total") == 5000 and f.get("kept") == L["seq"]]
    assert hits, f"no kept={L['seq']} total=5000 field; fields={fields[:3]}"
    return True, f"path={hits[0].get('path')} kind={hits[0].get('kind')} kept={hits[0].get('kept')} total=5000"


def c3():
    L = load()
    ar = make_result(
        L,
        status=pick_status(L["AR"], "error"),
        summary="failed",
        error=make_error(L, "E_FAIL", "E" * 4000),
    )
    payload, text, _dump = payload_of(call_conv(L, ar))
    tr = find_truncation(payload)
    assert isinstance(tr, dict), f"no truncation block for long error: {text[:120]}"
    fields = tr.get("fields") or []
    hits = [
        f
        for f in fields
        if str(f.get("path", "")).endswith("message") and f.get("kept") == L["limit"] and f.get("total") == 4000
    ]
    assert hits, f"no error.message kept={L['limit']} total=4000 field; fields={fields[:3]}"
    assert (payload.get("error") or {}).get("code") == "E_FAIL", f"error code lost: {payload.get('error')}"
    return True, f"path={hits[0].get('path')} kept={hits[0].get('kept')} total=4000 code=E_FAIL"


def c4():
    L = load()
    outputs = {f"k{i}": "Y" * 2000 for i in range(40)}
    ar = make_result(
        L,
        status=pick_status(L["AR"], "success"),
        summary="probe",
        outputs=outputs,
    )
    payload, text, _dump = payload_of(call_conv(L, ar))
    tr = find_truncation(payload)
    assert isinstance(tr, dict), f"no truncation block for many long fields: {text[:120]}"
    fields = tr.get("fields") or []
    count = tr.get("field_count")
    assert isinstance(count, int) and count >= 10, f"field_count too small: {count}"
    assert len(fields) <= L["seq"], f"field facts unbounded: {len(fields)} > {L['seq']}"
    if count > len(fields):
        assert tr.get("omitted_fields") == count - len(fields), f"omitted_fields wrong: {tr.get('omitted_fields')}"
    return True, f"field_count={count} fields={len(fields)} omitted={tr.get('omitted_fields')} bound={L['seq']}"


def c5():
    L = load()
    path = "/tmp/probe-output.txt"
    ar = make_result(
        L,
        status=pick_status(L["AR"], "success"),
        summary="probe",
        outputs={"source": "file_module", "path": path, "data": "Z" * 5000},
    )
    payload, text, _dump = payload_of(call_conv(L, ar))
    tr = find_truncation(payload)
    assert isinstance(tr, dict), f"no truncation block for file_module output: {text[:120]}"
    assert tr.get("path") == path, f"path reference hint missing: {tr.get('path')!r}"
    return True, f"truncation.path={tr.get('path')}"


def c6():
    L = load()
    ref = None
    try:
        from openminion.modules.artifact.models import sha_to_ref

        for arg in ("0" * 64, bytes.fromhex("0" * 64)):
            try:
                candidate = sha_to_ref(arg)
                if isinstance(candidate, str) and candidate:
                    ref = candidate
                    break
            except Exception:
                continue
    except Exception:
        ref = None
    assert ref, "no canonical ref could be built"
    extra = {}
    for name in L["AR"].model_fields:
        low = name.lower()
        if "ref" in low or "artifact" in low:
            extra[name] = [ref]
    ar = make_result(
        L,
        status=pick_status(L["AR"], "success"),
        summary="probe",
        outputs={
            "source": "file_module",
            "path": "/tmp/probe-output.txt",
            "artifact_refs": [ref],
            "evidence_refs": [ref],
            "stdout_artifact": ref,
            "data": "Z" * 5000,
        },
        extra=extra,
    )
    payload, text, _dump = payload_of(call_conv(L, ar))
    tr = find_truncation(payload)
    assert isinstance(tr, dict), f"no truncation block: {text[:120]}"
    refs = tr.get("artifact_refs")
    assert refs, f"no canonical reference hint: {json.dumps(tr)[:110]}"
    assert ref in json.dumps(refs), f"reference hint lacks canonical ref: {json.dumps(refs)[:90]}"
    return True, f"artifact_refs={json.dumps(refs)[:90]}"


def c7():
    L = load()
    ar = make_result(
        L,
        status=pick_status(L["AR"], "success"),
        summary="ok",
        outputs={"data": "short output"},
    )
    payload, text, _dump = payload_of(call_conv(L, ar))
    assert payload.get("truncation") is None, f"untruncated result gained truncation block: {payload.get('truncation')}"
    assert "short output" in text, f"untruncated content lost: {text[:100]}"
    return True, f"status={payload.get('status')} truncation=None content kept"


def c8():
    L = load()
    status = pick_status(L["AR"], "error")
    ar = make_result(
        L,
        status=status,
        summary="failed",
        outputs={},
        error=make_error(L, "E_BOOM", "boom", details={"k": "v"}),
    )
    payload, text, _dump = payload_of(call_conv(L, ar))
    err = payload.get("error") or {}
    assert err.get("code") == "E_BOOM", f"error code lost: {err}"
    assert err.get("message") == "boom", f"error message lost: {err}"
    assert payload.get("status") == status, f"error status lost: {payload.get('status')}"
    assert payload.get("truncation") is None, f"short error gained truncation block: {payload.get('truncation')}"
    return True, f"status={payload.get('status')} code=E_BOOM message=boom truncation=None"


def c9():
    L = load()
    AR = L["AR"]
    status = pick_status(AR, "approval")
    extra = {}
    approval_fields = [n for n in AR.model_fields if "approv" in n.lower()]
    for name in approval_fields:
        extra[name] = True
    if status is None:
        assert approval_fields, f"no approval status literal and no approval field; statuses={status_values(AR)}"
    ar = make_result(
        L,
        status=status,
        summary="awaiting approval",
        outputs={},
        extra=extra,
    )
    payload, text, _dump = payload_of(call_conv(L, ar))
    if status is not None:
        assert payload.get("status") == status, f"approval status lost: {payload.get('status')} != {status}"
    assert payload.get("truncation") is None, f"approval neighbour gained truncation block: {payload.get('truncation')}"
    return True, f"status={payload.get('status')} approval_fields={approval_fields} truncation=None"


def c10():
    L = load()
    shot = png_file()
    keys = image_key_candidates(L)
    outputs = {"data": "Z" * 5000}
    for key in keys:
        if key.endswith("s") or key.endswith("paths") or key.endswith("files"):
            outputs[key] = [shot]
        else:
            outputs[key] = shot
    extra = {}
    for name in L["AR"].model_fields:
        if name.lower() in {k.lower() for k in keys}:
            extra[name] = shot
    ar = make_result(
        L,
        status=pick_status(L["AR"], "success"),
        summary="shot",
        outputs=outputs,
        extra=extra,
    )
    msg = call_conv(L, ar)
    payload, text, dump = payload_of(msg)
    part = find_image_part(dump)
    assert part is not None, f"no vision attachment found; dump keys={sorted(dump)}"
    tr = find_truncation(payload)
    assert isinstance(tr, dict), "text part lost its truncation facts next to the image"
    return True, f"vision part present; truncation fields={len(tr.get('fields') or [])}"


def c11():
    from scripted_provider import ScriptedProvider, configure_openminion

    import openminion

    big = "probe-big-" + ("A" * 8000) + "-END"
    length = len(big)

    def big_output() -> str:
        """Return a large deterministic text payload for truncation checks."""
        return big

    tool_obj = big_output
    decorator = getattr(openminion, "tool", None)
    if decorator is not None:
        for attempt in (
            lambda: decorator(big_output),
            lambda: decorator()(big_output),
        ):
            try:
                result = attempt()
                if result is not None:
                    tool_obj = result
                    break
            except Exception:
                continue

    def tool_names(body):
        names = []
        for entry in body.get("tools") or []:
            fn = (entry or {}).get("function") or {}
            if fn.get("name"):
                names.append(fn["name"])
        for entry in body.get("functions") or []:
            if isinstance(entry, dict) and entry.get("name"):
                names.append(entry["name"])
        return names

    state = {"calls": 0}

    def reply_fn(body):
        messages = body.get("messages") or []
        has_tool_result = any(m.get("role") in ("tool", "function") for m in messages)
        names = tool_names(body)
        if names and not has_tool_result and state["calls"] < 3:
            name = next((n for n in names if "big" in n.lower() or "probe" in n.lower()), names[0])
            state["calls"] += 1
            return {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": f"call_probe_{state['calls']}",
                        "type": "function",
                        "function": {"name": name, "arguments": "{}"},
                    }
                ],
            }
        return "done"

    def bind(sig, candidates):
        kwargs = {}
        for name, param in sig.parameters.items():
            if name == "self":
                continue
            if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
                continue
            if name in candidates and candidates[name] is not None:
                kwargs[name] = candidates[name]
                continue
            if param.default is not inspect.Parameter.empty:
                continue
            kwargs[name] = _default_for(param.annotation)
        return kwargs

    with ScriptedProvider(reply=reply_fn) as sp:
        cfg = configure_openminion(sp.base_url)
        candidates = {"config_path": cfg, "tools": [tool_obj], "tool": tool_obj}
        agent = None
        errors = []
        for tools_value in ([tool_obj], tool_obj):
            try:
                sig = inspect.signature(openminion.Agent.__init__)
                kwargs = bind(sig, dict(candidates, tools=tools_value))
                agent = openminion.Agent(**kwargs)
                break
            except Exception as exc:
                errors.append(f"{type(exc).__name__}: {exc}")
        assert agent is not None, f"Agent could not be constructed: {errors[:2]}"

        prompt = "Call the big_output tool exactly once, then reply done."
        run_candidates = {
            "prompt": prompt,
            "input": prompt,
            "message": prompt,
            "text": prompt,
            "query": prompt,
            "content": prompt,
            "tools": [tool_obj],
            "timeout_seconds": 90,
        }
        method_names = [
            n
            for n in ("run", "run_turn", "chat", "ask", "send", "turn", "execute", "invoke", "run_once")
            if callable(getattr(agent, n, None))
        ]
        assert method_names, f"no run method on Agent: {[a for a in dir(agent) if not a.startswith('_')][:20]}"
        last_error = None
        for name in method_names:
            method = getattr(agent, name)
            try:
                kwargs = bind(inspect.signature(method), run_candidates)
                result = method(**kwargs)
                if inspect.isawaitable(result):
                    result = asyncio.run(result)
                last_error = None
                break
            except Exception as exc:
                last_error = f"{name}: {type(exc).__name__}: {exc}"
                continue
        assert last_error is None, f"agent turn failed: {last_error}"

        found = None
        for body in sp.requests:
            for message in body.get("messages") or []:
                content = message.get("content")
                if isinstance(content, str) and "truncation" in content:
                    found = (message.get("role"), content)
                elif isinstance(content, list):
                    blob = json.dumps(content)
                    if "truncation" in blob:
                        found = (message.get("role"), blob)
        assert found is not None, f"no tool message with truncation facts in {len(sp.requests)} requests"
        role, content = found
        try:
            parsed = json.loads(content)
        except Exception:
            parsed = {}
        tr = find_truncation(parsed)
        assert isinstance(tr, dict), f"tool message has no truncation object: {content[:100]}"
        fields = tr.get("fields") or []
        assert fields, "truncation object without field facts"
        kept = fields[0].get("kept")
        total = fields[0].get("total")
        assert isinstance(kept, int) and 0 < kept <= 1200, f"kept not bounded: {kept}"
        assert isinstance(total, int) and length - 5 <= total <= length + 500, f"total {total} vs real {length}"
        assert len(content) < length, "tool body was not truncated at all"
        return True, f"role={role} kept={kept} total={total} real={length} calls={state['calls']}"


def c12():
    L = load()
    assert L["limit"] == 1200, f"string cap changed: {L['limit']}"
    assert L["seq"] == 16 and L["depth"] == 8, f"seq/depth caps changed: {L['seq']}/{L['depth']}"
    return True, f"STRING={L['limit']} SEQUENCE={L['seq']} DEPTH={L['depth']}"


def main():
    check(
        "c1",
        "A tool-result string longer than the 1200-char cap is rendered with truncation facts naming the field, the kept length and the original total length.",
        c1,
        bug_specific=True,
    )
    check(
        "c2",
        "A tool-result sequence longer than the item cap is rendered with truncation facts reporting the kept item count and the original item count.",
        c2,
        bug_specific=True,
    )
    check(
        "c3",
        "A long tool error message is rendered with truncation facts for the error message field while the error code is preserved.",
        c3,
        bug_specific=True,
    )
    check(
        "c4",
        "When many fields are truncated the per-field truncation facts stay bounded and the omitted field count is reported.",
        c4,
        bug_specific=True,
    )
    check("c5", "A truncated file-module tool result carries a reference hint naming the source path.", c5)
    check(
        "c6",
        "A truncated tool result with a supported canonical artifact reference carries that reference as a usable reference hint.",
        c6,
    )
    check("c7", "An ordinary untruncated tool result is passed through unchanged and carries no truncation block.", c7)
    check(
        "c8",
        "An untruncated error tool result preserves its error code, error message and error status and carries no truncation block.",
        c8,
    )
    check("c9", "An approval-pending tool result preserves its approval status and carries no truncation block.", c9)
    check(
        "c10",
        "A screenshot is attached as a separate vision content part and the text part keeps its truncation facts.",
        c10,
    )
    check(
        "c11",
        "A real truncated tool result reaches the provider chat/completions request carrying truncation facts with accurate kept and original bounds.",
        c11,
        bug_specific=True,
        scope="provider-scripted",
    )
    check(
        "c12",
        "The configured tool-message caps are unchanged by the fix (string 1200, sequence 16, depth 8).",
        c12,
    )
    print("DONE")


if __name__ == "__main__":
    main()
