#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #803.

Defect: Agent._coerce_output validated the raw reply text, then recovered the
first JSON object and validated again; when the recovered object ALSO failed the
schema its ValidationError was discarded and the FIRST error (always
"json_invalid ... expected value at line 1 column 1") was raised instead.

Contract verified (maintainer acceptance note + PR #810 tests in openminion):
  c1 wrapped schema-invalid JSON -> ("missing", ("summary",))   [bug specific]
  c2 raw schema-invalid JSON     -> ("missing", ("summary",))   [bug specific]
  c3 non-JSON reply              -> ("json_invalid", ())
  c4 all three preserve raw_text
  c5 all three chain a pydantic ValidationError
  c6 the chained ValidationError IS the reported one            [bug specific]
  c7 a healthy reply parses through the public SDK (Agent.run)
  c8 both healthy objects (wrapped + raw) parse through the coercion path
  c9 published artifact identity: installed release + agent.py digest
"""
from __future__ import annotations

import hashlib
import importlib.metadata as importlib_metadata
import inspect
import json
from typing import Any

from pydantic import BaseModel, ValidationError

try:
    from openminion import Agent, AgentOutputValidationError
except Exception:  # pragma: no cover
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


class ReplyModel(BaseModel):
    summary: str
    sentiment: str


def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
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


def run_check(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        ok, observed = fn()
    except Exception as exc:  # noqa: BLE001
        ok, observed = False, f"{type(exc).__name__}: {exc}"
    return emit(cid, claim, ok, observed, bug_specific, scope)


# ---------------------------------------------------------------- Agent setup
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
    candidates = [
        {"config_path": cfg, "output_type": ReplyModel},
        {"config_path": cfg, "output_type": ReplyModel, "name": "probe-agent",
         "instructions": "Reply with a single JSON object."},
        {"config_path": cfg, "output_type": ReplyModel, "name": "probe-agent",
         "instructions": "Reply with a single JSON object.", "timeout_seconds": 90},
    ]
    problems = []
    for cand in candidates:
        try:
            return Agent(**_filter_kwargs(cand))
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
    return {"kind": "result", "result": result}


def errs(ve) -> list:
    return [(e["type"], tuple(e["loc"])) for e in ve.errors()]


def fmt_errs(items) -> str:
    return "[" + ",".join(f"{t}{list(l)}" for t, l in items) + "]"


def summary(outcome: dict) -> str:
    if outcome["kind"] == "validation_error":
        return f"AgentOutputValidationError({outcome['exc']})"
    exc = outcome.get("exc")
    if exc is not None:
        return f"{outcome['kind']}: {type(exc).__name__}: {exc}"
    return f"{outcome['kind']}: {outcome.get('result')!r}"


def model_fields(result: Any):
    """Return (summary, sentiment) of the parsed output model, or None."""
    candidates = [result]
    if isinstance(result, dict):
        candidates.extend(result.values())
    for attr in ("output", "value", "result", "data", "output_value", "reply",
                 "final_output", "payload", "output_model"):
        candidates.append(getattr(result, attr, None))
    for c in candidates:
        if isinstance(c, ReplyModel):
            return c.summary, c.sentiment
        if isinstance(c, dict):
            for v in c.values():
                if isinstance(v, ReplyModel):
                    return v.summary, v.sentiment
    if isinstance(result, str):
        try:
            data = json.loads(result)
        except Exception:
            return None
        if isinstance(data, dict) and "summary" in data and "sentiment" in data:
            return data.get("summary"), data.get("sentiment")
    return None


# ------------------------------------------------------------------- checks
def main() -> None:
    global CFG, CONFIG_ERROR
    try:
        with ScriptedProvider(reply=lambda request_body=None: CURRENT["reply"]) as sp:
            try:
                CFG = configure_openminion(sp.base_url)
            except Exception as exc:  # noqa: BLE001
                CFG = None
                CONFIG_ERROR = f"configure_openminion failed: {type(exc).__name__}: {exc}"

            scenarios = [
                ("c1", WRAPPED_BAD, MISSING_SUMMARY, "wrapped"),
                ("c2", RAW_BAD, MISSING_SUMMARY, "raw"),
                ("c3", NON_JSON, JSON_INVALID, "nonjson"),
            ]
            outcomes = {cid: run_scenario(reply) for cid, reply, _e, _l in scenarios}

            # c1 (bug specific): wrapped JSON object failing the schema
            def c1():
                o = outcomes["c1"]
                if o["kind"] != "validation_error":
                    return False, f"no AgentOutputValidationError: {summary(o)}"
                got = errs(o["exc"].validation_error)
                msg = str(o["exc"])
                if got != MISSING_SUMMARY:
                    return False, f"errs={fmt_errs(got)} want=missing[summary]"
                if "summary" not in msg:
                    return False, f"errs={fmt_errs(got)} but message omits 'summary'"
                return True, f"errs={fmt_errs(got)} msg names 'summary'"

            run_check(
                "c1",
                "A reply whose wrapped JSON object fails the schema reports the schema error ('missing', ('summary',)) and names the field, instead of a JSON parse error.",
                c1, bug_specific=True, scope="provider-scripted",
            )

            # c2 (bug specific): raw JSON object failing the schema
            def c2():
                o = outcomes["c2"]
                if o["kind"] != "validation_error":
                    return False, f"no AgentOutputValidationError: {summary(o)}"
                got = errs(o["exc"].validation_error)
                if got != MISSING_SUMMARY:
                    return False, f"errs={fmt_errs(got)} want=missing[summary]"
                return True, f"errs={fmt_errs(got)}"

            run_check(
                "c2",
                "A reply that is raw JSON failing the schema still reports the schema error ('missing', ('summary',)).",
                c2, bug_specific=True, scope="provider-scripted",
            )

            # c3: non-JSON reply keeps the json_invalid parse error
            def c3():
                o = outcomes["c3"]
                if o["kind"] != "validation_error":
                    return False, f"no AgentOutputValidationError: {summary(o)}"
                got = errs(o["exc"].validation_error)
                if got != JSON_INVALID:
                    return False, f"errs={fmt_errs(got)} want=json_invalid[]"
                return True, f"errs={fmt_errs(got)}"

            run_check(
                "c3",
                "A reply that is not JSON still reports the json_invalid parse error ('json_invalid', ()).",
                c3, scope="provider-scripted",
            )

            # c4: raw_text preserved for all three failing replies
            def c4():
                ok_n = 0
                detail = []
                for cid, reply, _e, label in scenarios:
                    o = outcomes[cid]
                    if o["kind"] != "validation_error":
                        detail.append(f"{label}:no-exc")
                        continue
                    raw = getattr(o["exc"], "raw_text", None)
                    marker = "not json at all" if cid == "c3" else '"sentiment"'
                    if isinstance(raw, str) and raw.strip() and marker.lower() in raw.lower():
                        ok_n += 1
                    else:
                        detail.append(f"{label}:raw={str(raw)[:30]!r}")
                return ok_n == 3, f"raw_text kept {ok_n}/3" + (" " + ",".join(detail) if detail else "")

            run_check(
                "c4",
                "Every failing reply preserves the original reply text in AgentOutputValidationError.raw_text.",
                c4, scope="provider-scripted",
            )

            # c5: a pydantic ValidationError is chained to the raised error
            def c5():
                explicit = 0
                fallback = 0
                detail = []
                for cid, _r, _e, label in scenarios:
                    o = outcomes[cid]
                    if o["kind"] != "validation_error":
                        detail.append(f"{label}:no-exc")
                        continue
                    exc = o["exc"]
                    cause = getattr(exc, "__cause__", None)
                    ctx = getattr(exc, "__context__", None)
                    if isinstance(cause, ValidationError):
                        explicit += 1
                    elif isinstance(ctx, ValidationError):
                        fallback += 1
                        detail.append(f"{label}:ctx-only")
                    else:
                        detail.append(f"{label}:none")
                total = explicit + fallback
                return total == 3, (f"cause={explicit}/3 ctx_only={fallback}/3"
                                    + (" " + ",".join(detail) if detail else ""))

            run_check(
                "c5",
                "The raised AgentOutputValidationError chains a pydantic ValidationError as its cause.",
                c5, scope="provider-scripted",
            )

            # c6 (bug specific): the chained ValidationError is the reported one
            def c6():
                same = 0
                detail = []
                for cid, _r, expected, label in scenarios:
                    o = outcomes[cid]
                    if o["kind"] != "validation_error":
                        detail.append(f"{label}:no-exc")
                        continue
                    exc = o["exc"]
                    chained = getattr(exc, "__cause__", None)
                    if not isinstance(chained, ValidationError):
                        chained = getattr(exc, "__context__", None)
                    if not isinstance(chained, ValidationError):
                        detail.append(f"{label}:none")
                        continue
                    got = errs(chained)
                    rep = errs(exc.validation_error)
                    if got == rep and got == expected:
                        same += 1
                    else:
                        detail.append(f"{label}:chained={fmt_errs(got)} reported={fmt_errs(rep)}")
                return same == 3, (f"chained==reported {same}/3"
                                   + (" " + ",".join(detail) if detail else ""))

            run_check(
                "c6",
                "The chained ValidationError is the same failing validation that is reported in validation_error.",
                c6, bug_specific=True, scope="provider-scripted",
            )

            # c7: a healthy reply parses end-to-end through the public SDK
            def c7():
                o = run_scenario(WRAPPED_OK)
                if o["kind"] == "validation_error":
                    return False, f"healthy reply raised {summary(o)}"
                if o["kind"] != "result":
                    return False, f"unexpected outcome {summary(o)}"
                fields = model_fields(o["result"])
                if fields is None:
                    return False, f"no parsed model in result {str(o['result'])[:60]!r}"
                ok = fields == ("ok", "neutral")
                return ok, f"summary={fields[0]!r} sentiment={fields[1]!r}"

            run_check(
                "c7",
                "A healthy JSON reply parses successfully through Agent.run without raising AgentOutputValidationError.",
                c7, scope="provider-scripted",
            )

            # c8: both healthy objects parse through the output coercion path
            def c8():
                agent = build_agent(CFG)
                coerce = getattr(agent, "_coerce_output", None)
                if coerce is None:
                    return False, "Agent exposes no _coerce_output method"
                ok_n = 0
                detail = []
                for label, text in (("wrapped", WRAPPED_OK), ("raw", RAW_OK)):
                    try:
                        out = coerce(text)
                    except Exception as exc:  # noqa: BLE001
                        detail.append(f"{label}:{type(exc).__name__}")
                        continue
                    fields = model_fields(out)
                    if fields == ("ok", "neutral"):
                        ok_n += 1
                    else:
                        detail.append(f"{label}:{str(out)[:40]!r}")
                return ok_n == 2, f"parsed {ok_n}/2" + (" " + ",".join(detail) if detail else "")

            run_check(
                "c8",
                "Both healthy objects (wrapped and raw JSON) parse into the output model through the output coercion path.",
                c8, scope="here",
            )

            # c9: published artifact identity (version + agent.py digest)
            def c9():
                version = importlib_metadata.version("openminion")
                try:
                    from openminion.api import agent as agent_mod
                    path = agent_mod.__file__
                except Exception:
                    import openminion.api.agent as agent_mod  # type: ignore
                    path = agent_mod.__file__
                with open(path, "rb") as fh:
                    digest = hashlib.sha256(fh.read()).hexdigest()
                prefix = digest[:16]
                note = f"version={version} agent.py sha256={prefix}"
                if version == "0.1.24":
                    expected = "497de46baa39f534"
                    if prefix != expected:
                        return False, note + f" expected_prefix={expected}"
                    return True, note + " matches maintainer-verified prefix"
                if version == "0.1.23":
                    return True, note + " (pre-fix release)"
                return False, note + " unexpected release"

            run_check(
                "c9",
                "The probe runs against the pinned published release, and the published 0.1.24 api/agent.py digest matches the maintainer-verified SHA-256 prefix 497de46baa39f534.",
                c9, scope="here",
            )
    except Exception as exc:  # noqa: BLE001
        emit("c0", "The local scripted provider harness starts and drives Agent.run.",
             False, f"{type(exc).__name__}: {exc}")
    print("DONE")


main()
