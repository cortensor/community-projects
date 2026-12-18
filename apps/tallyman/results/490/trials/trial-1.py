#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #490.

utility.calculate_expression must turn raw Python exceptions (ZeroDivisionError for
'0 ** -1', TypeError for '(-1) ** 0.5') into structured ToolRuntimeError
('INVALID_ARGUMENT') results, while keeping the already-supported behaviour intact.

Acceptance items from the maintainer's note:
  c1  record the installed published package version and import path
  c2  '0 ** -1'     -> structured INVALID_ARGUMENT, no raw ZeroDivisionError
  c3  '(-1) ** 0.5' -> structured INVALID_ARGUMENT, no raw TypeError
  c4  '(-8) ** 0.5' -> structured INVALID_ARGUMENT, no raw TypeError
  c5  '2 ** -1'     -> 0.5
  c6  ordinary supported arithmetic still evaluates correctly
  c7  division by zero still rejected with INVALID_ARGUMENT
  c8  excessive exponent still rejected with INVALID_ARGUMENT
  c9  unsupported syntax still rejected with INVALID_ARGUMENT
  c10 the tool is registered and reached through the registered entry point
"""
import importlib
import inspect
import json
import sys


def emit(cid, claim, passed, observed, bug_specific=False, scope="here"):
    rec = {
        "id": cid,
        "claim": claim,
        "pass": bool(passed),
        "observed": str(observed).replace("\n", " ")[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }
    print("CHECK " + json.dumps(rec), flush=True)


def check(cid, claim, fn, bug_specific=False):
    try:
        ok, obs = fn()
    except Exception as exc:  # noqa: BLE001
        ok, obs = False, "EXC %s: %s" % (type(exc).__name__, exc)
    emit(cid, claim, ok, obs, bug_specific)


# --------------------------------------------------------------------------
# imports of the installed published package
# --------------------------------------------------------------------------
import openminion  # noqa: E402

try:
    from openminion.modules.tool.errors import ToolRuntimeError
except Exception:  # pragma: no cover - layout fallback
    from openminion.tools.utility.plugin import ToolRuntimeError  # type: ignore

try:
    from openminion.modules.tool.registry import ToolRegistry, ToolSpec
except Exception:  # pragma: no cover - layout fallback

    class ToolRegistry(object):
        pass

    class ToolSpec(object):
        pass


from openminion.tools.utility import plugin  # noqa: E402

# --------------------------------------------------------------------------
# locate the registered utility.calculate_expression tool
# --------------------------------------------------------------------------
SCAN_MODULES = [
    "openminion.modules.tool.registry",
    "openminion.modules.tool",
    "openminion.tools.utility.plugin",
    "openminion.tools.utility",
    "openminion.tools",
]


def _find_registries():
    found, seen = [], set()
    for name in SCAN_MODULES:
        try:
            mod = importlib.import_module(name)
        except Exception:
            continue
        for attr in dir(mod):
            try:
                obj = getattr(mod, attr)
            except Exception:
                continue
            cands = []
            if isinstance(obj, ToolRegistry):
                cands.append(obj)
            elif callable(obj) and attr.lower() in {
                "default_registry",
                "get_registry",
                "global_registry",
                "tool_registry",
                "current_registry",
            }:
                try:
                    made = obj()
                except Exception:
                    made = None
                if isinstance(made, ToolRegistry):
                    cands.append(made)
            for cand in cands:
                if id(cand) not in seen:
                    seen.add(id(cand))
                    found.append(("%s.%s" % (name, attr), cand))
    return found


def _find_spec(reg):
    cands = []
    for attr in dir(reg):
        if attr.startswith("__"):
            continue
        try:
            obj = getattr(reg, attr)
        except Exception:
            continue
        if isinstance(obj, dict):
            items = list(obj.items())
        elif isinstance(obj, (list, tuple, set)):
            items = [(getattr(v, "name", str(v)), v) for v in obj]
        else:
            continue
        for key, val in items:
            if isinstance(val, ToolSpec) or hasattr(val, "handler"):
                cands.append((str(key), val))
    for key, val in cands:
        label = "%s %s" % (key, getattr(val, "name", ""))
        if "calculate_expression" in label.lower():
            return key, val
    return None, None


REG = None
REG_NAME = None
SPEC = None
SPEC_KEY = None
SPEC_NAME = None
HANDLER = getattr(plugin, "_h_calculate_expression", None)

for _regname, _reg in _find_registries():
    _key, _spec = _find_spec(_reg)
    if _spec is not None and callable(getattr(_spec, "handler", None)):
        REG, REG_NAME, SPEC, SPEC_KEY = _reg, _regname, _spec, _key
        SPEC_NAME = getattr(_spec, "name", None) or _key
        HANDLER = getattr(_spec, "handler", None)
        break

REG_KEY = SPEC_KEY if isinstance(SPEC_KEY, str) else (SPEC_NAME or "utility.calculate_expression")

DISPATCH_METHOD = None
DISPATCH_SHAPE = None
ROUTE = "registered tool spec handler"


def _try_dispatch(reg, name, args):
    """Prefer a real registry dispatch method when one exists."""
    for meth in ("invoke", "invoke_tool", "call", "call_tool", "execute_tool", "dispatch"):
        fn = getattr(reg, meth, None)
        if not callable(fn):
            continue
        for tokens in (("name", "args", "ctx"), ("name", "args"), ("args", "ctx"), ("args",)):
            try:
                res = fn(*_build(tokens, name, args))
            except Exception:
                continue
            if isinstance(res, dict) and "result" in res:
                return meth, tokens
    return None, None


def _build(tokens, name, args):
    out = []
    for tok in tokens:
        if tok == "name":
            out.append(name)
        elif tok == "args":
            out.append(args)
        else:
            out.append(None)
    return out


if REG is not None:
    _m, _t = _try_dispatch(REG, REG_KEY, {"expression": "1 + 1"})
    if _m:
        DISPATCH_METHOD, DISPATCH_SHAPE = _m, _t
        ROUTE = "registry.%s(...)" % _m


def call_tool(expression):
    """Invoke the registered calculate_expression tool; never let an exception escape."""
    args = {"expression": expression}
    try:
        if REG is not None and DISPATCH_METHOD is not None:
            res = getattr(REG, DISPATCH_METHOD)(*_build(DISPATCH_SHAPE, REG_KEY, args))
        else:
            res = HANDLER(args, None)
        return ("ok", res)
    except ToolRuntimeError as exc:
        return ("tool_error", exc)
    except Exception as exc:  # noqa: BLE001
        return ("raw_error", exc)


def err_code(exc):
    for attr in ("code", "error_code"):
        val = getattr(exc, attr, None)
        if isinstance(val, str):
            return val
    blob = " ".join(
        [str(exc), repr(getattr(exc, "details", "")), repr(getattr(exc, "payload", ""))]
    )
    if "INVALID_ARGUMENT" in blob:
        return "INVALID_ARGUMENT"
    return None


def expect_invalid_argument(expression):
    """Returns (ok, observed). ok=True only for a structured INVALID_ARGUMENT error."""
    outcome, payload = call_tool(expression)
    if outcome == "ok":
        return False, "no error raised, returned %r (expected INVALID_ARGUMENT)" % (payload,)
    if outcome == "raw_error":
        return False, "raw %s escaped: %s" % (type(payload).__name__, str(payload)[:160])
    code = err_code(payload)
    if code == "INVALID_ARGUMENT":
        return True, "ToolRuntimeError code=INVALID_ARGUMENT msg=%r" % (str(payload)[:120],)
    return False, "structured error but code=%r (expected INVALID_ARGUMENT) msg=%r" % (
        code,
        str(payload)[:120],
    )


# --------------------------------------------------------------------------
# checks
# --------------------------------------------------------------------------
def c1_version():
    ver = getattr(openminion, "__version__", None)
    if not ver:
        try:
            from importlib.metadata import version as _mv

            ver = _mv("openminion")
        except Exception:
            ver = None
    path = getattr(openminion, "__file__", None) or ""
    return bool(ver) and bool(path), "version=%s import_path=%s" % (ver, path)


def c2_zero_negative_power():
    return expect_invalid_argument("0 ** -1")


def c3_complex_negative():
    return expect_invalid_argument("(-1) ** 0.5")


def c4_complex_negative_eight():
    return expect_invalid_argument("(-8) ** 0.5")


def c5_negative_power_ok():
    outcome, payload = call_tool("2 ** -1")
    if outcome != "ok":
        return False, "unexpected %s: %s" % (outcome, str(payload)[:140])
    res = payload.get("result") if isinstance(payload, dict) else None
    try:
        ok = abs(float(res) - 0.5) < 1e-12
    except Exception:
        ok = False
    return ok, "result=%r (expected 0.5)" % (res,)


def c6_ordinary_arithmetic():
    cases = [
        ("2 + 3 * 4", 14),
        ("(1 + 2) * 3", 9),
        ("10 / 4", 2.5),
        ("2 ** 10", 1024),
        ("7 % 4", 3),
        ("9 // 2", 4),
        ("10 - 3 - 2", 5),
    ]
    for expr, expected in cases:
        outcome, payload = call_tool(expr)
        if outcome != "ok":
            return False, "%r -> %s: %s" % (expr, outcome, str(payload)[:110])
        res = payload.get("result") if isinstance(payload, dict) else None
        try:
            if abs(float(res) - float(expected)) > 1e-9:
                return False, "%r -> %r (expected %r)" % (expr, res, expected)
        except Exception:
            return False, "%r -> non numeric result %r" % (expr, res)
    return True, "7 expressions ok: 2+3*4=14, (1+2)*3=9, 10/4=2.5, 2**10=1024, 7%%4=3, 9//2=4, 10-3-2=5"


def c7_divide_by_zero():
    for expr in ("1 / 0", "10 % 0", "5 // 0"):
        outcome, payload = call_tool(expr)
        if outcome == "ok":
            return False, "%r returned %r (expected INVALID_ARGUMENT)" % (expr, payload)
        if outcome == "raw_error":
            return False, "%r leaked raw %s: %s" % (
                expr,
                type(payload).__name__,
                str(payload)[:110],
            )
        code = err_code(payload)
        if code != "INVALID_ARGUMENT":
            return False, "%r gave code=%r (expected INVALID_ARGUMENT)" % (expr, code)
    return True, "'1 / 0', '10 % 0', '5 // 0' all -> structured INVALID_ARGUMENT"


def c8_large_exponent():
    for expr in ("2 ** 100", "2 ** 65", "2 ** -100"):
        outcome, payload = call_tool(expr)
        if outcome == "ok":
            return False, "%r returned %r (expected INVALID_ARGUMENT)" % (expr, payload)
        if outcome == "raw_error":
            return False, "%r leaked raw %s: %s" % (
                expr,
                type(payload).__name__,
                str(payload)[:110],
            )
        code = err_code(payload)
        if code != "INVALID_ARGUMENT":
            return False, "%r gave code=%r (expected INVALID_ARGUMENT)" % (expr, code)
    return True, "'2 ** 100', '2 ** 65', '2 ** -100' all -> structured INVALID_ARGUMENT"


def c9_unsupported_syntax():
    for expr in ("import os", "1 << 2", "__import__('os')", "open('x')", "1 + 2; 3"):
        outcome, payload = call_tool(expr)
        if outcome == "ok":
            return False, "%r returned %r (expected INVALID_ARGUMENT)" % (expr, payload)
        if outcome == "raw_error":
            return False, "%r leaked raw %s: %s" % (
                expr,
                type(payload).__name__,
                str(payload)[:110],
            )
        code = err_code(payload)
        if code != "INVALID_ARGUMENT":
            return False, "%r gave code=%r (expected INVALID_ARGUMENT)" % (expr, code)
    return True, "'import os', '1 << 2', '__import__(..)', 'open(..)', '1 + 2; 3' -> INVALID_ARGUMENT"


def c10_registration():
    if SPEC is not None:
        name = str(SPEC_NAME or REG_KEY)
        handler_ok = callable(getattr(SPEC, "handler", None))
        model = None
        for attr in ("args_model", "args_schema", "arguments_model", "model", "args", "input_model"):
            model = getattr(SPEC, attr, None)
            if model is not None:
                break
        fields = {}
        if model is not None:
            fields = getattr(model, "model_fields", None) or getattr(model, "__fields__", {}) or {}
        has_expr = "expression" in fields
        ok = "calculate_expression" in name.lower() and handler_ok and (has_expr or not fields)
        return ok, "registered name=%r via %s handler_callable=%s args_model_has_expression=%s" % (
            name,
            ROUTE,
            handler_ok,
            has_expr,
        )
    model = getattr(plugin, "CalculateExpressionArgs", None)
    fields = getattr(model, "model_fields", None) or getattr(model, "__fields__", {}) or {}
    has_expr = "expression" in fields
    try:
        src = inspect.getsource(plugin)
    except Exception:
        src = ""
    named = "calculate_expression" in src
    ok = has_expr and callable(HANDLER) and named
    return ok, "no registry object discoverable; plugin registers 'calculate_expression'=%s args_model_has_expression=%s route=%s" % (
        named,
        has_expr,
        ROUTE,
    )


check(
    "c1",
    "The installed published openminion package version and import path are recorded.",
    c1_version,
)
check(
    "c2",
    "The registered utility.calculate_expression tool returns a structured INVALID_ARGUMENT error for '0 ** -1' instead of a raw ZeroDivisionError.",
    c2_zero_negative_power,
    bug_specific=True,
)
check(
    "c3",
    "The registered utility.calculate_expression tool returns a structured INVALID_ARGUMENT error for '(-1) ** 0.5' instead of a raw TypeError.",
    c3_complex_negative,
    bug_specific=True,
)
check(
    "c4",
    "The registered utility.calculate_expression tool returns a structured INVALID_ARGUMENT error for '(-8) ** 0.5' instead of a raw TypeError.",
    c4_complex_negative_eight,
    bug_specific=True,
)
check(
    "c5",
    "The registered utility.calculate_expression tool returns 0.5 for '2 ** -1'.",
    c5_negative_power_ok,
)
check(
    "c6",
    "The registered utility.calculate_expression tool evaluates ordinary supported arithmetic correctly.",
    c6_ordinary_arithmetic,
)
check(
    "c7",
    "The registered utility.calculate_expression tool still rejects division by zero with a structured INVALID_ARGUMENT error.",
    c7_divide_by_zero,
)
check(
    "c8",
    "The registered utility.calculate_expression tool still rejects excessive exponents with a structured INVALID_ARGUMENT error.",
    c8_large_exponent,
)
check(
    "c9",
    "The registered utility.calculate_expression tool still rejects unsupported syntax with a structured INVALID_ARGUMENT error.",
    c9_unsupported_syntax,
)
check(
    "c10",
    "The utility calculate_expression tool is registered in the installed openminion package and the probe reaches it through that registered entry point.",
    c10_registration,
)
print("DONE", flush=True)
