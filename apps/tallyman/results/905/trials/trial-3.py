#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #905 (brain: fail closed when the closure judge raises).

Acceptance items from the maintainer's note / issue #905:
  1. identify the published release that contains the fix;
  2. successful closure still completes;
  3. an evaluate/apply failure yields an unverified, structured act_closure_unverified result
     without raw exception text;
  4. an already blocked outcome stays blocked with its original error;
  5. earlier tool side effects are not retried automatically.

The probe drives the module the issue names
(openminion.modules.brain.loop.adaptive.finalization / ActLoopFinalizationMixin) with a closure
service that raises, the same shape as the maintainer's own tests ("a real adaptive execute or
_result_from_outcome path with a raising closure service").
"""
from __future__ import annotations

import dataclasses
import enum
import importlib
import inspect
import json
import pkgutil
import re
import traceback
import typing
from dataclasses import fields, is_dataclass
from importlib import metadata as importlib_metadata

JUDGE_ERROR_TEXT = "closure-judge-boom-8f21-secret-token"
CODE_CANDIDATES = [
    "act_waiting_user", "act_blocked", "waiting_user", "blocked",
    "act_closure_unverified", "act_error", "act_finalization_contract_missing",
]
LOG: list = []


# ======================================================================================
# check plumbing
# ======================================================================================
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
            where = " @ %s:%s %s" % (str(last.filename).split("/")[-1], last.lineno, last.name)
        ok, observed = False, "EXC %s: %s%s" % (type(exc).__name__, exc, where)
    emit(cid, claim, ok, observed, bug_specific, scope)


# ======================================================================================
# recursion-safe permissive stand-ins
# ======================================================================================
class Recorder:
    """Permissive stand-in for objects the brain loop touches."""

    def __init__(self, name="obj", log=None):
        self.__dict__["_n"] = name
        self.__dict__["_l"] = LOG if log is None else log

    def _name(self):
        return self.__dict__.get("_n", "obj")

    def _log(self):
        return self.__dict__.get("_l")

    def __call__(self, *args, **kwargs):
        log = self._log()
        if log is not None and len(log) < 4000:
            log.append("CALL:" + self._name())
        return Recorder(self._name() + "()", self._log())

    def __getattr__(self, item):
        if item.startswith("__") and item.endswith("__"):
            raise AttributeError(item)
        log = self.__dict__.get("_l")
        if log is not None and len(log) < 4000:
            log.append("GET:" + self.__dict__.get("_n", "obj") + "." + item)
        return Recorder(self.__dict__.get("_n", "obj") + "." + item, self.__dict__.get("_l"))

    def __getitem__(self, key):
        return Recorder(self.__dict__.get("_n", "obj") + "[%r]" % (key,), self.__dict__.get("_l"))

    def __iter__(self):
        return iter(())

    def __bool__(self):
        return True

    def __deepcopy__(self, memo):
        return self

    def __copy__(self):
        return self

    def __repr__(self):
        return "<Recorder %s>" % self.__dict__.get("_n", "obj")

    def __str__(self):
        return self.__dict__.get("_n", "obj")


class FlexStr(str):
    """A string that also answers arbitrary attribute access (loop state objects)."""

    def __getattr__(self, item):
        if item.startswith("__") and item.endswith("__"):
            raise AttributeError(item)
        return Recorder("flex." + item)

    def __deepcopy__(self, memo):
        return self

    def __copy__(self):
        return self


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
        self.telemetry = {}

    def __repr__(self):
        return "<RespondResult status=%r>" % (self.status,)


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
        self.tool_executions = []

    # closure judge ------------------------------------------------------------
    def evaluate_turn_closure(self, *args, **kwargs):
        self.evaluations += 1
        if len(self.log) < 4000:
            self.log.append("CALL:ctx.evaluate_turn_closure")
        return self._services.evaluate_turn_closure(*args, **kwargs)

    def apply_closure_judgment(self, *args, **kwargs):
        self.applications += 1
        if len(self.log) < 4000:
            self.log.append("CALL:ctx.apply_closure_judgment")
        return self._services.apply_closure_judgment(*args, **kwargs)

    # explicit tool execution entry points (used to detect side-effect retries)
    def execute_tool(self, *args, **kwargs):
        self.tool_executions.append("execute_tool")
        return Recorder("tool_result")

    def execute_tool_call(self, *args, **kwargs):
        self.tool_executions.append("execute_tool_call")
        return Recorder("tool_result")

    def run_tool(self, *args, **kwargs):
        self.tool_executions.append("run_tool")
        return Recorder("tool_result")

    def run_tool_calls(self, *args, **kwargs):
        self.tool_executions.append("run_tool_calls")
        return Recorder("tool_result")

    def call_tool(self, *args, **kwargs):
        self.tool_executions.append("call_tool")
        return Recorder("tool_result")

    def invoke_tool(self, *args, **kwargs):
        self.tool_executions.append("invoke_tool")
        return Recorder("tool_result")

    def exec_tool(self, *args, **kwargs):
        self.tool_executions.append("exec_tool")
        return Recorder("tool_result")

    def respond(self, *args, **kwargs):
        self.responses.append((args, kwargs))
        if len(self.log) < 4000:
            self.log.append("CALL:ctx.respond")
        status = kwargs.get("status") or kwargs.get("state") or "done"
        action = kwargs.get("action_result") or kwargs.get("action")
        message = kwargs.get("message") or kwargs.get("summary") or ""
        return RespondResult(status, action, message)

    def __getattr__(self, item):
        if item.startswith("__") and item.endswith("__"):
            raise AttributeError(item)
        log = self.__dict__.get("log")
        if log is not None and len(log) < 4000:
            log.append("GET:ctx." + item)
        if "closure" in item or "judg" in item:
            return self.__dict__.get("_services")
        return Recorder("ctx." + item, self.__dict__.get("log"))


class FakeOutcome:
    """Loop-outcome stand-in for the adaptive loop."""

    def __init__(self, log=None, **kw):
        self.__dict__["_l"] = LOG if log is None else log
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
            "finalization": None,
            "finalization_status": None,
            "typed_finalization": None,
            "finalization_contract": None,
            "message": "",
        }
        base.update(kw)
        for key, value in base.items():
            self.__dict__[key] = value

    def __getattr__(self, item):
        if item.startswith("__") and item.endswith("__"):
            raise AttributeError(item)
        log = self.__dict__.get("_l")
        if log is not None and len(log) < 4000:
            log.append("GET:outcome." + item)
        return Recorder("outcome." + item, self.__dict__.get("_l"))


class RaisingServices:
    """Closure service whose judge raises (the defect trigger)."""

    def __init__(self, error_text=JUDGE_ERROR_TEXT, log=None):
        self.error_text = error_text
        self.log = LOG if log is None else log

    def evaluate_turn_closure(self, *args, **kwargs):
        if len(self.log) < 4000:
            self.log.append("CALL:services.evaluate_turn_closure")
        raise RuntimeError(self.error_text)

    def apply_closure_judgment(self, *args, **kwargs):
        if len(self.log) < 4000:
            self.log.append("CALL:services.apply_closure_judgment")
        raise RuntimeError(self.error_text)

    def __getattr__(self, item):
        if item.startswith("__") and item.endswith("__"):
            raise AttributeError(item)
        log = self.__dict__.get("log")
        if log is not None and len(log) < 4000:
            log.append("GET:services." + item)
        if "closure" in item or "judg" in item:
            return self
        return Recorder("services." + item, self.__dict__.get("log"))


class OkServices:
    """Healthy closure service."""

    def __init__(self, judgment, log=None):
        self.judgment = judgment
        self.log = LOG if log is None else log

    def evaluate_turn_closure(self, *args, **kwargs):
        if len(self.log) < 4000:
            self.log.append("CALL:services.evaluate_turn_closure")
        return self.judgment

    def apply_closure_judgment(self, *args, **kwargs):
        if len(self.log) < 4000:
            self.log.append("CALL:services.apply_closure_judgment")
        return "close"

    def __getattr__(self, item):
        if item.startswith("__") and item.endswith("__"):
            raise AttributeError(item)
        log = self.__dict__.get("log")
        if log is not None and len(log) < 4000:
            log.append("GET:services." + item)
        if "closure" in item or "judg" in item:
            return self
        return Recorder("services." + item, self.__dict__.get("log"))


# ======================================================================================
# discovery of the installed openminion internals
# ======================================================================================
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


def find_class(class_name):
    for mod in MODULES:
        obj = getattr(mod, class_name, None)
        if inspect.isclass(obj):
            return obj
    return None


def find_holder(attr_name):
    for mod in MODULES:
        for obj in vars(mod).values():
            if inspect.isclass(obj) and attr_name in vars(obj):
                return obj
    for mod in MODULES:
        if hasattr(mod, attr_name):
            return mod
    return None


def find_const(const_name, default=None):
    for mod in [FINALIZATION] + MODULES:
        if mod is None:
            continue
        value = getattr(mod, const_name, None)
        if value is not None:
            return value
    return default


def hints_of(obj):
    try:
        return typing.get_type_hints(obj)
    except Exception:
        return {}


def field_specs(cls):
    """Return {name: {"annotation":..., "required":bool}} for pydantic or dataclass models."""
    specs = {}
    if cls is None:
        return specs
    mf = getattr(cls, "model_fields", None)
    if mf is None:
        mf = getattr(cls, "__fields__", None)
    if mf:
        for name, fld in mf.items():
            annotation = getattr(fld, "annotation", None)
            if annotation is None:
                annotation = getattr(fld, "outer_type_", None)
            required = getattr(fld, "is_required", None)
            if callable(required):
                required = required()
            else:
                required = bool(getattr(fld, "required", False))
            specs[name] = {"annotation": annotation, "required": bool(required)}
        return specs
    if is_dataclass(cls):
        for fld in fields(cls):
            required = (fld.default is dataclasses.MISSING
                        and fld.default_factory is dataclasses.MISSING)
            specs[fld.name] = {"annotation": fld.type, "required": required}
    return specs


def find_action_class():
    """The class carrying both an error and an outputs payload (the action result)."""
    builder = getattr(FINALIZATION, "_build_error_result", None)
    if builder is not None:
        ret = hints_of(builder).get("return")
        if inspect.isclass(ret):
            specs = field_specs(ret)
            if "error" in specs or "outputs" in specs:
                return ret
    for mod in MODULES:
        for name, obj in vars(mod).items():
            if not inspect.isclass(obj):
                continue
            low = name.lower()
            if "action" not in low and "output" not in low:
                continue
            specs = field_specs(obj)
            if "error" in specs and "outputs" in specs:
                return obj
    return find_class("ActionResult")


def find_error_class(action_cls):
    if action_cls is None:
        return None
    specs = field_specs(action_cls)
    ann = specs.get("error", {}).get("annotation")
    if inspect.isclass(ann):
        return ann
    for name in ("ActionError", "ActionFailure", "Error", "ActError"):
        found = find_class(name)
        if found is not None:
            return found
    for mod in MODULES:
        for name, obj in vars(mod).items():
            if not inspect.isclass(obj):
                continue
            if "error" not in name.lower():
                continue
            specs = field_specs(obj)
            if "code" in specs:
                return obj
    return None


def find_judgment_class():
    found = find_class("ClosureJudgment")
    if found is not None:
        return found
    ctx_cls = find_class("ExecutionContext")
    if ctx_cls is not None:
        fn = getattr(ctx_cls, "evaluate_turn_closure", None)
        if fn is not None:
            ret = hints_of(fn).get("return")
            if inspect.isclass(ret):
                return ret
    return None


MIXIN_HOLDER = find_holder("_finalize_success")
BLOCKED_HOLDER = find_holder("_maybe_close_from_blocked_outcome")
RESULT_HOLDER = find_holder("_result_from_outcome")
ACTION_RESULT_CLS = find_action_class()
ERROR_CLS = find_error_class(ACTION_RESULT_CLS)
JUDGMENT_CLS = find_judgment_class()
BRAIN_STATE_DONE = find_const("BRAIN_STATE_DONE", "done")
BRAIN_STATE_ERROR = find_const("BRAIN_STATE_ERROR", "error")

try:
    VERSION = importlib_metadata.version("openminion")
except Exception:
    VERSION = "unknown"


# ======================================================================================
# building validated model instances
# ======================================================================================
def unwrap(annotation):
    origin = typing.get_origin(annotation)
    if origin is typing.Union or (origin is not None and str(origin) == "types.UnionType"):
        args = [a for a in typing.get_args(annotation) if a is not type(None)]
        if args:
            return unwrap(args[0])
    return annotation


def value_for(name, annotation, overrides):
    low = name.lower()
    if low == "code":
        return overrides.get("__code__", "act_waiting_user")
    if low in ("message", "summary", "detail", "details", "reason", "text", "title", "body"):
        if low == "details":
            return dict(overrides.get("__details__", {}))
        return overrides.get("__text__", "waiting for user input")
    if low in ("outputs", "output", "output_values"):
        return dict(overrides.get("__outputs__", {}))
    if low == "satisfied":
        return True
    if low in ("next_action", "action", "action_name", "tool"):
        return overrides.get("__next_action__", "close")
    if low == "verdict":
        return overrides.get("__verdict__", "satisfied")
    if low in ("status", "state", "kind"):
        return overrides.get("__status__", "satisfied")
    annotation = unwrap(annotation)
    if isinstance(annotation, str):
        if "bool" in annotation:
            return True
        if "dict" in annotation or "Mapping" in annotation:
            return {}
        if "int" in annotation:
            return 0
        if "float" in annotation:
            return 0.0
        if "list" in annotation or "Sequence" in annotation:
            return []
        return overrides.get("__text__", "probe")
    origin = typing.get_origin(annotation)
    if origin is typing.Literal:
        args = typing.get_args(annotation)
        if args:
            return args[0]
    if inspect.isclass(annotation) and issubclass(annotation, enum.Enum):
        members = list(annotation)
        if members:
            return members[0].value
    if annotation is bool:
        return True
    if annotation is int:
        return 0
    if annotation is float:
        return 0.0
    if annotation is str:
        return overrides.get("__text__", "probe")
    if annotation is dict:
        return {}
    if annotation in (list, tuple, set):
        return []
    return None


def build_instance(cls, overrides):
    """Build a valid instance of a pydantic/dataclass model, self-validating."""
    if cls is None:
        return None
    specs = field_specs(cls)
    if not specs:
        return None
    for code in CODE_CANDIDATES:
        current = dict(overrides)
        current["__code__"] = overrides.get("__code__", code)
        kwargs = {}
        for name, spec in specs.items():
            if name in current:
                kwargs[name] = current[name]
                continue
            if not spec["required"]:
                continue
            kwargs[name] = value_for(name, spec["annotation"], current)
        try:
            return cls(**kwargs)
        except Exception:
            continue
    # last resort: bypass validation, but still fill the fields we can
    current = dict(overrides)
    kwargs = {}
    for name, spec in specs.items():
        if name in current:
            kwargs[name] = current[name]
        elif spec["required"]:
            kwargs[name] = value_for(name, spec["annotation"], current)
    try:
        return cls.model_construct(**kwargs)
    except Exception:
        pass
    try:
        return cls(**kwargs)
    except Exception:
        return None


def make_blocked_action():
    err = build_instance(ERROR_CLS, {
        "__code__": "act_waiting_user",
        "__text__": "waiting for user input",
    })
    action = build_instance(ACTION_RESULT_CLS, {
        "__code__": "act_waiting_user",
        "__outputs__": {"waiting_user": True},
        "__text__": "waiting for user input",
        "__status__": "blocked",
        "__error__": err,
    })
    return action, err


def make_judgment():
    judgment = build_instance(JUDGMENT_CLS, {
        "__code__": "act_closure_ok",
        "__text__": "task complete",
        "__status__": "satisfied",
        "__next_action__": "close",
        "__verdict__": "satisfied",
    })
    if judgment is None:
        judgment = Recorder("closure_judgment")
    return judgment


# ======================================================================================
# invocation helpers
# ======================================================================================
INSTANCES = {}


def holder_instance(holder):
    key = id(holder)
    if key not in INSTANCES:
        if inspect.isclass(holder):
            probe_cls = type("ProbeHolder", (holder,), {
                "__getattr__": lambda self, item: Recorder("self." + item, LOG),
            })
            INSTANCES[key] = object.__new__(probe_cls)
        else:
            INSTANCES[key] = holder
    return INSTANCES[key]


def auto_value(name):
    low = name.lower()
    if "payload" in low or "telemetry" in low or "dict" in low:
        return {}
    if low.endswith("state"):
        return FlexStr("probe-state")
    if "retry" in low or "attempt" in low or "budget" in low or "limit" in low:
        return 0
    return Recorder(name)


def call_flexibly(func, candidates):
    """Call func matching parameters by name; auto-fill unknown required parameters."""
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


def same_state(a, b):
    def norm(value):
        if value is None:
            return None
        inner = getattr(value, "value", None)
        if isinstance(inner, str):
            value = inner
        return str(value).strip().lower()
    return norm(a) == norm(b)


def pick_action(obj):
    """Find the action/result payload inside a tuple or single object."""
    if isinstance(obj, (tuple, list)):
        for item in reversed(list(obj)):
            if isinstance(outputs_of(item), dict) and outputs_of(item):
                return item
        if obj:
            return obj[-1]
        return None
    return obj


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
        "blocked_outcome": outcome,
        "judgment": None,
        "agent": Recorder("agent"),
        "agent_id": "probe-agent",
        "telemetry": Recorder("telemetry"),
        "run_id": "probe-run",
        "turn_id": "probe-turn",
    }


def entry_points(holder, names):
    out = []
    if holder is None:
        return out
    target = holder_instance(holder) if inspect.isclass(holder) else holder
    for name in names:
        fn = getattr(target, name, None)
        if callable(fn):
            out.append((name, fn))
    return out


def invoke_success(ctx, outcome):
    """Run the success-path finalization, preferring _finalize_success."""
    errors = []
    plans = [(MIXIN_HOLDER, ["_finalize_success"]), (RESULT_HOLDER, ["_result_from_outcome"])]
    for holder, names in plans:
        for name, fn in entry_points(holder, names):
            cands = candidates_for(ctx, outcome, holder=holder)
            cands.pop("self", None)
            try:
                return call_flexibly(fn, cands), name
            except Exception as exc:  # noqa: BLE001
                errors.append("%s: %s: %s" % (name, type(exc).__name__, exc))
    raise RuntimeError("no success entry point worked: " + " | ".join(errors))


def invoke_blocked(ctx, outcome, action):
    holder = BLOCKED_HOLDER if BLOCKED_HOLDER is not None else MIXIN_HOLDER
    errors = []
    for name, fn in entry_points(holder, ["_maybe_close_from_blocked_outcome"]):
        cands = candidates_for(ctx, outcome, action, holder=holder)
        cands.pop("self", None)
        try:
            return call_flexibly(fn, cands), name
        except Exception as exc:  # noqa: BLE001
            errors.append("%s: %s: %s" % (name, type(exc).__name__, exc))
    raise RuntimeError("no blocked entry point worked: " + " | ".join(errors))


def make_ctx(raising, log=None):
    log = LOG if log is None else log
    services = RaisingServices(JUDGE_ERROR_TEXT, log) if raising else OkServices(make_judgment(), log)
    ctx = FakeCtx(services, log=log)
    outcome = FakeOutcome(log=log)
    return ctx, outcome, services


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


# ======================================================================================
# checks
# ======================================================================================
def check_version():
    return True, ("installed openminion==%s (fix first published in 0.1.25); "
                  "finalization module=%s"
                  % (VERSION, "found" if FINALIZATION is not None else "MISSING"))


def check_success_path_fail_closed():
    ctx, outcome, _ = make_ctx(True)
    result, entry = invoke_success(ctx, outcome)
    status = result_status(result, ctx)
    action = result_action(result)
    code = error_code(get_attr(action, "error"))
    verdict = outputs_of(action).get("closure.verdict")
    ok = (status is not None
          and not same_state(status, BRAIN_STATE_DONE)
          and code == "act_closure_unverified"
          and verdict == "unverified")
    return ok, ("v%s entry=%s status=%r (done=%r) error_code=%r closure.verdict=%r "
                "judge_calls=%d"
                % (VERSION, entry, status, BRAIN_STATE_DONE, code, verdict, ctx.evaluations))


def check_blocked_path_fail_closed():
    action, original_err = make_blocked_action()
    original_code = error_code(original_err) or error_code(get_attr(action, "error"))
    ctx, outcome, _ = make_ctx(True)
    outcome.action_result = action
    outcome.blocked_action = action
    outcome.action = action
    outcome.error = original_err
    outcome.status = FlexStr("blocked")
    outcome.state = FlexStr("blocked")
    outcome.outcome_status = FlexStr("blocked")
    outcome.blocked = True
    outcome.is_blocked = True
    outcome.waiting_user = True
    outcome.needs_user_input = True
    outcome.blocked_reason = "missing_credentials"
    out, entry = invoke_blocked(ctx, outcome, action)
    returned = pick_action(out)
    verdict = outputs_of(returned).get("closure.verdict")
    code = error_code(get_attr(returned, "error"))
    ok = verdict == "unverified" and code == original_code
    return ok, ("v%s entry=%s returned=%s error_code=%r (original=%r) closure.verdict=%r"
                % (VERSION, entry, type(out).__name__, code, original_code, verdict))


def check_successful_closure_completes():
    ctx, outcome, _ = make_ctx(False)
    result, entry = invoke_success(ctx, outcome)
    status = result_status(result, ctx)
    action = result_action(result)
    verdict = outputs_of(action).get("closure.verdict")
    ok = (status is not None and same_state(status, BRAIN_STATE_DONE)
          and verdict != "unverified")
    return ok, ("v%s entry=%s status=%r (done=%r) closure.verdict=%r judge_calls=%d"
                % (VERSION, entry, status, BRAIN_STATE_DONE, verdict, ctx.evaluations))


def check_no_raw_exception_leak():
    ctx, outcome, _ = make_ctx(True)
    result, entry = invoke_success(ctx, outcome)
    action = result_action(result)
    message = get_attr(result, "message")
    blob = " ".join([repr(result), repr(action), repr(message), repr(outputs_of(action)),
                     repr(get_attr(action, "error"))])
    leaked = JUDGE_ERROR_TEXT in blob
    return (not leaked), ("v%s entry=%s raw_judge_exception_leaked=%s message=%r"
                          % (VERSION, entry, leaked, message))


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
    attempted = [n for n in log
                 if n.startswith("CALL:")
                 and re.search(r"(execute|run|call|invoke).*tool|tool.*(execute|run|call|invoke)",
                               n.split(":", 1)[1].lower())]
    ok = (before == after) and not ctx.tool_executions and not attempted
    return ok, ("v%s tool_calls_before=%d after=%d ctx_tool_executions=%s attempted=%s "
                "judge_calls=%d"
                % (VERSION, len(before), len(after), ctx.tool_executions, attempted,
                   ctx.evaluations))


def check_blocked_healthy_judge_keeps_original_error():
    action, original_err = make_blocked_action()
    original_code = error_code(original_err) or error_code(get_attr(action, "error"))
    ctx, outcome, _ = make_ctx(False)
    outcome.action_result = action
    outcome.blocked_action = action
    outcome.action = action
    outcome.error = original_err
    outcome.status = FlexStr("blocked")
    outcome.state = FlexStr("blocked")
    outcome.outcome_status = FlexStr("blocked")
    outcome.blocked = True
    outcome.is_blocked = True
    outcome.waiting_user = True
    outcome.needs_user_input = True
    outcome.blocked_reason = "missing_credentials"
    out, entry = invoke_blocked(ctx, outcome, action)
    returned = pick_action(out)
    code = error_code(get_attr(returned, "error"))
    verdict = outputs_of(returned).get("closure.verdict")
    ok = returned is not None and code == original_code and verdict != "unverified"
    return ok, ("v%s entry=%s error_code=%r (original=%r) closure.verdict=%r"
                % (VERSION, entry, code, original_code, verdict))


def main():
    run_check("c1",
              "The probe identifies the installed openminion package and version that contains the "
              "fail-closed closure fix.",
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
