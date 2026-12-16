#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #803.

Defect: Agent._coerce_output validated the raw reply text, then recovered the
first JSON object and validated again; when the recovered object ALSO failed the
schema its ValidationError was discarded and the FIRST error (always
"json_invalid ... expected value at line 1 column 1") was raised instead.

Contract verified here (maintainer acceptance note + PR #810 tests):
  c1 wrapped schema-invalid JSON -> ("missing", ("summary",))
  c2 raw schema-invalid JSON     -> ("missing", ("summary",))
  c3 non-JSON reply              -> ("json_invalid", ())
  c4 all three preserve raw_text
  c5 all three chain a pydantic ValidationError
  c6 the chained ValidationError is the one reported in validation_error
  c7 a healthy reply parses through Agent.run (public SDK)
  c8 both healthy objects (wrapped + raw) parse through the coercion path
"""
from __future__ import annotations

import inspect
import json
from typing import Any

from pydantic import BaseModel, ValidationError

try:
    from openminion import Agent, AgentOutputValidationError
except Exception:  # pragma: no cover - fallback for the packaged module path
    try:
        from openminion.api.agent import Agent, AgentOutputValidationError
    except Exception:
        from openminion.api import Agent, AgentOutputValidationError  # type: ignore

from scripted_provider import ScriptedProvider, configure_openminion

WRAPPED_BAD = 'agent: {"sentiment": "neutral"}'
RAW_BAD = '{"sentiment": "neutral"}'
NON_JSON = "not json at all"
WRAPPED_OK = 'agent: {"summary": "ok", "sentiment": "neutral"}'
RAW_OK = '{"summary": "ok", "sentiment": "neutral"}'

MISSING_SUMMARY = [("missing", ("summary",))]
JSON_INVALID = [("json_invalid", ())]

CURRENT = {"reply": ""}
CFG: Any = None
CONFIG_ERROR = ""


def _reply(request_body: Any = None) -> str:
    return CURRENT["reply"]


class ReplyModel(BaseModel):
    summary: str
    sentiment: str


def emit(cid: str, claim: str, ok: Any, observed: Any,
         bug_specific: bool = False, scope: str = "here") -> bool:
    payload = {
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": str(observed).replace("\n", " ").replace("\r", " ")[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }
    print("CHECK " + json.dumps(payload, ensure_ascii=False), flush=True)
    return bool(ok)


def run_check(cid: str, claim: str, fn, bug_specific: bool = False,
              scope: str = "here") -> bool:
    try:
        ok, observed = fn()
    except Exception as exc:  # noqa: BLE001
        ok, observed = False, f"{type(exc).__name__}: {exc}"
    return emit(cid, claim, ok, observed, bug_specific, scope)


# --------------------------------------------------------------------------
# Agent construction / invocation helpers (signature driven, no assumptions)
# --------------------------------------------------------------------------
DEFAULTS = {
    "name": "probe-agent",
    "instructions": "Reply with a single JSON object.",
    "description": "probe agent",
    "system_prompt": "Reply with a single JSON object.",
    "prompt": "evaluate",
    "task": "evaluate",
}


def _agent_params() -> dict:
    try:
        return dict(inspect.signature(Agent.__init__).parameters)
    except (TypeError, ValueError):
        return {}


def _filter_kwargs(kw: dict) -> dict:
    params = _agent_params()
    if not params:
        return dict(kw)
    if any(p.kind is p.VAR_KEYWORD for p in params.values()):
        return dict(kw)
    return {k: v for k, v in kw.items() if k in params}


def build_agent(cfg: Any) -> Any:
    if cfg is None:
        raise RuntimeError(CONFIG_ERROR or "no configuration available")
    base = {"config_path": cfg, "output_type": ReplyModel}
    candidates = [
        base,
        dict(base, name=DEFAULTS["name"], instructions=DEFAULTS["instructions"]),
        dict(base, name=DEFAULTS["name"], instructions=DEFAULTS["instructions"],
             timeout_seconds=90),
    ]
    problems = []
    for cand in candidates:
        kw = _filter_kwargs(cand)
        try:
            return Agent(**kw)
        except TypeError as exc:
            problems.append(f"{type(exc).__name__}: {exc}")
    raise RuntimeError("could not construct Agent -> " + " | ".join(problems))


def run_task(agent: Any, task: str = "evaluate") -> Any:
    try:
        params = inspect.signature(agent.run).parameters
        accepts = "timeout_seconds" in params or any(
            p.kind is p.VAR_KEYWORD for p in params.values()
        )
    except (TypeError, ValueError):
        accepts = True
    if accepts:
        return agent.run(task, timeout_seconds=90)
    return agent.run(task)


def run_scenario(reply: str) -> dict:
    """Drive one Agent.run turn with the given scripted reply."""
    CURRENT["reply"] = reply
    try:
        agent = build_agent(CFG)
    except Exception as exc:  # noqa: BLE001
        return {"kind": "construct_error", "exc": exc}
    try:
        result = run_task(agent)
    except AgentOutputValidationError as exc:
        return {"kind": "validation_error", "exc": exc}
    except Exception as exc:  # noqa: BLE001
        return {"kind": "other_error", "exc": exc}
    return {"kind": "result", "result": result, "agent": agent}


def error_summary(outcome: dict) -> str:
    if outcome["kind"] == "validation_error":
        return f"AgentOutputValidationError({outcome['exc']})"
    exc = outcome.get("exc")
    if exc is not None:
        return f"{outcome['kind']}: {type(exc).__name__}: {exc}"
    return f"{outcome['kind']}: {outcome.get('result')!r}"


def reported_errors(outcome: dict) -> list:
    err = outcome["exc"]
    return [(e["type"], tuple(e["loc"])) for e in err.validation_error.errors()]


def extract_model(result: Any) -> Any:
    if isinstance(result, ReplyModel):
        return result
    for attr in ("output", "value", "result", "data", "output_value", "reply"):
        inner = getattr(result, attr, None)
        if isinstance(inner, ReplyModel):
            return inner
    return None


# --------------------------------------------------------------------------
# checks
# --------------------------------------------------------------------------
def check_schema_error(outcome: dict, expected: list) -> tuple:
    if outcome["kind"] != "validation_error":
        return False, f"expected AgentOutputValidationError, got {error_summary(outcome)}"
    try:
        got = reported_errors(outcome)
    except Exception as exc:  # noqa: BLE001
        return False, f"validation_error attribute unusable: {type(exc).__name__}: {exc}"
    return got == expected, f"errors={got} expected={expected} message={str(outcome['exc'])[:100]!r}"


def main() -> None:
    global CFG, CONFIG_ERROR
    try:
        with ScriptedProvider(reply=_reply) as sp:
            try:
                CFG = configure_openminion(sp.base_url)
            except Exception as exc:  # noqa: BLE001
                CFG = None
                CONFIG_ERROR = f"configure_openminion failed: {type(exc).__name__}: {exc}"

            scenarios = [
                ("c1", WRAPPED_BAD, MISSING_SUMMARY, "wrapped"),
                ("c2", RAW_BAD, MISSING_SUMMARY, "raw"),
                ("c3", NON_JSON, JSON_INVALID, "non-json"),
            ]
            outcomes = {}
            for cid, reply, _expected, _label in scenarios:
                outcomes[cid] = run_scenario(reply)

            # c1 - the original defect: wrapped JSON whose object fails schema
            def c1() -> tuple:
                ok, obs = check_schema_error(outcomes["c1"], MISSING_SUMMARY)
                if ok and "summary" not in str(outcomes["c1"]["exc"]):
                    return False, obs + " | message does not name the missing field"
                return ok, obs

            run_check(
                "c1",
                "A reply whose wrapped JSON object fails the schema reports the schema error ('missing', ('summary',)) instead of a JSON parse error.",
                c1,
                bug_specific=True,
            )

            # c2 - raw JSON object failing the schema keeps the schema error
            def c2() -> tuple:
                return check_schema_error(outcomes["c2"], MISSING_SUMMARY)

            run_check(
                "c2",
                "A reply that is raw JSON failing the schema still reports the schema error ('missing', ('summary',)).",
                c2,
            )

            # c3 - non JSON reply keeps the json_invalid parse error
            def c3() -> tuple:
                return check_schema_error(outcomes["c3"], JSON_INVALID)

            run_check(
                "c3",
                "A reply that is not JSON still reports the json_invalid parse error ('json_invalid', ()).",
                c3,
            )

            # c4 - raw_text is preserved for all three failing replies
            def c4() -> tuple:
                details = []
                ok_all = True
                for cid, reply, _exp, label in scenarios:
                    outcome = outcomes[cid]
                    if outcome["kind"] != "validation_error":
                        ok_all = False
                        details.append(f"{label}: {error_summary(outcome)}")
                        continue
                    raw = getattr(outcome["exc"], "raw_text", None)
                    if not isinstance(raw, str) or not raw.strip():
                        ok_all = False
                        details.append(f"{label}: raw_text missing/empty ({raw!r})")
                        continue
                    marker = "not json at all" if cid == "c3" else '"sentiment"'
                    if marker.lower() not in raw.lower():
                        ok_all = False
                        details.append(f"{label}: raw_text={raw[:60]!r} lacks {marker!r}")
                    else:
                        details.append(f"{label}: raw_text={raw[:50]!r}")
                return ok_all, "; ".join(details)

            run_check(
                "c4",
                "Every failing reply preserves the original reply text in AgentOutputValidationError.raw_text.",
                c4,
            )

            # c5 - a pydantic ValidationError is chained to the raised error
            def c5() -> tuple:
                details = []
                ok_all = True
                for cid, _reply, _exp, label in scenarios:
                    outcome = outcomes[cid]
                    if outcome["kind"] != "validation_error":
                        ok_all = False
                        details.append(f"{label}: {error_summary(outcome)}")
                        continue
                    exc = outcome["exc"]
                    chained = getattr(exc, "__cause__", None) or getattr(exc, "__context__", None)
                    if not isinstance(chained, ValidationError):
                        ok_all = False
                        details.append(
                            f"{label}: chained object is {type(chained).__name__ if chained is not None else None}")
                    else:
                        details.append(f"{label}: chained {type(chained).__name__}")
                return ok_all, "; ".join(details)

            run_check(
                "c5",
                "The raised AgentOutputValidationError chains a pydantic ValidationError as its cause.",
                c5,
            )

            # c6 - the chained ValidationError is the reported one
            def c6() -> tuple:
                details = []
                ok_all = True
                for cid, _reply, expected, label in scenarios:
                    outcome = outcomes[cid]
                    if outcome["kind"] != "validation_error":
                        ok_all = False
                        details.append(f"{label}: {error_summary(outcome)}")
                        continue
                    exc = outcome["exc"]
                    chained = getattr(exc, "__cause__", None) or getattr(exc, "__context__", None)
                    if not isinstance(chained, ValidationError):
                        ok_all = False
                        details.append(f"{label}: nothing chained")
                        continue
                    got = [(e["type"], tuple(e["loc"])) for e in chained.errors()]
                    if got != expected:
                        ok_all = False
                        details.append(f"{label}: chained errors={got} expected={expected}")
                    else:
                        details.append(f"{label}: chained errors={got}")
                return ok_all, "; ".join(details)

            run_check(
                "c6",
                "The chained ValidationError is the same one reported in validation_error (same error types and locations).",
                c6,
                bug_specific=True,
            )

            # c7 - healthy reply parses through the public SDK
            def c7() -> tuple:
                outcome = run_scenario(RAW_OK)
                if outcome["kind"] == "other_error":
                    return False, f"unexpected error {type(outcome['exc']).__name__}: {outcome['exc']}"
                if outcome["kind"] == "validation_error":
                    return False, f"healthy reply raised {error_summary(outcome)}"
                if outcome["kind"] != "result":
                    return False, f"unexpected outcome {error_summary(outcome)}"
                model = extract_model(outcome["result"])
                if model is None:
                    return False, f"result carries no parsed model: {outcome['result']!r}"
                ok = model.summary == "ok" and model.sentiment == "neutral"
                return ok, f"parsed summary={model.summary!r} sentiment={model.sentiment!r}"

            run_check(
                "c7",
                "A healthy JSON reply parses successfully through Agent.run without raising AgentOutputValidationError.",
                c7,
            )

            # c8 - both healthy objects parse through the coercion path
            def c8() -> tuple:
                agent = build_agent(CFG)
                coerce = getattr(agent, "_coerce_output", None)
                if coerce is None:
                    return False, "Agent exposes no _coerce_output method"
                details = []
                ok_all = True
                for label, text in (("wrapped", WRAPPED_OK), ("raw", RAW_OK)):
                    try:
                        out = coerce(text)
                    except Exception as exc:  # noqa: BLE001
                        ok_all = False
                        details.append(f"{label}: raised {type(exc).__name__}: {exc}")
                        continue
                    if not isinstance(out, ReplyModel):
                        ok_all = False
                        details.append(f"{label}: unexpected type {type(out).__name__}")
                    elif out.summary != "ok" or out.sentiment != "neutral":
                        ok_all = False
                        details.append(f"{label}: unexpected values {out!r}")
                    else:
                        details.append(f"{label}: summary={out.summary!r} sentiment={out.sentiment!r}")
                return ok_all, "; ".join(details)

            run_check(
                "c8",
                "Both healthy objects (wrapped and raw JSON) parse into the output model through the output coercion path.",
                c8,
            )
    except Exception as exc:  # noqa: BLE001
        emit("c0", "The local scripted provider harness starts and drives Agent.run.",
             False, f"{type(exc).__name__}: {exc}")
    print("DONE")


main()
