#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #790.

Checks the tool-message compactor contract shipped in the fix:
  * truncated fields report bounded facts (kept/total),
  * many truncated fields stay bounded with omitted_fields,
  * reference hints (file path / canonical artifact refs) are attached,
  * ordinary / error / approval neighbours are untouched,
  * a screenshot stays a separate vision attachment,
  * a real truncated tool result reaches the provider request with bounds.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import sys
import tempfile
import typing
from pathlib import Path

PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _clean(value: object) -> str:
    return " ".join(str(value).split())[:300]


def emit(cid, claim, ok, observed, bug_specific, scope):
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


def check(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        ok, observed = fn()
    except Exception as exc:  # noqa: BLE001
        ok, observed = False, f"EXC {type(exc).__name__}: {exc}"
    emit(cid, claim, ok, observed, bug_specific, scope)


# --------------------------------------------------------------------------- helpers
def load():
    from openminion.modules.brain.constants import (
        TOOL_MESSAGE_DEPTH_LIMIT,
        TOOL_MESSAGE_SEQUENCE_LIMIT,
        TOOL_MESSAGE_STRING_LIMIT,
    )
    from openminion.modules.brain.loop.tools.messages import action_result_to_tool_message
    from openminion.modules.brain.schemas import ActionError, ActionResult

    return ActionResult, ActionError, action_result_to_tool_message, TOOL_MESSAGE_STRING_LIMIT, (
        TOOL_MESSAGE_SEQUENCE_LIMIT,
        TOOL_MESSAGE_DEPTH_LIMIT,
    )


def status_values(ActionResult):
    try:
        ann = ActionResult.model_fields["status"].annotation
    except Exception:
        return None
    args = [a for a in typing.get_args(ann) if isinstance(a, str)]
    return args or None


def pick_status(ActionResult, kind):
    vals = status_values(ActionResult)
    if vals:
        for v in vals:
            low = str(v).lower()
            if kind == "success" and ("success" in low or low == "ok"):
                return v
            if kind == "error" and ("error" in low or "fail" in low):
                return v
            if kind == "approval" and "approv" in low:
                return v
        return None
    return {"success": "success", "error": "error", "approval": "approval_required"}[kind]


def make_result(ActionResult, ActionError, status="success", summary="", outputs=None, error=None, extra=None):
    want = {"status": status, "summary": summary, "outputs": outputs if outputs is not None else {}, "error": error}
    want.update(extra or {})
    kwargs = {k: v for k, v in want.items() if k in ActionResult.model_fields}
    for name, field in ActionResult.model_fields.items():
        if name in kwargs:
            continue
        if field.is_required():
            ann = field.annotation
            if ann is bool:
                kwargs[name] = True
            elif ann is int:
                kwargs[name] = 0
            elif ann is str:
                kwargs[name] = ""
            else:
                kwargs[name] = {}
    return ActionResult(**kwargs)


def make_error(ActionError, code, message, details=None):
    kwargs = {}
    for name, field in ActionError.model_fields.items():
        if name == "code":
            kwargs[name] = code
        elif name == "message":
            kwargs[name] = message
        elif name == "details":
            kwargs[name] = details if details is not None else {}
        elif field.is_required():
            ann = field.annotation
            kwargs[name] = "" if ann is str else ({} if ann is dict else None)
    try:
        return ActionError(**kwargs)
    except Exception:
        return ActionError(**{k: v for k, v in kwargs.items() if k in ("code", "message")})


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
    import base64

    path.write_bytes(base64.b64decode(PNG_B64))
    return str(path)


# --------------------------------------------------------------------------- checks
def c1():
    ActionResult, ActionError, conv, limit, _seq, _depth = load()
    total = 5000
    ar = make_result(ActionResult, ActionError, status=pick_status(ActionResult, "success"), summary="probe", outputs={"data": "X" * total})
    payload, text, _dump = payload_of(conv("probe_tool", ar))
    tr = find_truncation(payload) or find_truncation(json.loads(text)) if text.strip().startswith("{") else find_truncation(payload)
    assert isinstance(tr, dict), f"no truncation block in tool message: {text[:200]}"
    assert tr.get("truncated") is True, f"truncation not flagged: {tr}"
    fields = tr.get("fields") or []
    hits = [f for f in fields if f.get("kind") == "string" and f.get("total") == total and f.get("kept") == limit]
    assert hits, f"no string field kept={limit} total={total}; fields={fields[:4]}"
    return True, f"path={hits[0].get('path')} kept={hits[0].get('kept')} total={hits[0].get('total')} limit={limit}"


def c2():
    ActionResult, ActionError, conv, _limit, seq_limit, _depth = load()
    items = [f"item-{i}" for i in range(5000)]
    ar = make_result(ActionResult, ActionError, status=pick_status(ActionResult, "success"), summary="probe", outputs={"data": items})
    payload, text, _dump = payload_of(conv("probe_tool", ar))
    tr = find_truncation(payload)
    assert isinstance(tr, dict), f"no truncation block for long sequence: {text[:200]}"
    fields = tr.get("fields") or []
    hits = [f for f in fields if f.get("total") == 5000 and f.get("kept") == seq_limit]
    assert hits, f"no sequence field kept={seq_limit} total=5000; fields={fields[:4]}"
    return True, f"path={hits[0].get('path')} kind={hits[0].get('kind')} kept={hits[0].get('kept')} total={hits[0].get('total')}"


def c3():
    ActionResult, ActionError, conv, limit, _seq, _depth = load()
    text = "E" * 4000
    ar = make_result(
        ActionResult,
        ActionError,
        status=pick_status(ActionResult, "error"),
        summary="failed",
        error=make_error(ActionError, "E_FAIL", text),
    )
    payload, raw, _dump = payload_of(conv("probe_tool", ar))
    tr = find_truncation(payload)
    assert isinstance(tr, dict), f"no truncation block for long error message: {raw[:200]}"
    fields = tr.get("fields") or []
    hits = [f for f in fields if str(f.get("path", "")).endswith("error.message") and f.get("total") == 4000 and f.get("kept") == limit]
    assert hits, f"no error.message field kept={limit} total=4000; fields={fields[:4]}"
    assert payload.get("error", {}).get("code") == "E_FAIL", f"error code lost: {payload.get('error')}"
    return True, f"path={hits[0].get('path')} kept={hits[0].get('kept')} total={hits[0].get('total')} code=E_FAIL"


def c4():
    ActionResult, ActionError, conv, _limit, seq_limit, _depth = load()
    outputs = {f"k{i}": "Y" * 2000 for i in range(40)}
    ar = make_result(ActionResult, ActionError, status=pick_status(ActionResult, "success"), summary="probe", outputs=outputs)
    payload, text, _dump = payload_of(conv("probe_tool", ar))
    tr = find_truncation(payload)
    assert isinstance(tr, dict), f"no truncation block for many long fields: {text[:200]}"
    fields = tr.get("fields") or []
    count = tr.get("field_count")
    assert isinstance(count, int) and count >= 10, f"field_count too small: {count}"
    assert len(fields) <= seq_limit, f"field facts not bounded: {len(fields)} > {seq_limit}"
    if count > len(fields):
        assert tr.get("omitted_fields") == count - len(fields), f"omitted_fields wrong: {tr.get('omitted_fields')}"
    return True, f"field_count={count} fields={len(fields)} omitted_fields={tr.get('omitted_fields')} bound={seq_limit}"


def c5():
    ActionResult, ActionError, conv, _limit, _seq, _depth = load()
    path = "/tmp/probe-output.txt"
    ar = make_result(
        ActionResult,
        ActionError,
        status=pick_status(ActionResult, "success"),
        summary="probe",
        outputs={"source": "file_module", "path": path, "data": "Z" * 5000},
    )
    payload, text, _dump = payload_of(conv("probe_tool", ar))
    tr = find_truncation(payload)
    assert isinstance(tr, dict), f"no truncation block for file_module output: {text[:200]}"
    assert tr.get("path") == path, f"reference path hint missing/wrong: {tr.get('path')!r}"
    return True, f"truncation.path={tr.get('path')}"


def c6():
    ActionResult, ActionError, conv, _limit, _seq, _depth = load()
    try:
        from openminion.modules.artifact.models import sha_to_ref
    except Exception:
        sha_to_ref = None
    ref = sha_to_ref("0123456789abcdef" * 4) if sha_to_ref else "artifact://sha256:" + "0" * 64
    extra = {}
    for name in ActionResult.model_fields:
        low = name.lower()
        if "ref" in low or "artifact" in low:
            field = ActionResult.model_fields[name]
            ann = field.annotation
            try:
                extra[name] = [ref] if ann is not str else ref
            except Exception:
                continue
    ar = make_result(
        ActionResult,
        ActionError,
        status=pick_status(ActionResult, "success"),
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
    payload, text, _dump = payload_of(conv("probe_tool", ar))
    tr = find_truncation(payload)
    assert isinstance(tr, dict), f"no truncation block: {text[:200]}"
    refs = tr.get("artifact_refs")
    assert refs, f"no canonical reference hint in truncation: {tr}"
    flat = json.dumps(refs)
    assert ref in flat, f"reference hint does not carry the canonical ref: {flat[:160]}"
    return True, f"artifact_refs={flat[:160]}"


def c7():
    ActionResult, ActionError, conv, _limit, _seq, _depth = load()
    ar = make_result(
        ActionResult,
        ActionError,
        status=pick_status(ActionResult, "success"),
        summary="ok",
        outputs={"data": "short output"},
    )
    payload, text, _dump = payload_of(conv("probe_tool", ar))
    assert payload.get("truncation") is None, f"untruncated result gained truncation block: {payload.get('truncation')}"
    assert "short output" in text, f"untruncated content not preserved: {text[:160]}"
    return True, f"status={payload.get('status')} truncation=None content preserved"


def c8():
    ActionResult, ActionError, conv, _limit, _seq, _depth = load()
    status = pick_status(ActionResult, "error")
    ar = make_result(
        ActionResult,
        ActionError,
        status=status,
        summary="failed",
        outputs={},
        error=make_error(ActionError, "E_BOOM", "boom", details={"k": "v"}),
    )
    payload, text, _dump = payload_of(conv("probe_tool", ar))
    err = payload.get("error") or {}
    assert err.get("code") == "E_BOOM", f"error code lost: {err}"
    assert err.get("message") == "boom", f"error message lost: {err}"
    assert payload.get("status") == status, f"error status lost: {payload.get('status')}"
    assert payload.get("truncation") is None, f"short error gained truncation block: {payload.get('truncation')}"
    return True, f"status={payload.get('status')} code=E_BOOM message=boom truncation=None"


def c9():
    ActionResult, ActionError, conv, _limit, _seq, _depth = load()
    literals = status_values(ActionResult)
    candidates = []
    if literals:
        candidates += [v for v in literals if "approv" in str(v).lower()]
    candidates += ["approval_required", "pending_approval", "awaiting_approval", "needs_approval", "approval"]
    built = None
    errors = []
    for candidate in candidates:
        try:
            ar = make_result(ActionResult, ActionError, status=candidate, summary="awaiting approval", outputs={})
            built = (candidate, ar)
            break
        except Exception as exc:
            errors.append(f"{candidate}: {type(exc).__name__}")
    if built is None:
        return False, f"no approval status constructible; literals={literals} tried={errors[:3]}"
    status, ar = built
    payload, text, _dump = payload_of(conv("probe_tool", ar))
    assert payload.get("status") == status, f"approval status lost: {payload.get('status')} != {status}"
    assert payload.get("truncation") is None, f"approval neighbour gained truncation block: {payload.get('truncation')}"
    return True, f"status={payload.get('status')} preserved, truncation=None"


def c10():
    ActionResult, ActionError, conv, _limit, _seq, _depth = load()
    shot = png_file()
    extra = {}
    candidates = [
        [shot],
        shot,
        [shot.encode()],
    ]
    names = [
        name
        for name in ActionResult.model_fields
        if any(k in name.lower() for k in ("image", "screenshot", "attachment", "media", "vision", "file"))
    ]
    built = None
    for name in names:
        for value in candidates:
            try:
                ar = make_result(
                    ActionResult,
                    ActionError,
                    status=pick_status(ActionResult, "success"),
                    summary="shot",
                    outputs={
                        "image_path": shot,
                        "images": [shot],
                        "screenshot": shot,
                        "screenshot_path": shot,
                        "attachments": [shot],
                        "files": [shot],
                        "data": "Z" * 5000,
                    },
                    extra={name: value},
                )
                built = ar
                break
            except Exception:
                continue
        if built is not None:
            break
    if built is None:
        built = make_result(
            ActionResult,
            ActionError,
            status=pick_status(ActionResult, "success"),
            summary="shot",
            outputs={
                "image_path": shot,
                "images": [shot],
                "screenshot": shot,
                "screenshot_path": shot,
                "attachments": [shot],
                "files": [shot],
                "data": "Z" * 5000,
            },
        )
    msg = conv("probe_tool", built)
    payload, text, dump = payload_of(msg)
    part = find_image_part(dump)
    assert part is not None, f"no separate vision attachment in message; keys={sorted(dump)}"
    tr = find_truncation(payload)
    assert isinstance(tr, dict), "text part lost truncation facts next to the image"
    return True, f"vision part present, text truncation kept total={tr.get('fields', [{}])[0].get('total')}"


def c11():
    from scripted_provider import ScriptedProvider, configure_openminion

    import openminion

    big = "".join(f"probe-line-{i:04d}-payload\n" for i in range(200))
    length = len(big)

    def big_output() -> str:
        """Return a large deterministic text payload."""
        return big

    tool_obj = big_output
    try:
        from openminion import tool as tool_dec

        for maker in (lambda f: tool_dec(f), lambda f: tool_dec()(f)):
            try:
                tool_obj = maker(big_output)
                break
            except Exception:
                continue
    except Exception:
        tool_obj = big_output

    state = {"calls": 0}

    def reply_fn(body):
        messages = body.get("messages") or []
        has_tool_result = any(m.get("role") in ("tool", "function") for m in messages)
        names = []
        for entry in body.get("tools") or []:
            fn = (entry or {}).get("function") or {}
            if fn.get("name"):
                names.append(fn["name"])
        if not has_tool_result and names and state["calls"] < 3:
            name = next((n for n in names if "big" in n.lower()), names[0])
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

    def construct(cls, cfg, tools):
        sig = inspect.signature(cls.__init__)
        names = [n for n in sig.parameters if n != "self"]
        kwargs = {}
        if "config_path" in names:
            kwargs["config_path"] = cfg
        tool_param = next((n for n in names if "tool" in n.lower()), None)
        if tool_param:
            kwargs[tool_param] = tools
        for name, param in sig.parameters.items():
            if name == "self" or name in kwargs:
                continue
            if param.kind is param.VAR_KEYWORD:
                continue
            if param.default is inspect.Parameter.empty:
                if "config" in name.lower() or "path" in name.lower():
                    kwargs[name] = cfg
                elif "tool" in name.lower():
                    kwargs[name] = tools
                elif param.annotation is bool:
                    kwargs[name] = False
                elif param.annotation is int:
                    kwargs[name] = 0
                elif param.annotation is str:
                    kwargs[name] = ""
                else:
                    kwargs[name] = None
        return cls(**kwargs)

    with ScriptedProvider(reply=reply_fn) as sp:
        cfg = configure_openminion(sp.base_url)
        agent = construct(openminion.Agent, cfg, [tool_obj])
        method = None
        for name in ("run", "run_turn", "chat", "ask", "send", "turn", "execute", "invoke", "run_once", "__call__"):
            fn = getattr(agent, name, None)
            if callable(fn):
                method = fn
                break
        assert method is not None, f"no run method on Agent: {[a for a in dir(agent) if not a.startswith('_')][:25]}"
        try:
            params = inspect.signature(method).parameters
            if "tools" in params:
                result = method("Call the big_output tool once, then say done.", tools=[tool_obj])
            else:
                result = method("Call the big_output tool once, then say done.")
            if inspect.isawaitable(result):
                result = asyncio.run(result)
        except Exception as exc:
            raise AssertionError(f"agent run failed: {type(exc).__name__}: {exc}") from exc

        found = None
        for body in sp.requests:
            for message in body.get("messages") or []:
                content = message.get("content")
                if isinstance(content, str) and "truncation" in content:
                    found = (message.get("role"), content)
        assert found is not None, f"no tool message with truncation facts in {len(sp.requests)} provider requests"
        role, content = found
        try:
            parsed = json.loads(content)
        except Exception:
            parsed = {}
        tr = find_truncation(parsed)
        assert isinstance(tr, dict), f"tool message has no truncation object: {content[:200]}"
        fields = tr.get("fields") or []
        assert fields, "truncation object without fields"
        kept = fields[0].get("kept")
        total = fields[0].get("total")
        assert kept is not None and kept <= 1200, f"kept not bounded: {kept}"
        assert total is not None and total >= length - 200, f"total {total} does not reflect real output length {length}"
        assert len(content) < length * 2, "tool body was not truncated at all"
        return True, (
            f"role={role} kept={kept} total={total} real_len={length} tool_calls={state['calls']} requests={len(sp.requests)}"
        )


def c12():
    ActionResult, ActionError, conv, limit, seq_limit, depth_limit = load()
    assert limit == 1200, f"configured string cap changed: {limit}"
    assert seq_limit == 16 and depth_limit == 8, f"sequence/depth caps changed: {seq_limit}/{depth_limit}"
    return True, f"TOOL_MESSAGE_STRING_LIMIT={limit} SEQUENCE={seq_limit} DEPTH={depth_limit}"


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
        "A long tool error message is rendered with truncation facts for the error.message field while the error code is preserved.",
        c3,
        bug_specific=True,
    )
    check(
        "c4",
        "When many fields are truncated the per-field truncation facts stay bounded and the omitted field count is reported.",
        c4,
        bug_specific=True,
    )
    check(
        "c5",
        "A truncated file-module tool result carries a reference hint naming the source path.",
        c5,
    )
    check(
        "c6",
        "A truncated tool result with a supported canonical artifact reference carries that reference as a usable reference hint.",
        c6,
    )
    check(
        "c7",
        "An ordinary untruncated tool result is passed through unchanged and carries no truncation block.",
        c7,
    )
    check(
        "c8",
        "An untruncated error tool result preserves its error code, error message and error status and carries no truncation block.",
        c8,
    )
    check(
        "c9",
        "An approval-pending tool result preserves its approval status and carries no truncation block.",
        c9,
    )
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
