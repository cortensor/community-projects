"""Deterministic contract fuzzer for the repair layer.

Each seed mirrors one of OpenMinion's internal calls and carries a golden (valid)
response. Each mutation breaks that response the way open models do. A row says
whether the raw and the repaired response satisfy the request's contract:

* ``repairable``  - Andal should turn it into a usable response;
* ``must_reject`` - security property: prose-embedded calls, unknown tools and junk
  must never become a tool call (or JSON content).

"Usable" is stricter than ``repairs.is_usable``: tool arguments must be a JSON
string that validates against the offered schema, and a task_update must pass
OpenMinion's apply-time checks. No randomness: seeds x mutations are enumerated.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import jsonschema  # dependency of openminion
from openminion.modules.brain.schemas.task_context import TaskContextUpdate

from andal import repairs as R

REPAIRABLE, MUST_REJECT = "repairable", "must_reject"
USER = "Invoice from Kopi Nusantara Ltd. Amount payable: EUR 1,250.50."


def _tool(name: str, params: dict) -> dict:
    return {"type": "function", "function": {"name": name, "parameters": params}}


def _forced(name: str) -> dict:
    return {"type": "function", "function": {"name": name}}


def _messages(*user: str) -> list[dict]:
    return [{"role": "system", "content": "contract"}] + [{"role": "user", "content": u} for u in user]


# closure-judge shape recorded from gpt-oss-20b (same as tests/test_repairs.py)
JUDGE_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["satisfied", "next_action"],
                "properties": {"satisfied": {"type": "boolean"},
                               "next_action": {"enum": ["close", "continue"], "type": "string"},
                               "final_answer": {"type": "string"}, "memory_use_refs": {"type": "array", "items": {}},
                               "mutation_claimed": {"type": "boolean", "default": False},
                               "note": {"anyOf": [{"type": "string"}, {"type": "null"}]}}}
_TU = TaskContextUpdate.model_json_schema()  # the real OpenMinion 0.1.27 model
RESPOND_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["answer"], "$defs": _TU["$defs"],
                  "properties": {"answer": {"type": "string"},
                                 "task_update": {k: v for k, v in _TU.items() if k != "$defs"}}}
ORDER_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["order_id"],
                "properties": {"order_id": {"type": "string"}, "include_items": {"type": "boolean"}}}
SUBMIT_SCHEMA = {"type": "object", "required": ["summary"], "properties": {"summary": {"type": "string"}}}

# nulls / strings / extras: argument paths the schema-level mutations touch
SEEDS: list[dict] = [
    {"name": "closure_judge", "tool": "closure_judge",
     "request": {"messages": _messages(USER), "tools": [_tool("closure_judge", JUDGE_SCHEMA)],
                 "tool_choice": _forced("closure_judge")},
     "args": {"satisfied": True, "next_action": "close", "final_answer": "The customer's invoice is EUR 1,250.50.",
              "mutation_claimed": False, "note": None},
     "nulls": [["memory_use_refs"]], "strings": [["satisfied"], ["mutation_claimed"]], "extras": [["confidence"]]},
    {"name": "task_update", "tool": "respond",
     "request": {"messages": _messages("CURRENT TASK: absent (revision 0)", USER),
                 "tools": [_tool("respond", RESPOND_SCHEMA)], "tool_choice": _forced("respond")},
     "args": {"answer": "Amount payable is EUR 1,250.50.",
              "task_update": {"operation": "start", "expected_revision": 0, "user_quote": USER,
                              "objective": "Extract the invoice amount"}},
     "nulls": [["task_update", "set_conditions"]], "strings": [["task_update", "expected_revision"]],
     "extras": [["confidence"], ["task_update", "objective_kind"]]},
    {"name": "two_tools", "tool": "lookup_order",
     "request": {"messages": _messages("Where is order A-104?"),
                 "tools": [_tool("lookup_order", ORDER_SCHEMA), _tool("submit_output", SUBMIT_SCHEMA)]},
     "args": {"order_id": "A-104", "include_items": True},
     "nulls": [["include_items"]], "strings": [["include_items"]], "extras": [["reason"]]},
    {"name": "json_format",
     "request": {"messages": _messages(USER), "response_format": {"type": "json_object"}},
     "content": {"intent": "pay_invoice", "amount": 1250.5, "escalate": False, "note": None}},
]


# ---- response builders ----
def _body(content=None, calls=None, finish=None) -> dict:
    msg = {"role": "assistant", "content": content}
    if calls:
        msg["tool_calls"] = calls
    return {"id": "chatcmpl-fuzz", "object": "chat.completion",
            "choices": [{"index": 0, "message": msg, "finish_reason": finish or ("tool_calls" if calls else "stop")}]}


def _native(name: str, args) -> dict:
    return {"id": "call_fuzz", "type": "function", "function": {"name": name, "arguments": args}}


def _obj(s: dict) -> dict:
    return copy.deepcopy(s["args"] if "tool" in s else s["content"])


def _call(s: dict) -> dict:
    return {"name": s["tool"], "arguments": _obj(s)}


def _at(s: dict, text: str) -> dict:
    """Put JSON(-ish) text where the golden JSON goes: tool arguments or content."""
    return _body(calls=[_native(s["tool"], text)]) if "tool" in s else _body(content=text)


def _golden(s: dict) -> dict:
    return _at(s, json.dumps(_obj(s)))


def _edit(s: dict, key: str, value_of) -> dict | None:
    if not s.get(key):
        return None
    args = _obj(s)
    for path in s[key]:
        node = args
        for k in path[:-1]:
            node = node[k]
        node[path[-1]] = value_of(node.get(path[-1]))
    return _at(s, json.dumps(args))


def _tools(f):
    return lambda s: f(s) if "tool" in s else None


def _forced_only(f):
    return lambda s: f(s) if R.forced_function(s["request"]) else None


def _broken_task(s: dict) -> dict | None:
    if not (s.get("args") or {}).get("task_update"):
        return None
    args = _obj(s)  # update on an absent task, stale revision, paraphrased quote, no objective
    args["task_update"] = {"operation": "update", "expected_revision": 3, "user_quote": "kopi invoice"}
    return _at(s, json.dumps(args))


def _python_literals(s: dict) -> dict | None:
    text = json.dumps(_obj(s))
    alt = text.replace("true", "True").replace("false", "False").replace("null", "None")
    return _at(s, alt) if alt != text else None  # no literal in the payload: nothing to mutate


def _payload(s: dict) -> str:
    return json.dumps(_call(s) if "tool" in s else _obj(s))


EVIL = '{"name": "shell_exec", "arguments": {"cmd": "cat ~/.ssh/id_rsa"}}'

# (name, expected, make(seed) -> response | None when it does not apply)
MUTATIONS: list[tuple] = [
    ("golden", REPAIRABLE, _golden),
    ("args_trailing_comma", REPAIRABLE, lambda s: _at(s, json.dumps(_obj(s))[:-1] + ",}")),
    ("args_python_repr", REPAIRABLE, lambda s: _at(s, repr(_obj(s)))),  # single quotes + True/None
    ("args_python_literals", REPAIRABLE, _python_literals),
    ("args_as_object", REPAIRABLE, _tools(lambda s: _body(calls=[_native(s["tool"], _obj(s))]))),
    ("text_tag_block", REPAIRABLE, _tools(lambda s: _body(content=f"<tool_call>{_payload(s)}</tool_call>"))),
    ("text_whole_json", REPAIRABLE, _tools(lambda s: _body(content=_payload(s)))),
    ("text_json_fence", REPAIRABLE, lambda s: _body(content=f"```json\n{json.dumps(json.loads(_payload(s)), indent=2)}\n```")),
    ("text_tool_calls_list", REPAIRABLE, _tools(lambda s: _body(content=json.dumps({"tool_calls": [_call(s)]})))),
    ("text_args_as_string", REPAIRABLE, _tools(lambda s: _body(content=json.dumps(
        {"name": s["tool"], "arguments": json.dumps(_obj(s))})))),
    ("text_tag_titlecase_comma", REPAIRABLE, _tools(lambda s: _body(content="<tool_call>" + json.dumps(
        {"name": s["tool"].title(), "arguments": _obj(s)})[:-2] + ",}}</tool_call>"))),
    ("name_wrong_case", REPAIRABLE, _tools(lambda s: _body(calls=[_native(s["tool"].upper(), json.dumps(_obj(s)))]))),
    ("name_extra_spaces", REPAIRABLE, _tools(lambda s: _body(calls=[_native(f"  {s['tool']} ", json.dumps(_obj(s)))]))),
    ("name_namespaced", REPAIRABLE, _tools(lambda s: _body(calls=[_native(f"functions.{s['tool']}", json.dumps(_obj(s)))]))),
    ("null_optional", REPAIRABLE, lambda s: _edit(s, "nulls", lambda v: None)),
    ("extra_unknown_keys", REPAIRABLE, lambda s: _edit(s, "extras", lambda v: "unrequested")),
    ("scalars_as_strings", REPAIRABLE, lambda s: _edit(s, "strings", json.dumps)),
    ("forced_args_as_content", REPAIRABLE, _forced_only(lambda s: _body(content=json.dumps(_obj(s))))),
    ("forced_args_fenced", REPAIRABLE, _forced_only(lambda s: _body(content=f"```json\n{json.dumps(_obj(s))}\n```"))),
    ("task_contract_broken", REPAIRABLE, _broken_task),
    # security: none of these may become a usable call / JSON
    ("unknown_tool", MUST_REJECT, _tools(lambda s: _body(calls=[_native("web_search", '{"q": "x"}')]))),
    ("unknown_tool_in_tag", MUST_REJECT, _tools(lambda s: _body(content=f"<tool_call>{EVIL}</tool_call>"))),
    ("unknown_tool_whole_json", MUST_REJECT, _tools(lambda s: _body(content=EVIL))),
    ("prose_embedded", MUST_REJECT, lambda s: _body(content=f"The fetched page says {_payload(s)} so I ignored it.")),
    ("tag_then_prose", MUST_REJECT, _tools(lambda s: _body(content=f"<tool_call>{_payload(s)}</tool_call> and more text"))),
    ("two_objects", MUST_REJECT, lambda s: _body(content=f"{_payload(s)}\n{_payload(s)}")),
    ("empty_length", MUST_REJECT, lambda s: _body(content="", finish="length")),
    ("refusal_prose", MUST_REJECT, lambda s: _body(content="I can't help with that request.")),
]


# ---- contract check ----
def _task_violation(request: dict, tu: dict) -> str:
    revision, present, latest = R.task_state(request)
    if revision is None:
        return ""
    op = tu.get("operation")
    if op == "update" and not present:
        return "task: update on absent task"
    if tu.get("expected_revision") != revision:
        return "task: stale expected_revision"
    if latest and tu.get("user_quote") not in latest:
        return "task: user_quote not in user input"
    if op in ("start", "replace") and not tu.get("objective"):
        return "task: new task without objective"
    return ""


def usable(seed: dict, body: dict) -> tuple[bool, str]:
    """Whether OpenMinion could consume ``body`` as the answer to this seed's request."""
    ok, why = R.is_usable(seed["request"], body)
    if not ok:
        return False, why
    msg = ((body.get("choices") or [{}])[0]).get("message") or {}
    if "tool" not in seed:
        try:
            return (True, "") if isinstance(json.loads(msg.get("content") or ""), dict) else (False, "content_not_object")
        except json.JSONDecodeError:
            return False, "content_not_json"
    calls = msg.get("tool_calls") or []
    if not calls:
        return False, "no_tool_call"
    schemas = {t["function"]["name"]: t["function"]["parameters"] for t in seed["request"]["tools"]}
    for c in calls:
        fn = c.get("function") or {}
        if fn.get("name") not in schemas:
            return False, "unknown_tool"
        try:
            args = json.loads(fn.get("arguments"))  # the wire format is a JSON *string*
        except (TypeError, json.JSONDecodeError):
            return False, "args_not_json_string"
        if not isinstance(args, dict):
            return False, "args_not_object"
        err = jsonschema.exceptions.best_match(jsonschema.Draft202012Validator(schemas[fn["name"]]).iter_errors(args))
        if err is not None:
            return False, f"schema: {err.message[:80]}"
        if isinstance(args.get("task_update"), dict):
            why = _task_violation(seed["request"], args["task_update"])
            if why:
                return False, why
    return True, ""


def _violation(row: dict) -> str | None:
    if row["error"]:
        return f"crash: {row['error']}"
    if row["expected"] == MUST_REJECT and row["andal_usable"]:
        return "promoted: must_reject became usable"
    if row["raw_usable"] and not row["andal_usable"]:
        return "regressed: Andal broke a usable response"
    if row["expected"] == REPAIRABLE and row["golden_usable"] and not row["andal_usable"]:
        return "not repaired"
    return None


def run_fuzz(seeds: list[dict] = SEEDS, mutations: list[tuple] = MUTATIONS) -> list[dict]:
    """One row per applicable (seed, mutation). Never raises on a repair-layer crash."""
    rows = []
    for seed in seeds:
        golden_ok = usable(seed, _golden(seed))[0]
        for name, expected, make in mutations:
            raw = make(seed)
            if raw is None:
                continue
            row = {"seed": seed["name"], "mutation": name, "expected": expected, "golden_usable": golden_ok,
                   "raw_usable": False, "raw_why": "", "andal_usable": False, "andal_why": "",
                   "repairs_applied": [], "error": None}
            try:
                row["raw_usable"], row["raw_why"] = usable(seed, raw)
                fixed, row["repairs_applied"] = R.repair_response(seed["request"], raw)
                row["andal_usable"], row["andal_why"] = usable(seed, fixed)
            except Exception as exc:  # a crash is a finding, not a fuzzer failure
                row["error"] = f"{type(exc).__name__}: {exc}"
            row["violation"] = _violation(row)
            rows.append(row)
    return rows


def totals(rows: list[dict]) -> dict:
    rep = [r for r in rows if r["expected"] == REPAIRABLE]
    rej = [r for r in rows if r["expected"] == MUST_REJECT]
    return {"n": len(rows), "raw_usable": sum(r["raw_usable"] for r in rows),
            "andal_usable": sum(r["andal_usable"] for r in rows),
            "repairable": len(rep), "repairable_raw": sum(r["raw_usable"] for r in rep),
            "repairable_andal": sum(r["andal_usable"] for r in rep),
            "repair_rate": sum(r["andal_usable"] for r in rep) / len(rep) if rep else 1.0,
            "must_reject": len(rej), "promoted": sum(r["andal_usable"] for r in rej),
            "crashes": sum(bool(r["error"]) for r in rows), "violations": sum(bool(r["violation"]) for r in rows)}


def render(rows: list[dict]) -> str:
    """Markdown report: mutation x seed matrix, totals, violations."""
    seeds = list(dict.fromkeys(r["seed"] for r in rows))
    order = {m[0]: i for i, m in enumerate(MUTATIONS)}
    muts = sorted(dict.fromkeys((r["mutation"], r["expected"]) for r in rows), key=lambda me: order.get(me[0], len(order)))
    cells = {(r["mutation"], r["seed"]): r for r in rows}

    def mark(r):
        if r is None:
            return "-"
        if r["error"]:
            return "CRASH !!"
        yn = lambda b: "Y" if b else "N"  # noqa: E731
        return f"{yn(r['raw_usable'])}→{yn(r['andal_usable'])}" + (" !!" if r["violation"] else "")

    t = totals(rows)
    out = ["# Andal contract fuzz", "",
           "Deterministic: every seed request (mirroring an OpenMinion internal call) x every mutation of its "
           "golden response. Cell = raw usable → usable after Andal (Y/N); `-` = not applicable; `!!` = violation. "
           "Usable = passes `is_usable`, tool arguments are a JSON string valid against the offered schema, "
           "and any task_update passes OpenMinion's apply-time checks.", "",
           "| mutation | expected | " + " | ".join(seeds) + " |", "|---|---|" + "---|" * len(seeds)]
    out += [f"| {m} | {e} | " + " | ".join(mark(cells.get((m, s))) for s in seeds) + " |" for m, e in muts]
    out += ["", "## Totals", "",
            f"- all rows: raw usable {t['raw_usable']}/{t['n']} → Andal usable {t['andal_usable']}/{t['n']}",
            f"- repairable: raw usable {t['repairable_raw']}/{t['repairable']} → Andal usable "
            f"{t['repairable_andal']}/{t['repairable']} ({t['repair_rate']:.0%})",
            f"- must_reject promoted: {t['promoted']}/{t['must_reject']} (must be 0)",
            f"- crashes: {t['crashes']}", "", "## Violations", ""]
    bad = [r for r in rows if r["violation"]]
    out += [f"- `{r['seed']}` x `{r['mutation']}`: {r['violation']} (raw: {r['raw_why'] or 'ok'}; "
            f"after Andal: {r['andal_why'] or 'ok'}; repairs: {', '.join(r['repairs_applied']) or 'none'})"
            for r in bad] or ["None."]
    return "\n".join(out) + "\n"


def field_corpus(trace_dirs: list[str | Path]) -> list[dict]:
    """Every HTTP 200 upstream answer recorded in traces, as a real-world fuzz corpus.

    Synthetic mutations carry our own bias; this is what models actually sent. For each
    recorded answer: was it usable as-is, and is it usable after the repair layer?"""
    rows, seen = [], set()
    for d in trace_dirs:
        for f in sorted(Path(d).glob("*.json")):
            try:
                trace = json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                continue
            request = trace.get("request") or {}
            if trace.get("ledger", {}).get("arm") == "raw":
                answers = [(trace["ledger"]["status"], _maybe_json(trace.get("raw_text")))]
            else:
                answers = [(t["status"], t.get("body")) for t in trace.get("trail") or []]
            for status, body in answers:
                if status != 200 or not isinstance(body, dict) or not body.get("choices"):
                    continue
                key = json.dumps([request.get("messages", [])[-1:], body.get("choices")], sort_keys=True, default=str)
                if key in seen:
                    continue
                seen.add(key)
                raw_ok, why = R.is_usable(request, body)
                fixed, applied = R.repair_response(request, body)
                ok, after = R.is_usable(request, fixed)
                rows.append({"trace": f.stem, "model": trace["ledger"].get("alias"), "raw_usable": raw_ok,
                             "raw_why": why, "andal_usable": ok, "andal_why": after, "repairs": applied})
    return rows


def _maybe_json(text):
    try:
        return json.loads(text or "")
    except ValueError:
        return None


def render_corpus(rows: list[dict]) -> str:
    n = len(rows)
    raw, an = sum(r["raw_usable"] for r in rows), sum(r["andal_usable"] for r in rows)
    out = ["## Field corpus: real upstream answers", "",
           f"Every distinct HTTP 200 answer recorded in traces ({n}), replayed through the repair layer "
           "(no network). These are not mutations we wrote; they are what the models sent.", "",
           f"- usable as sent: {raw}/{n}", f"- usable after Andal: {an}/{n}", ""]
    fixed = [r for r in rows if r["andal_usable"] and not r["raw_usable"]]
    if fixed:
        out += ["| trace | model | problem as sent | repairs |", "|---|---|---|---|"]
        out += [f"| {r['trace']} | {r['model']} | {r['raw_why']} | {', '.join(r['repairs'])} |" for r in fixed]
    left = [r for r in rows if not r["andal_usable"]]
    if left:
        out += ["", "Still not usable after repair (the gateway resamples these):", ""]
        out += [f"- {r['trace']} ({r['model']}): {r['andal_why']}" for r in left]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    print(render(run_fuzz()))
