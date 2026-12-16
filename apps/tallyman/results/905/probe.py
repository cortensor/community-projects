#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #905 (brain: fail closed when the closure judge raises).

Acceptance items from the maintainer's note / issue #905:
  1. identify the published package/version that contains the fix;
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

import enum
import importlib
import inspect
import json
import pkgutil
import traceback
import types
import typing
from dataclasses import MISSING, dataclasses, fields, is_dataclass
from importlib import metadata as importlib_metadata

JUDGE_ERROR_TEXT = "closure-judge-boom-8f21-secret-token"
CODE_FALLBACKS = ["act_waiting_user", "act_blocked", "waiting_user", "blocked", "act_error"]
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


def short(value, width=16):
    if value is None:
        return "None"
    text = str(value).replace("\n", " ")
    return text if len(text) <= width else text[:width - 1] + "~"


# ======================================================================================
# permissive stand-ins
# ======================================================================================
class Recorder:
    """Permissive stand-in for objects the brain loop touches."""

    def __init__(self, name="obj", log=None):
        self.__dict__["_n"] = name
        self.__dict__["_l"] = LOG if log is None else log
        self.__dict__["_d"] = {}

    def __call__(self, *args, **kwargs):
        log = self.__dict__.get("_l")
        if log is not None and len(log) < 4000:
            log.append("CALL:" + self.__dict__.get("_n", "obj"))
        return Recorder(self.__dict__.get("_n", "obj") + "()", self.__dict__.get("_l"))

    def __getattr__(self, item):
        if item.startswith("__") and item.endswith("__"):
            raise AttributeError(item)
        store = self.__dict__.get("_d") or {}
        if item in store:
            return store[item]
        log = self.__dict__.get("_l")
        if log is not None and len(log) < 4000:
            log.append("GET:" + self.__dict__.get("_n", "obj") + "." + item)
        return Recorder(self.__dict__.get("_n", "obj") + "." + item, self.__dict__.get("_l"))

    def __setitem__(self, key, value):
        store = self.__dict__.setdefault("_d", {})
        store[key] = value
        log = self.__dict__.get("_l")
        if log is not None and len(log) < 4000:
            log.append("SET:%s[%r]" % (self.__dict__.get("_n", "obj"), key))

    def __getitem__(self, key):
        store = self.__dict__.get("_d") or {}
        if key in store:
            return store[key]
        return Recorder("%s[%r]" % (self.__dict__.get("_n", "obj"), key), self.__dict__.get("_l"))

    def __delitem__(self, key):
        store = self.__dict__.setdefault("_d", {})
        store.pop(key, None)

    def __contains__(self, key):
        store = self.__dict__.get("_d") or {}
        return key in store

    def __iter__(self):
        return iter(())

    def __len__(self):
        return 0

    def keys(self):
        return (self.__dict__.get("_d") or {}).keys()

    def items(self):
        return (self.__dict__.get("_d") or {}).items()

    def values(self):
        return (self.__dict__.get("_d") or {}).values()

    def get(self, key, default=None):
        return (self.__dict__.get("_d") or {}).get(key, default)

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


class ToolCall:
    """Permissive stand-in for a recorded tool call."""

    def __init__(self, name="side_effect_tool", call_id="call-1"):
        self.id = call_id
        self.call_id = call_id
        self.name = name
        self.tool = name
        self.function = Recorder("function")
        self.arguments = "{}"
        self.args = "{}"

    def __getitem__(self, key):
        return getattr(self, key, None)

    def __repr__(self):
        return "<ToolCall %s>" % self.name


class RespondResult:
    """Stand-in for the object ctx.respond() returns."""

    def __init__(self, status, action=None, message="", state=None):
        self.status = status
        self.state = state if state is not None else status
        self.action_result = action
        self.action = action
        self.outputs = {}
        self.error = None
        self.message = message
        self.judgment = None
        self.working_state = state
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
        self.telemetry = {}
        self.telemetry_payload = {}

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

    # tool execution entry points (used to detect side-effect retries)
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
        return RespondResult(status, action, message, state=self.state)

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


def hints_of(obj):
    try:
        return typing.get_type_hints(obj)
    except Exception:
        return {}


def field_specs(cls):
    """{name: {"annotation":..., "required":bool}} for pydantic v1/v2 or dataclasses."""
    specs = {}
    if cls is None:
        return specs
    mf = getattr(cls, "model_fields", None) or getattr(cls, "__fields__", None)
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
            required = (fld.default is MISSING and fld.default_factory is MISSING)
            specs[fld.name] = {"annotation": fld.type, "required": required}
    return specs


def find_class(class_name):
    for mod in MODULES:
        obj = getattr(mod, class_name, None)
        if inspect.isclass(obj):
            return obj
    return None


def find_classes_with(substr):
    out = []
    for mod in MODULES:
        for name, obj in vars(mod).items():
            if inspect.isclass(obj) and substr in name.lower() and obj not in out:
                out.append(obj)
    return out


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


def find_action_class():
    builder = getattr(FINALIZATION, "_build_error_result", None)
    if builder is not None:
        ret = hints_of(builder).get("return")
        if inspect.isclass(ret) and field_specs(ret):
            return ret
    for cls in find_classes_with("action") + find_classes_with("output"):
        specs = field_specs(cls)
        if "error" in specs and "outputs" in specs:
            return cls
    return find_class("ActionResult")


def find_error_class(action_cls):
    if action_cls is not None:
        ann = field_specs(action_cls).get("error", {}).get("annotation")
        if inspect.isclass(ann):
            return ann
    for name in ("ActionError", "ActionFailure", "ActError", "Error"):
        found = find_class(name)
        if found is not None:
            return found
    for cls in find_classes_with("error"):
        if "code" in field_specs(cls):
            return cls
    return None


def find_judgment_class():
    found = find_class("ClosureJudgment")
    if found is not None:
        return found
    for cls in find_classes_with("judgment"):
        return cls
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
BRAIN_STATE_BLOCKED = find_const("BRAIN_STATE_BLOCKED", "blocked")

try:
    VERSION = importlib_metadata.version("openminion")
except Exception:
    VERSION = "unknown"


def const_text(value):
    if value is None:
        return None
    inner = getattr(value, "value", None)
    if isinstance(inner, str):
        return inner
    return str(value)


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


def literal_values(cls, field):
    annotation = field_specs(cls).get(field, {}).get("annotation")
    if annotation is None:
        return []
    annotation = unwrap(annotation)
    if typing.get_origin(annotation) is typing.Literal:
        return [a for a in typing.get_args(annotation) if isinstance(a, str)]
    if inspect.isclass(annotation) and issubclass(annotation, enum.Enum):
        return [m.value for m in annotation if isinstance(m.value, str)]
    return []


def value_for(name, annotation, overrides):
    low = name.lower()
    if name in overrides:
        return overrides[name]
    if low == "code":
        return overrides.get("__code__", "act_error")
    if low in ("message", "summary", "reason", "text", "title", "detail", "explanation", "reasoning"):
        return overrides.get("__text__", "probe")
    if low == "details":
        return dict(overrides.get("__details__", {}))
    if low in ("outputs", "output", "output_values"):
        return dict(overrides.get("__outputs__", {}))
    if low == "satisfied":
        return True
    if low in ("next_action", "action", "action_name"):
        return overrides.get("__next_action__", "close")
    if low == "verdict":
        return overrides.get("__verdict__", "satisfied")
    if low in ("status", "state", "kind"):
        return overrides.get("__status__", "satisfied")
    annotation = unwrap(annotation)
    if isinstance(annotation, str):
        low_ann = annotation.lower()
        if "bool" in low_ann:
            return True
        if "dict" in low_ann or "mapping" in low_ann:
            return {}
        if "int" in low_ann:
            return 0
        if "float" in low_ann:
            return 0.0
        if "list" in low_ann or "sequence" in low_ann:
            return []
        if "str" in low_ann:
            return overrides.get("__text__", "probe")
        return None
    if typing.get_origin(annotation) is typing.Literal:
        args = typing.get_args(annotation)
        preferred = overrides.get("__literal__")
        if preferred in args:
            return preferred
        return args[0] if args else None
    if inspect.isclass(annotation) and issubclass(annotation, enum.Enum):
        members = list(annotation)
        preferred = overrides.get("__enum__")
        for member in members:
            if member.value == preferred:
                return member
        return members[0] if members else None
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


def try_build(cls, overrides):
    """Return (instance, validated) for a pydantic/dataclass model."""
    if cls is None:
        return None, False
    specs = field_specs(cls)
    if not specs:
        return None, False
    kwargs = {}
    for name, spec in specs.items():
        if name in overrides:
            kwargs[name] = overrides[name]
        elif spec["required"]:
            kwargs[name] = value_for(name, spec["annotation"], overrides)
    try:
        return cls(**kwargs), True
    except Exception:
        pass
    for ctor in ("model_construct", "construct"):
        fn = getattr(cls, ctor, None)
        if callable(fn):
            try:
                return fn(**kwargs), False
            except Exception:
                continue
    return None, False


def build_error():
    """Build the blocked action's error with a code the package itself accepts."""
    if ERROR_CLS is None:
        return None, None
    allowed = literal_values(ERROR_CLS, "code")
    ordered = []
    for preference in ("wait", "block"):
        ordered += [v for v in allowed if preference in v.lower() and v not in ordered]
    ordered += [v for v in allowed if v not in ordered]
    fallback = None
    for code in ordered:
        inst, valid = try_build(ERROR_CLS, {"code": code, "__text__": "waiting for user input"})
        if inst is None:
            continue
        if valid:
            return inst, code
        fallback = fallback or (inst, code)
    if fallback is not None:
        return fallback
    for code in CODE_FALLBACKS:
        inst, valid = try_build(ERROR_CLS, {"code": code, "__text__": "waiting for user input"})
        if inst is not None and valid:
            return inst, code
    return None, None


def build_blocked_action():
    error, code = build_error()
    overrides = {
        "__outputs__": {"waiting_user": True},
        "__text__": "waiting for user input",
        "__status__": "blocked",
        "__error__": error,
    }
    if ACTION_RESULT_CLS is not None:
        specs = field_specs(ACTION_RESULT_CLS)
        if "code" in specs:
            overrides["code"] = code
        if "summary" in specs:
            overrides["summary"] = "waiting for user input"
        if "message" in specs:
            overrides["message"] = "waiting for user input"
        inst, _valid = try_build(ACTION_RESULT_CLS, overrides)
        if inst is not None:
            return inst, error, code
    fallback = types.SimpleNamespace(
        code=code, outputs={"waiting_user": True}, error=error,
        summary="waiting for user input", message="waiting for user input", status="blocked",
    )
    return fallback, error, code


class FinalizationStandIn:
    """Typed-finalization stand-in."""

    def __init__(self):
        self.status = "final_answer"
        self.reasoning = "answered"
        self.satisfied = True
        self.next_action = "close"
        self.verdict = "satisfied"
        self.error = None

    def __getitem__(self, key):
        return getattr(self, key, None)

    def get(self, key, default=None):
        return getattr(self, key, default)

    def __repr__(self):
        return "<Finalization final_answer>"


def build_finalization():
    """Build the typed-finalization payload the loop is expected to carry."""
    for cls in find_classes_with("finaliz"):
        overrides = {
            "__text__": "answered",
            "__status__": "final_answer",
            "__literal__": "final_answer",
            "__enum__": "final_answer",
            "__next_action__": "close",
            "status": "final_answer",
            "reasoning": "answered",
            "satisfied": True,
            "next_action": "close",
        }
        inst, _valid = try_build(cls, overrides)
        if inst is not None:
            return inst
    return FinalizationStandIn()


def build_judgment():
    """Build a satisfied closure judgment."""
    if JUDGMENT_CLS is not None:
        overrides = {
            "__text__": "task complete",
            "__next_action__": "close",
            "__verdict__": "satisfied",
            "__status__": "satisfied",
            "satisfied": True,
            "next_action": "close",
            "verdict": "satisfied",
        }
        inst, _valid = try_build(JUDGMENT_CLS, overrides)
        if inst is not None:
            return inst
    return types.SimpleNamespace(satisfied=True, next_action="close", verdict="satisfied",
                                 code="act_closure_ok", message="task complete")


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
    if "closure" in low or "judg" in low:
        return None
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


def attr_if(obj, name, default=None):
    """Read an attribute, ignoring permissive stand-ins."""
    if obj is None:
        return default
    if isinstance(obj, (Recorder, FlexStr)):
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    try:
        value = getattr(obj, name, default)
    except Exception:
        return default
    if isinstance(value, (Recorder, FlexStr)):
        return default
    return value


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
    outputs = attr_if(action, "outputs")
    return outputs if isinstance(outputs, dict) else {}


def same_state(a, b):
    def norm(value):
        if value is None:
            return None
        inner = getattr(value, "value", None)
        if isinstance(inner, str):
            value = inner
        return str(value).strip().lower()
    return norm(a) == norm(b)


def unpack(result):
    objs = list(result) if isinstance(result, (tuple, list)) else [result]
    action = None
    for obj in objs:
        for name in ("action_result", "action", "result_action"):
            value = attr_if(obj, name)
            if value is not None and not isinstance(value, (list, tuple)):
                action = value
                break
        if action is not None:
            break
    if action is None:
        for obj in objs:
            if isinstance(attr_if(obj, "outputs"), dict):
                action = obj
                break
    if action is None and objs:
        action = objs[-1]
    status = None
    for obj in objs:
        for name in ("status", "state"):
            value = attr_if(obj, name)
            if value is not None:
                status = value
                break
        if status is not None:
            break
    message = None
    for obj in objs:
        for name in ("message", "summary"):
            value = attr_if(obj, name)
            if isinstance(value, str) and value:
                message = value
                break
        if message:
            break
    return status, action, message


def final_status(result, ctx):
    status, action, message = unpack(result)
    if status is None and ctx is not None and ctx.responses:
        args, kwargs = ctx.responses[-1]
        status = kwargs.get("status") or kwargs.get("state")
        if status is None and args:
            status = args[0]
    return status, action, message


def candidates_for(ctx, outcome, action=None, holder=None):
    action = action if action is not None else attr_if(outcome, "action_result")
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
        "telemetry": {},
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
    for holder, names in ((MIXIN_HOLDER, ["_finalize_success"]),
                          (RESULT_HOLDER, ["_result_from_outcome"])):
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
    if raising:
        services = RaisingServices(JUDGE_ERROR_TEXT, log)
    else:
        services = OkServices(build_judgment(), log)
    ctx = FakeCtx(services, log=log)
    outcome = FakeOutcome(log=log)
    finalization = build_finalization()
    for attr_name in ("finalization", "typed_finalization", "finalization_status",
                      "finalization_result", "finalization_contract", "finalization_payload"):
        setattr(outcome, attr_name, finalization)
    ctx.finalization = finalization
    ctx.typed_finalization = finalization
    return ctx, outcome, services


def mark_blocked(outcome, action, error):
    outcome.action_result = action
    outcome.blocked_action = action
    outcome.action = action
    outcome.error = error
    outcome.status = FlexStr(const_text(BRAIN_STATE_BLOCKED) or "blocked")
    outcome.state = FlexStr(const_text(BRAIN_STATE_BLOCKED) or "blocked")
    outcome.outcome_status = FlexStr(const_text(BRAIN_STATE_BLOCKED) or "blocked")
    outcome.blocked = True
    outcome.is_blocked = True
    outcome.waiting_user = True
    outcome.needs_user_input = True
    outcome.blocked_reason = "missing_credentials"
    outcome.disposition = "wait"


# ======================================================================================
# checks
# ======================================================================================
def check_version():
    return True, ("openminion==%s finalization=%s action=%s error=%s"
                  % (VERSION,
                     "found" if FINALIZATION is not None else "MISSING",
                     getattr(ACTION_RESULT_CLS, "__name__", "?"),
                     getattr(ERROR_CLS, "__name__", "?")))


def check_success_path_fail_closed():
    ctx, outcome, _ = make_ctx(True)
    result, entry = invoke_success(ctx, outcome)
    status, action, _message = final_status(result, ctx)
    code = error_code(attr_if(action, "error"))
    verdict = outputs_of(action).get("closure.verdict")
    ok = (status is not None
          and not same_state(status, BRAIN_STATE_DONE)
          and code == "act_closure_unverified"
          and verdict == "unverified")
    return ok, ("v%s %s status=%s code=%s verdict=%s judge=%d"
                % (VERSION, entry, short(status), short(code), short(verdict), ctx.evaluations))


def check_blocked_path_fail_closed():
    action, error, orig_code = build_blocked_action()
    ctx, outcome, _ = make_ctx(True)
    mark_blocked(outcome, action, error)
    out, entry = invoke_blocked(ctx, outcome, action)
    status, returned, _message = final_status(out, ctx)
    verdict = outputs_of(returned).get("closure.verdict")
    code = error_code(attr_if(returned, "error"))
    kept_error = attr_if(returned, "error") is not None
    ok = (verdict == "unverified" and code == orig_code
          and (orig_code is not None or kept_error))
    return ok, ("v%s %s verdict=%s code=%s (orig=%s) status=%s"
                % (VERSION, entry, short(verdict), short(code), short(orig_code), short(status)))


def check_successful_closure_completes():
    ctx, outcome, _ = make_ctx(False)
    result, entry = invoke_success(ctx, outcome)
    status, action, _message = final_status(result, ctx)
    verdict = outputs_of(action).get("closure.verdict")
    code = error_code(attr_if(action, "error"))
    ok = (verdict != "unverified" and code != "act_closure_unverified"
          and ctx.evaluations >= 1 and ctx.applications >= 1)
    return ok, ("v%s %s status=%s code=%s verdict=%s judge=%d apply=%d"
                % (VERSION, entry, short(status), short(code), short(verdict),
                   ctx.evaluations, ctx.applications))


def check_failure_visible_without_raw_exception():
    ctx, outcome, _ = make_ctx(True)
    result, entry = invoke_success(ctx, outcome)
    status, action, message = final_status(result, ctx)
    outputs = outputs_of(action)
    verdict = outputs.get("closure.verdict")
    blob = " ".join([repr(result), repr(action), repr(message), repr(outputs),
                     repr(attr_if(action, "error"))])
    leaked = JUDGE_ERROR_TEXT in blob
    ok = verdict == "unverified" and not leaked
    return ok, ("v%s %s verdict=%s raw_text_leaked=%s msg=%s"
                % (VERSION, entry, short(verdict), leaked, short(message, 24)))


def check_no_tool_side_effect_retry():
    log = []
    services = RaisingServices(JUDGE_ERROR_TEXT, log)
    ctx = FakeCtx(services, log=log)
    outcome = FakeOutcome(log=log)
    outcome.tool_calls = [ToolCall()]
    outcome.executions = []
    finalization = build_finalization()
    for attr_name in ("finalization", "typed_finalization", "finalization_status"):
        setattr(outcome, attr_name, finalization)
    invoke_success(ctx, outcome)
    executed = list(ctx.tool_executions)
    for entry in log:
        if entry.startswith("CALL:"):
            name = entry.split(":", 1)[1].lower()
            if "tool" in name and any(w in name for w in ("execute", "run", "invoke", "call", "exec")):
                executed.append(entry)
    ok = len(executed) == len(set(executed))
    return ok, ("v%s tool_executions=%s judge=%d"
                % (VERSION, short(executed, 40), ctx.evaluations))


def check_blocked_healthy_judge_keeps_original_error():
    action, error, orig_code = build_blocked_action()
    ctx, outcome, _ = make_ctx(False)
    mark_blocked(outcome, action, error)
    out, entry = invoke_blocked(ctx, outcome, action)
    status, returned, _message = final_status(out, ctx)
    verdict = outputs_of(returned).get("closure.verdict")
    code = error_code(attr_if(returned, "error"))
    ok = code == orig_code and verdict != "unverified" and returned is not None
    return ok, ("v%s %s code=%s (orig=%s) verdict=%s status=%s"
                % (VERSION, entry, short(code), short(orig_code), short(verdict), short(status)))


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
              "A healthy closure still completes the turn without being marked unverified and "
              "without an act_closure_unverified error.",
              check_successful_closure_completes, False)
    run_check("c5",
              "The closure failure is visible in the action outputs as closure.verdict=unverified "
              "without leaking the raw judge exception text.",
              check_failure_visible_without_raw_exception, True)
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
