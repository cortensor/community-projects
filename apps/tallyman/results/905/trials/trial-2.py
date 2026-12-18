#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #905 (brain: fail closed when the closure judge raises).

Acceptance items verified (from the maintainer's note / issue #905):
  1. the published release that contains the fix is identified;
  2. successful closure still completes;
  3. an evaluate/apply failure yields an unverified, structured act_closure_unverified result
     without raw exception text;
  4. an already blocked outcome stays blocked with its original error;
  5. earlier tool side effects are not retried automatically.

The probe drives the module the issue names (openminion.modules.brain.loop.adaptive.finalization,
ActLoopFinalizationMixin) with a closure service that raises, the same shape as the maintainer's own
tests ("a real adaptive execute or _result_from_outcome path with a raising closure service").
"""
from __future__ import annotations

import dataclasses
import importlib
import inspect
import json
import pkgutil
import traceback
import typing
from dataclasses import fields
from importlib import metadata as importlib_metadata

JUDGE_ERROR_TEXT = "closure-judge-boom-8f21-secret-token"
LOG: list = []


# --------------------------------------------------------------------------------------
# check plumbing
# --------------------------------------------------------------------------------------
def emit(cid, claim, ok, observed, bug_specific, scope="here"):
    text = str(observed).replace("\r", " ").replace("\n", " ")
    print("CHECK " + json.dumps({
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": text[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }), flush=True)


def run_check(cid, claim, fn, bug_specific, scope="here"):
    try:
        ok, observed = fn()
    except Exception as exc:  # noqa: BLE001 - a failing check must not stop the probe
        frames = traceback.extract_tb(exc.__traceback__)
        where = ""
        if frames:
            last = frames[-1]
            where = " @ %s:%s in %s" % (str(last.filename).split("/")[-1], last.lineno, last.name)
        ok, observed = False, "EXC %s: %s%s" % (type(exc).__name__, exc, where)
    emit(cid, claim, ok, observed, bug_specific, scope)


# --------------------------------------------------------------------------------------
# permissive stand-ins
# --------------------------------------------------------------------------------------
class FlexStr(str):
    """A string that also answers arbitrary attribute access (loop state objects)."""

    def __getattr__(self, item):
        if item.startswith("__") and item.endswith("__"):
            raise AttributeError(item)
        return Recorder("flex." + item)


class Recorder:
    """Permissive stand-in for objects the brain loop touches."""

    def __init__(self, name="obj", log=None):
        self.__dict__["_name"] = name
        self.__dict__["_log"] = LOG if log is None else log

    def __call__(self, *args, **kwargs):
        self._log.append("CALL:" + self._name)
        return Recorder(self._name + "()", self._log)

    def __getattr__(self, item):
        if item.startswith("__") and item.endswith("__"):
            raise AttributeError(item)
        self._log.append("GET:" + self._name + "." + item)
        return Recorder(f"{self._name}.{item}", self._log)

    def __getitem__(self, key):
        return Recorder(f"{self._name}[{key!r}]", self._log)

    def __iter__(self):
        return iter(())

    def __bool__(self):
        return True

    def __repr__(self):
        return f"<Recorder {self._name}>"

    def __str__(self):
        return self._name


class RespondResult:
    """Stand-in for the object ctx.respond() returns."""

    def __init__(self, status, action=None, message=""):
        self.status = status
        self.state = status
        self.action_result = action
        self.action = action
        self.outputs = {}
        self.error = None
        self.message = message
        self.judgment = None
        self.working_state = None

    def __repr__(self):
        return f"<RespondResult status={self.status!r}>"


class FakeCtx:
    """ExecutionContext stand-in wired to a closure service that can raise."""

    def __init__(self, services, state=None, log=None):
        self.log = LOG if log is None else log
        self._services = services
        self.services = services
        self.state = FlexStr("probe-state") if state is None else state
        self.responses = []
        self.evaluations = 0
        self.applications = 0

    def evaluate_turn_closure(self, *args, **kwargs):
        self.evaluations += 1
        self.log.append("CALL:ctx.evaluate_turn_closure")
        return self._services.evaluate_turn_closure(*args, **kwargs)

    def apply_closure_judgment(self, *args, **kwargs):
        self.applications += 1
        self.log.append("CALL:ctx.apply_closure_judgment")
        return self._services.apply_closure_judgment(*args, **kwargs)

    def respond(self, *args, **kwargs):
        self.responses.append((args, kwargs))
        self.log.append("CALL:ctx.respond")
        status = kwargs.get("status") or kwargs.get("state") or "done"
        action = kwargs.get("action_result") or kwargs.get("action")
        message = kwargs.get("message") or kwargs.get("summary") or ""
        return RespondResult(status, action, message)

    def __getattr__(self, item):
        if item.startswith("__") and item.endswith("__"):
            raise AttributeError(item)
        self.log.append("GET:ctx." + item)
        if "closure" in item or "judg" in item:
            return self._services
        return Recorder(f"ctx.{item}", self.log)


class FakeOutcome:
    """Loop-outcome stand-in for the adaptive loop."""

    def __init__(self, log=None, **kw):
        self.__dict__["_log"] = LOG if log is None else log
        base = {
            "task_plan_completed": None,
            "memory_consolidation_decisions": None,
            "tool_calls": [],
            "executions": [],
            "turn_outputs": [],
            "status": FlexStr("done"),
            "state": FlexStr("done"),
            "outcome_status": FlexStr("done"),
            "disposition": "",
            "blocked": False,
            "is_blocked": False,
            "waiting_user": False,
            "needs_user_input": False,
            "blocked_reason": "",
            "action_result": None,
            "blocked_action": None,
            "action": None,
            "error": None,
            "judgment": None,
            "final_answer": None,
            "message": "",
        }
        base.update(kw)
        for key, value in base.items():
            self.__dict__[key] = value

    def __getattr__(self, item):
        if item.startswith("__") and item.endswith("__"):
            raise AttributeError(item)
        self.log.append("GET:outcome." + item)
        return Recorder(f"outcome.{item}", self.log)


class RaisingServices:
    """Closure service whose judge raises (the defect trigger)."""

    def __init__(self, error_text=JUDGE_ERROR_TEXT, log=None):
        self.error_text = error_text
        self.log = LOG if log is None else log

    def evaluate_turn_closure(self, *args, **kwargs):
        self.log.append("CALL:services.evaluate_turn_closure")
        raise RuntimeError(self.error_text)

    def apply_closure_judgment(self, *args, **kwargs):
        self.log.append("CALL:services.apply_closure_judgment")
        raise RuntimeError(self.error_text)

    def __getattr__(self, item):
        if item.startswith("__") and item.endswith("__"):
            raise AttributeError(item)
        self.log.append("GET:services." + item)
        if "closure" in item or "judg" in item:
            return self
        return Recorder(f"services.{item}", self.log)


class OkServices:
    """Healthy closure service."""

    def __init__(self, judgment, log=None):
        self.judgment = judgment
        self.log = LOG if log is None else log

    def evaluate_turn_closure(self, *args, **kwargs):
        self.log.append("CALL:services.evaluate_turn_closure")
        return self.judgment

    def apply_closure_judgment(self, *args, **kwargs):
        self.log.append("CALL:services.apply_closure_judgment")
        return "close"

    def __getattr__(self, item):
        if item.startswith("__") and item.endswith("__"):
            raise AttributeError(item)
        self.log.append("GET:services." + item)
        if "closure" in item or "judg" in item:
            return self
        return Recorder(f"services.{item}", self.log)


# --------------------------------------------------------------------------------------
# discovery of the installed openminion internals
# --------------------------------------------------------------------------------------
def import_optional(name):
    try:
        return importlib.import_module(name)
    except Exception:
        return None


def collect_modules():
    mods, seen = [], set()

    def add(mod):
        if mod is not None and id(mod) not in seen:
            seen.add(id(mod))
            mods.append(mod)

    for name in ("openminion.modules.brain.loop.adaptive",
                 "openminion.modules.brain.loop",
                 "openminion.modules.brain",
                 "openminion.brain"):
        pkg = import_optional(name)
        if pkg is None:
            continue
        add(pkg)
        try:
            for info in pkgutil.walk_packages(pkg.__path__, prefix=name + ".",
                                             onerror=lambda _n: None):
                add(import_optional(info.name))
        except Exception:
            pass
        if len(mods) > 1:
            break
    return mods


MODULES = collect_modules()
FINALIZATION = import_optional("openminion.modules.brain.loop.adaptive.finalization")
if FINALIZATION is not None:
    MODULES.append(FINALIZATION)


def find_holder(attr_name):
    for mod in MODULES:
        for obj in vars(mod).values():
            if inspect.isclass(obj) and attr_name in vars(obj):
                return obj
    for mod in MODULES:
        if hasattr(mod, attr_name):
            return mod
    return None


def find_class(class_name):
    for mod in MODULES:
        obj = getattr(mod, class_name, None)
        if inspect.isclass(obj):
            return obj
    return None


def find_const(const_name, default=None):
    for mod in [FINALIZATION] + MODULES:
        if mod is None:
            continue
        value = getattr(mod, const_name, None)
        if value is not None:
            return value
    return default


MIXIN_HOLDER = find_holder("_finalize_success")
BLOCKED_HOLDER = find_holder("_maybe_close_from_blocked_outcome")
RESULT_HOLDER = find_holder("_result_from_outcome")
ACTION_RESULT_CLS = find_class("ActionResult")
CLOSURE_JUDGMENT_CLS = find_class("ClosureJudgment")
BRAIN_STATE_DONE = find_const("BRAIN_STATE_DONE", "done")
BRAIN_STATE_ERROR = find_const("BRAIN_STATE_ERROR", "error")

INSTANCES = {}


def holder_instance(holder):
    key = id(holder)
    if key not in INSTANCES:
        if inspect.isclass(holder):
            probe_cls = type("ProbeHolder", (holder,), {
                "__getattr__": lambda self, item: Recorder(f"self.{item}", LOG),
            })
            INSTANCES[key] = object.__new__(probe_cls)
        else:
            INSTANCES[key] = holder
    return INSTANCES[key]


def auto_value(name):
    low = name.lower()
    if "payload" in low or "telemetry" in low or low.endswith("dict"):
        return {}
    if low.endswith("state"):
        return FlexStr("probe-state")
    if "retry" in low or "attempt" in low or "budget" in low or "limit" in low:
        return 0
    return Recorder(name)


def call_flexibly(func, candidates):
    """Call func, matching parameters by name; auto-fill unknown required parameters."""
    try:
        sig = inspect.signature(func)
    except (TypeError, ValueError):
        return func(**candidates)
    kwargs = {}
    for pname, param in sig.parameters.items():
        if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
            continue
        if pname in candidates:
            kwargs[pname] = candidates[pname]
        elif param.default is not inspect.Parameter.empty:
            continue
        else:
            kwargs[pname] = auto_value(pname)
    return func(**kwargs)


def get_attr(obj, name, default=None):
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def error_code(error):
    """Structured error code, looked up across the plausible field names."""
    if error is None:
        return None
    if isinstance(error, dict):
        for key in ("code", "kind", "error_code", "type", "name", "reason"):
            value = error.get(key)
            if isinstance(value, str) and value:
                return value
        details = error.get("details")
        if isinstance(details, dict):
            for key in ("code", "error_code", "kind"):
                value = details.get(key)
                if isinstance(value, str) and value:
                    return value
        return None
    for key in ("code", "kind", "error_code", "type", "name", "reason"):
        value = getattr(error, key, None)
        if isinstance(value, str) and value:
            return value
    details = getattr(error, "details", None)
    if isinstance(details, dict):
        for key in ("code", "error_code", "kind"):
            value = details.get(key)
            if isinstance(value, str) and value:
                return value
    return None


def outputs_of(action):
    outputs = get_attr(action, "outputs", None)
    if isinstance(outputs, dict):
        return outputs
    return {}


def make_instance(cls, role_overrides=None):
    """Build a dataclass instance, filling defaults and role-based overrides."""
    if cls is None:
        return None
    role_overrides = role_overrides or {}
    try:
        kwargs = {}
        for fld in fields(cls):
            name = fld.name
            low = name.lower()
            if name in role_overrides:
                kwargs[name] = role_overrides[name]
                continue
            if "code" in low:
                kwargs[name] = role_overrides.get("__code__", "act_waiting_user")
            elif low in ("outputs", "output", "output_values"):
                kwargs[name] = dict(role_overrides.get("__outputs__", {}))
            elif low in ("details",):
                kwargs[name] = dict(role_overrides.get("__details__", {}))
            elif low in ("summary", "message", "detail", "reason", "text", "title"):
                kwargs[name] = role_overrides.get("__text__", "waiting for user input")
            elif low in ("status", "state", "kind"):
                kwargs[name] = role_overrides.get("__status__", "blocked")
            elif low == "error":
                kwargs[name] = role_overrides.get("__error__")
            elif fld.default is not inspect.Parameter.empty:
                kwargs[name] = fld.default
            elif fld.default_factory is not inspect.Parameter.empty:
                kwargs[name] = fld.default_factory()
            else:
                kwargs[name] = None
        return cls(**kwargs)
    except Exception:
        try:
            return cls()
        except Exception:
            return None


def error_class_for(action_cls):
    if action_cls is None:
        return None
    try:
        hints = typing.get_type_hints(action_cls)
    except Exception:
        hints = {}
    ann = hints.get("error")
    if inspect.isclass(ann):
        return ann
    for name in ("ActionError", "ActionFailure", "Error"):
        found = find_class(name)
        if found is not None:
            return found
    return None


def make_blocked_action():
    err_cls = error_class_for(ACTION_RESULT_CLS)
    err = make_instance(err_cls, {"__code__": "act_waiting_user",
                                  "__text__": "waiting for user input"})
    action = make_instance(ACTION_RESULT_CLS, {
        "__code__": "act_waiting_user",
        "__outputs__": {"waiting_user": True},
        "__text__": "waiting for user input",
        "__status__": "blocked",
        "__error__": err,
    })
    return action


def make_judgment():
    judgment = make_instance(CLOSURE_JUDGMENT_CLS, {
        "__code__": "act_closure_ok",
        "__text__": "task complete",
        "__status__": "satisfied",
    })
    if judgment is None:
        judgment = Recorder("closure_judgment")
    return judgment


# --------------------------------------------------------------------------------------
# scenario helpers
# --------------------------------------------------------------------------------------
def blocked_outcome(action):
    return FakeOutcome(status=FlexStr("blocked"), state=FlexStr("blocked"),
                       outcome_status=FlexStr("blocked"), blocked=True, is_blocked=True,
                       waiting_user=True, needs_user_input=True,
                       blocked_reason="missing_credentials", action_result=action,
                       blocked_action=action, action=action, error=get_attr(action, "error"))


def candidates_for(ctx, outcome, action=None, holder=None):
    action = action if action is not None else get_attr(outcome, "action_result")
    return {
        "self": holder_instance(holder) if holder is not None else None,
        "ctx": ctx,
        "context": ctx,
        "loop_outcome": outcome,
        "outcome": outcome,
        "result": outcome,
        "loop_result": outcome,
        "state": ctx.state,
        "services": ctx._services,
        "action_result": action,
        "action": action,
        "blocked_action": action,
        "judgment": None,
        "agent": Recorder("agent"),
        "agent_id": "probe-agent",
        "telemetry": Recorder("telemetry"),
        "run_id": "probe-run",
        "turn_id": "probe-turn",
    }


def _entry_points(holder, names):
    out = []
    for name in names:
        if holder is None:
            continue
        target = holder
        if inspect.isclass(holder):
            target = holder_instance(holder)
        fn = getattr(target, name, None)
        if callable(fn):
            out.append((name, fn))
    return out


def invoke_success(ctx, outcome):
    """Run the success-path finalization, preferring _finalize_success."""
    errors = []
    for name, fn in _entry_points(MIXIN_HOLDER, ["_finalize_success"]):
        try:
            return fn(**{k: v for k, v in candidates_for(ctx, outcome, holder=MIXIN_HOLDER).items()
                         if k != "self"}), name
        except TypeError:
            cands = candidates_for(ctx, outcome, holder=MIXIN_HOLDER)
            cands.pop("self", None)
            try:
                return call_flexibly(fn, cands), name
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{name}: {type(exc).__name__}: {exc}")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{name}: {type(exc).__name__}: {exc}")
    for name, fn in _entry_points(RESULT_HOLDER, ["_result_from_outcome"]):
        cands = candidates_for(ctx, outcome, holder=RESULT_HOLDER)
        cands.pop("self", None)
        try:
            return call_flexibly(fn, cands), name
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{name}: {type(exc).__name__}: {exc}")
    raise RuntimeError("no success entry point worked: " + " | ".join(errors))


def invoke_blocked(ctx, outcome, action):
    holder = BLOCKED_HOLDER if BLOCKED_HOLDER is not None else MIXIN_HOLDER
    errors = []
    for name, fn in _entry_points(holder, ["_maybe_close_from_blocked_outcome"]):
        cands = candidates_for(ctx, outcome, action, holder=holder)
        cands.pop("self", None)
        try:
            return call_flexibly(fn, cands), name
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{name}: {type(exc).__name__}: {exc}")
    raise RuntimeError("no blocked entry point worked: " + " | ".join(errors))


def result_status(result, ctx):
    status = get_attr(result, "status")
    if status is None:
        status = get_attr(result, "state")
    if status is None and ctx.responses:
        args, kwargs = ctx.responses[-1]
        status = kwargs.get("status") or kwargs.get("state")
        if status is None and args:
            status = args[0]
    return status


def result_action(result):
    action = get_attr(result, "action_result")
    if action is None:
        action = get_attr(result, "action")
    return action


def make_ctx(raising, log=None):
    log = LOG if log is None else log
    services = RaisingServices(JUDGE_ERROR_TEXT, log) if raising else OkServices(make_judgment(), log)
    ctx = FakeCtx(services, log=log)
    outcome = FakeOutcome(log=log)
    return ctx, outcome, services


def error_code_of(action):
    code = error_code(get_attr(action, "error"))
    if code:
        return code
    err = get_attr(action, "error")
    if err is not None and "act_closure_unverified" in repr(err):
        return "act_closure_unverified"
    return None


# --------------------------------------------------------------------------------------
# checks
# --------------------------------------------------------------------------------------
def check_version():
    version = importlib_metadata.version("openminion")
    parts = tuple(int(p) for p in version.split(".")[:3] if p.isdigit())
    ok = parts >= (0, 1, 25)
    return ok, f"installed openminion=={version} (fix first shipped in 0.1.25)"


def check_success_path_fail_closed():
    ctx, outcome, _ = make_ctx(True)
    result, entry = invoke_success(ctx, outcome)
    status = result_status(result, ctx)
    action = result_action(result)
    code = error_code_of(action)
    verdict = outputs_of(action).get("closure.verdict")
    ok = (status is not None
          and str(status) != str(BRAIN_STATE_DONE)
          and code == "act_closure_unverified"
          and verdict == "unverified")
    return ok, (f"entry={entry} status={status!r} (done={BRAIN_STATE_DONE!r}) "
                f"error_code={code!r} closure.verdict={verdict!r}")


def check_blocked_path_fail_closed():
    action = make_blocked_action()
    ctx, outcome, _ = make_ctx(True)
    outcome = blocked_outcome(action)
    out, entry = invoke_blocked(ctx, outcome, action)
    returned = out[-1] if isinstance(out, tuple) and out else out
    verdict = outputs_of(returned).get("closure.verdict")
    code = error_code(get_attr(returned, "error"))
    ok = verdict == "unverified" and code == "act_waiting_user"
    return ok, (f"entry={entry} returned={type(out).__name__} verdict={verdict!r} "
                f"error_code={code!r} (expected blocked act_waiting_user)")


def check_successful_closure_completes():
    ctx, outcome, _ = make_ctx(False)
    result, entry = invoke_success(ctx, outcome)
    status = result_status(result, ctx)
    action = result_action(result)
    verdict = outputs_of(action).get("closure.verdict")
    ok = status is not None and str(status) == str(BRAIN_STATE_DONE) and verdict != "unverified"
    return ok, (f"entry={entry} status={status!r} (done={BRAIN_STATE_DONE!r}) "
                f"closure.verdict={verdict!r} judge_calls={ctx.evaluations}")


def check_no_raw_exception_leak():
    ctx, outcome, _ = make_ctx(True)
    result, entry = invoke_success(ctx, outcome)
    action = result_action(result)
    message = get_attr(result, "message")
    blob = " ".join([repr(result), repr(action), repr(message), repr(outputs_of(action)),
                     repr(get_attr(action, "error"))])
    leaked = JUDGE_ERROR_TEXT in blob
    return (not leaked), f"entry={entry} raw_judge_exception_leaked={leaked} message={message!r}"


def check_no_tool_side_effect_retry():
    log = []
    services = RaisingServices(JUDGE_ERROR_TEXT, log)
    ctx = FakeCtx(services, log=log)
    outcome = FakeOutcome(log=log)
    tool_calls = [{"tool": "side_effect_tool", "id": "call-1"}]
    outcome.tool_calls = tool_calls
    before = list(tool_calls)
    invoke_success(ctx, outcome)
    after = list(outcome.tool_calls)
    tool_invocations = [n for n in log
                        if n.startswith("CALL:") and ("tool" in n.lower() or n.endswith(".execute")
                                                     or "execute_tool" in n.lower())]
    ok = before == after and not tool_invocations
    return ok, (f"tool_calls_before={len(before)} after={len(after)} "
                f"tool_invocations={tool_invocations} calls={len(log)}")


def check_blocked_healthy_judge_keeps_original_error():
    action = make_blocked_action()
    ctx, outcome, _ = make_ctx(False)
    outcome = blocked_outcome(action)
    out, entry = invoke_blocked(ctx, outcome, action)
    returned = out[-1] if isinstance(out, tuple) and out else out
    code = error_code(get_attr(returned, "error"))
    verdict = outputs_of(returned).get("closure.verdict")
    ok = returned is not None and code == "act_waiting_user" and verdict != "unverified"
    return ok, (f"entry={entry} error_code={code!r} (expected act_waiting_user) "
                f"closure.verdict={verdict!r}")


def main():
    run_check("c1",
              "The installed openminion release is 0.1.25 or newer, i.e. the published release "
              "that contains the fail-closed closure fix.",
              check_version, False)
    run_check("c2",
              "A closure-judge exception on the success path returns a non-done result carrying the "
              "structured act_closure_unverified error and closure.verdict=unverified.",
              check_success_path_fail_closed, True)
    run_check("c3",
              "A closure-judge exception on a blocked outcome keeps the blocked/waiting-user result "
              "with its original error and carries closure.verdict=unverified.",
              check_blocked_path_fail_closed, True)
    run_check("c4",
              "A healthy closure still completes the turn with the normal done status and is not "
              "marked unverified.",
              check_successful_closure_completes, False)
    run_check("c5",
              "The raw closure-judge exception text is not leaked into the user-facing message, "
              "summary or action outputs.",
              check_no_raw_exception_leak, False)
    run_check("c6",
              "Earlier tool side effects are not retried automatically when the closure judge fails.",
              check_no_tool_side_effect_retry, False)
    run_check("c7",
              "An already blocked outcome with a healthy judge stays blocked with its original "
              "error and is not marked unverified.",
              check_blocked_healthy_judge_keeps_original_error, False)
    print("DONE")


if __name__ == "__main__":
    main()
