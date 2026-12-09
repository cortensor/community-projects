"""Best-effort AST allowlist static pre-check & OpenMinion 0.1 contract linter for MinionForge.

NOTE: AST static analysis is a best-effort static pre-check to catch unsafe or
malformed generated modules before approval and execution. It is bypassable in
CPython and is NOT an OS or container security boundary.
"""

from __future__ import annotations

import ast
from typing import Any

ALLOWED_PLUGIN_IMPORT_ROOTS = frozenset(
    {
        "__future__",
        "math",
        "statistics",
        "collections",
        "json",
        "re",
        "datetime",
        "functools",
        "itertools",
        "dataclasses",
    }
)

_ALLOWED_TYPING_EXPORTS = frozenset(
    {
        "Any",
        "Optional",
        "Sequence",
        "Mapping",
        "Iterable",
        "Union",
        "Tuple",
        "List",
        "Dict",
    }
)

ALLOWED_PLUGIN_EXACT_FROM: dict[str, frozenset[str]] = {
    "typing": _ALLOWED_TYPING_EXPORTS,
    "openminion.tools": frozenset({"Plugin", "build_registrar", "tool"}),
}

FORBIDDEN_IMPORT_SYMBOLS = frozenset(
    {
        "sys",
        "_sys",
        "os",
        "_os",
        "builtins",
        "_builtins",
        "inspect",
        "importlib",
        "subprocess",
        "codecs",
        "types",
        "shutil",
        "pathlib",
        "io",
        "_io",
        "_imp",
        "_posixsubprocess",
        "posix",
        "nt",
    }
)

ALLOWED_TEST_IMPORT_ROOTS = frozenset(
    {
        "__future__",
        "math",
        "statistics",
        "collections",
        "json",
        "re",
    }
)

ALLOWED_TEST_EXACT_FROM: dict[str, frozenset[str]] = {
    "asyncio": frozenset({"run"}),
    "typing": _ALLOWED_TYPING_EXPORTS,
    "pathlib": frozenset({"Path"}),
    "openminion.services.runtime.plugins.discovery": frozenset(
        {
            "discover_plugin_manifests",
            "load_plugin_instance",
            "load_plugin_module",
        }
    ),
}

FORBIDDEN_CALL_NAMES = frozenset(
    {
        "eval",
        "exec",
        "__import__",
        "compile",
        "breakpoint",
        "open",
        "getattr",
        "setattr",
        "delattr",
        "globals",
        "locals",
        "vars",
        "dir",
        "input",
        "memoryview",
        "importorskip",
        "get_type_hints",
    }
)

FORBIDDEN_METHOD_NAMES = frozenset(
    {
        "write_text",
        "write_bytes",
        "write",
        "writelines",
        "read_text",
        "read_bytes",
        "read",
        "readline",
        "readlines",
        "glob",
        "rglob",
        "iterdir",
        "walk",
        "stat",
        "lstat",
        "exists",
        "is_file",
        "is_dir",
        "home",
        "cwd",
        "expanduser",
        "importorskip",
        "get_type_hints",
        "unlink",
        "rmdir",
        "mkdir",
        "rename",
        "replace",
        "touch",
        "chmod",
        "symlink_to",
        "hardlink_to",
        "system",
        "popen",
        "spawnl",
        "spawnv",
        "execl",
        "execv",
        "remove",
        "open",
        "format",
        "format_map",
    }
)

FORBIDDEN_ATTR_NAMES = frozenset(
    {
        "cr_frame",
        "cr_code",
        "cr_await",
        "cr_origin",
        "gi_frame",
        "gi_code",
        "gi_yieldfrom",
        "ag_frame",
        "ag_code",
        "ag_await",
        "f_builtins",
        "f_globals",
        "f_locals",
        "f_back",
        "f_code",
        "f_trace",
        "tb_frame",
        "tb_next",
        "co_code",
        "co_consts",
        "co_names",
        "co_varnames",
        "co_freevars",
        "co_cellvars",
        "func_globals",
        "func_code",
        "func_closure",
        "cell_contents",
        "im_func",
        "im_self",
        "im_class",
        "format",
        "format_map",
        *FORBIDDEN_IMPORT_SYMBOLS,
    }
)


def _is_dunder(name: str) -> bool:
    return len(name) >= 4 and name.startswith("__") and name.endswith("__")


def _is_tool_decorator(dec: ast.expr) -> tuple[bool, str | None]:
    """Return (is_tool_decorator, explicit_name_arg) for a function decorator AST node."""
    if isinstance(dec, ast.Name) and dec.id == "tool":
        return True, None
    if isinstance(dec, ast.Attribute) and dec.attr == "tool":
        return True, None
    if isinstance(dec, ast.Call):
        fn = dec.func
        is_tool = (isinstance(fn, ast.Name) and fn.id == "tool") or (
            isinstance(fn, ast.Attribute) and fn.attr == "tool"
        )
        if not is_tool:
            return False, None
        for kw in dec.keywords:
            if kw.arg == "name" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                return True, kw.value.value.strip()
        return True, None
    return False, None


def _is_plugin_class(node: ast.ClassDef) -> bool:
    for base in node.bases:
        if isinstance(base, ast.Name) and base.id == "Plugin":
            return True
        if isinstance(base, ast.Attribute) and base.attr == "Plugin":
            return True
    return False


def _is_build_registrar_call(expr: ast.expr | None) -> bool:
    if not isinstance(expr, ast.Call):
        return False
    fn = expr.func
    if isinstance(fn, ast.Name) and fn.id == "build_registrar":
        return True
    return isinstance(fn, ast.Attribute) and fn.attr == "build_registrar"


def _is_allowed_plugin_root_expr(expr: ast.expr) -> bool:
    """Allow only `Path(__file__).resolve().parent...` for module-level test PLUGIN_ROOT."""
    cur: ast.expr = expr
    while isinstance(cur, ast.Attribute) and cur.attr == "parent":
        cur = cur.value
    if (
        isinstance(cur, ast.Call)
        and isinstance(cur.func, ast.Attribute)
        and cur.func.attr == "resolve"
        and not cur.args
        and not cur.keywords
    ):
        cur = cur.func.value
    return (
        isinstance(cur, ast.Call)
        and isinstance(cur.func, ast.Name)
        and cur.func.id == "Path"
        and len(cur.args) == 1
        and not cur.keywords
        and isinstance(cur.args[0], ast.Name)
        and cur.args[0].id == "__file__"
    )


def _inspect_ast_allowlist(
    tree: ast.AST,
    *,
    allowed_roots: frozenset[str],
    allowed_exact_from: dict[str, frozenset[str]],
    role_label: str,
) -> list[str]:
    """Enforce static import allowlists and block reflection/filesystem/dunder AST patterns."""
    errors: list[str] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root not in allowed_roots:
                    errors.append(
                        f"Disallowed import '{alias.name}' in generated {role_label} (not in allowlist)."
                    )
        elif isinstance(node, ast.ImportFrom):
            if node.level != 0:
                errors.append(f"Relative import is disallowed in generated {role_label}.")
                continue
            mod = node.module or ""
            root = mod.split(".")[0]
            if mod in allowed_exact_from:
                allowed_syms = allowed_exact_from[mod]
                for alias in node.names:
                    if alias.name == "*" or alias.name not in allowed_syms:
                        errors.append(
                            f"Disallowed import '{alias.name}' from '{mod}' in generated {role_label}."
                        )
            elif root in allowed_roots:
                for alias in node.names:
                    if alias.name == "*":
                        errors.append(
                            f"Wildcard import from '{mod}' is disallowed in generated {role_label}."
                        )
                    elif alias.name.startswith("_") or alias.name in FORBIDDEN_IMPORT_SYMBOLS:
                        errors.append(
                            f"Disallowed symbol import '{alias.name}' from '{mod}' in generated {role_label}."
                        )
            else:
                errors.append(
                    f"Disallowed import from '{mod}' in generated {role_label} (not in allowlist)."
                )
        elif isinstance(node, ast.Name):
            if _is_dunder(node.id) and not (role_label == "test" and node.id == "__file__"):
                errors.append(
                    f"Forbidden dunder identifier '{node.id}' in generated {role_label}."
                )
        elif isinstance(node, ast.Subscript):
            if isinstance(node.value, ast.Name) and _is_dunder(node.value.id):
                errors.append(
                    f"Forbidden subscript on dunder object '{node.value.id}[...]' in generated {role_label}."
                )
        elif isinstance(node, ast.Attribute):
            if _is_dunder(node.attr):
                errors.append(
                    f"Forbidden dunder attribute access '.{node.attr}' in generated {role_label}."
                )
            elif node.attr in FORBIDDEN_ATTR_NAMES:
                errors.append(
                    f"Forbidden introspection/module attribute access '.{node.attr}' in generated {role_label}."
                )
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                if node.func.id in FORBIDDEN_CALL_NAMES:
                    errors.append(
                        f"Forbidden builtin call '{node.func.id}()' in generated {role_label}."
                    )
                elif node.func.id == "type" and (len(node.args) >= 3 or bool(node.keywords)):
                    errors.append(
                        f"Dynamic 3-arg type() class construction is forbidden in generated {role_label}."
                    )
                elif role_label == "test" and node.func.id == "Path":
                    if not (
                        len(node.args) == 1
                        and not node.keywords
                        and isinstance(node.args[0], ast.Name)
                        and node.args[0].id == "__file__"
                    ):
                        errors.append(
                            "Path(...) in generated test is restricted to Path(__file__)."
                        )
            elif isinstance(node.func, ast.Attribute):
                if node.func.attr in FORBIDDEN_METHOD_NAMES:
                    errors.append(
                        f"Forbidden method call '.{node.func.attr}()' in generated {role_label}."
                    )

    return errors


def inspect_generated_plugin_source(code: str, *, plugin_slug: str) -> dict[str, Any]:
    """Perform best-effort static AST allowlist & OpenMinion contract-v1 verification on plugin code."""
    tool_names: list[str] = []
    plugin_classes: list[str] = []
    has_registrar = False

    if not code or not code.strip():
        return {
            "safe": False,
            "errors": ["Plugin source code is empty."],
            "tool_names": [],
            "plugin_classes": [],
            "has_registrar": False,
        }

    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return {
            "safe": False,
            "errors": [f"SyntaxError at line {exc.lineno}: {exc.msg}"],
            "tool_names": [],
            "plugin_classes": [],
            "has_registrar": False,
        }

    errors = _inspect_ast_allowlist(
        tree,
        allowed_roots=ALLOWED_PLUGIN_IMPORT_ROOTS,
        allowed_exact_from=ALLOWED_PLUGIN_EXACT_FROM,
        role_label="plugin",
    )
    expected_prefix = f"plugin.{plugin_slug}."

    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            continue
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for dec in node.decorator_list:
                is_tool, explicit_name = _is_tool_decorator(dec)
                if is_tool:
                    resolved = explicit_name or node.name
                    tool_names.append(resolved)
                    if not resolved.startswith(expected_prefix):
                        errors.append(
                            f"@tool name '{resolved}' must stay in manifest namespace '{expected_prefix}*'."
                        )
        elif isinstance(node, ast.ClassDef):
            if _is_plugin_class(node):
                plugin_classes.append(node.name)
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        if item.name == "register_tools":
                            errors.append(
                                "Do not override Plugin.register_tools(); export module-level REGISTRAR = build_registrar(...) instead."
                            )
                        if any(_is_tool_decorator(dec)[0] for dec in item.decorator_list):
                            errors.append(
                                f"Found @tool decorator inside class '{node.name}'; move the @tool function to module top-level (no 'self' parameter) "
                                f"and pass that function to REGISTRAR = build_registrar(<fn_name>.tool_family_spec(module_id='{plugin_slug}', min_scope_default='READ_ONLY'))."
                            )
            else:
                errors.append(f"Unexpected top-level class '{node.name}' outside Plugin subclass.")
        elif isinstance(node, ast.Assign):
            is_reg = False
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "REGISTRAR":
                    is_reg = True
                    if _is_build_registrar_call(node.value):
                        has_registrar = True
                    else:
                        errors.append("REGISTRAR must be assigned the result of build_registrar(...).")
            if not is_reg and any(isinstance(n, ast.Call) for n in ast.walk(node.value)):
                errors.append("Top-level function calls in plugin assignments are forbidden (except REGISTRAR = build_registrar(...)).")
        elif isinstance(node, ast.AnnAssign):
            is_reg = isinstance(node.target, ast.Name) and node.target.id == "REGISTRAR"
            if is_reg:
                if _is_build_registrar_call(node.value):
                    has_registrar = True
                else:
                    errors.append("REGISTRAR must be assigned the result of build_registrar(...).")
            elif node.value is not None and any(isinstance(n, ast.Call) for n in ast.walk(node.value)):
                errors.append("Top-level function calls in plugin assignments are forbidden.")
        else:
            errors.append(
                f"Disallowed top-level statement '{type(node).__name__}' in generated plugin module."
            )

    if len(plugin_classes) != 1:
        errors.append(
            f"Expected exactly 1 Plugin subclass, found {len(plugin_classes)} ({plugin_classes})."
        )
    if not tool_names:
        errors.append("Expected at least 1 @tool-decorated function in the plugin module.")
    if not has_registrar:
        errors.append("Missing module-level REGISTRAR = build_registrar(...) export.")

    return {
        "safe": len(errors) == 0,
        "errors": errors,
        "tool_names": tool_names,
        "plugin_classes": plugin_classes,
        "has_registrar": has_registrar,
    }


def inspect_generated_test_source(code: str, *, plugin_slug: str) -> dict[str, Any]:
    """Perform best-effort static AST allowlist verification on generated pytest source."""
    if not code or not code.strip():
        return {
            "safe": False,
            "errors": [f"Generated test suite for '{plugin_slug}' is empty."],
            "test_functions": [],
        }

    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return {
            "safe": False,
            "errors": [f"Test SyntaxError at line {exc.lineno}: {exc.msg}"],
            "test_functions": [],
        }

    errors = _inspect_ast_allowlist(
        tree,
        allowed_roots=ALLOWED_TEST_IMPORT_ROOTS,
        allowed_exact_from=ALLOWED_TEST_EXACT_FROM,
        role_label="test",
    )
    test_functions: list[str] = []

    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            continue
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.startswith("test_"):
                test_functions.append(node.name)
                has_params = bool(
                    node.args.args
                    or node.args.posonlyargs
                    or node.args.kwonlyargs
                    or node.args.vararg
                    or node.args.kwarg
                )
                if has_params:
                    errors.append(
                        f"Test function '{node.name}' must not declare fixture or parameter arguments."
                    )
            continue
        if isinstance(node, ast.Assign):
            is_plugin_root = (
                len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id == "PLUGIN_ROOT"
                and _is_allowed_plugin_root_expr(node.value)
            )
            if not is_plugin_root and any(isinstance(n, ast.Call) for n in ast.walk(node.value)):
                errors.append(
                    "Top-level function calls in test module assignments are forbidden (except PLUGIN_ROOT = Path(__file__).resolve()...)."
                )
            continue
        if isinstance(node, ast.AnnAssign):
            if node.value is not None and any(isinstance(n, ast.Call) for n in ast.walk(node.value)):
                errors.append("Top-level function calls in test module assignments are forbidden.")
            continue
        errors.append(
            f"Disallowed top-level statement '{type(node).__name__}' in generated test module."
        )

    if not test_functions:
        errors.append("Expected at least 1 top-level `test_*` function in generated test code.")

    return {
        "safe": len(errors) == 0,
        "errors": errors,
        "test_functions": test_functions,
    }
