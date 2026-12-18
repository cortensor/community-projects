"""Deterministic Python AST & JSON Schema Tool-Call Validator for PoI Execution."""

from __future__ import annotations

import ast
from dataclasses import dataclass
import json
import re
from typing import Any, Mapping, Sequence

from .quorum import sha256_hex

_IDENT_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]{1,63}$")

_FORBIDDEN_SUBSTRINGS = (
    "__class__",
    "__subclasses__",
    "__bases__",
    "__globals__",
    "__builtins__",
    "__import__",
    "__proto__",
    "os.system",
    "subprocess.",
    "eval(",
    "exec(",
)

_ALLOWED_AST_NODES = (
    ast.Expression,
    ast.Call,
    ast.Name,
    ast.Load,
    ast.Constant,
    ast.Dict,
    ast.List,
    ast.Tuple,
    ast.keyword,
    ast.UnaryOp,
    ast.USub,
    ast.UAdd,
)

_FORBIDDEN_CALL_NAMES = frozenset(
    {
        "eval",
        "exec",
        "compile",
        "open",
        "__import__",
        "getattr",
        "setattr",
        "delattr",
        "globals",
        "locals",
        "vars",
        "input",
        "breakpoint",
    }
)


@dataclass(frozen=True)
class ASTValidationResult:
    valid: bool
    reason: str
    normalized_call: str
    ast_sha256: str | None
    parsed_arguments: dict[str, Any]


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _walk_python_expr_ast(expr_text: str) -> tuple[bool, str]:
    """Parse a Python call/literal expression via ast.parse and enforce deterministic node safety."""
    try:
        tree = ast.parse(expr_text, mode="eval")
    except SyntaxError as exc:
        return False, f"python_ast_syntax_error:{exc.msg}"

    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            if node.attr.startswith("__"):
                return False, f"blocked_dunder_attribute:{node.attr}"
            return False, f"blocked_attribute_traversal:{node.attr}"
        if not isinstance(node, _ALLOWED_AST_NODES):
            return False, f"blocked_ast_node:{type(node).__name__}"
        if isinstance(node, ast.Name) and (
            node.id.startswith("__") or node.id in _FORBIDDEN_CALL_NAMES
        ):
            return False, f"blocked_identifier:{node.id}"
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name):
                return False, "call_target_must_be_simple_identifier"
            if node.func.id in _FORBIDDEN_CALL_NAMES or node.func.id.startswith("__"):
                return False, f"blocked_call_target:{node.func.id}"
    return True, "ok"


def _scan_values_for_code_injection(value: Any) -> str | None:
    if isinstance(value, str):
        lowered = value.lower()
        for tok in _FORBIDDEN_SUBSTRINGS:
            if tok in lowered:
                return f"blocked_payload_token:{tok}"
        # If string looks like a Python expression call, AST-check it too
        stripped = value.strip()
        if stripped.startswith("__") or ("(" in stripped and ")" in stripped and "__" in stripped):
            ok, reason = _walk_python_expr_ast(stripped)
            if not ok:
                return reason
    elif isinstance(value, Mapping):
        for k, v in value.items():
            key_str = str(k)
            if key_str.startswith("__") or key_str in {"constructor", "prototype"}:
                return f"blocked_argument_key:{key_str}"
            err = _scan_values_for_code_injection(v)
            if err:
                return err
    elif isinstance(value, (list, tuple)):
        for item in value:
            err = _scan_values_for_code_injection(item)
            if err:
                return err
    return None


def validate_tool_call_ast(
    tool_name: str,
    arguments: str | Mapping[str, Any],
    *,
    allowed_tools: Sequence[str] | None = None,
    required_keys: Sequence[str] | None = None,
    allowed_keys: Sequence[str] | None = None,
    python_call_expr: str | None = None,
) -> ASTValidationResult:
    """ Deterministically validate tool identifier, JSON arguments, schema bounds, and Python AST safety."""
    clean_name = (tool_name or "").strip()
    if not _IDENT_RE.match(clean_name) or clean_name.startswith("__") or clean_name in _FORBIDDEN_CALL_NAMES:
        return ASTValidationResult(False, f"invalid_tool_identifier:{clean_name}", "", None, {})

    if allowed_tools is not None and clean_name not in set(allowed_tools):
        return ASTValidationResult(False, f"tool_not_in_allowlist:{clean_name}", "", None, {})

    if python_call_expr is not None:
        ok, reason = _walk_python_expr_ast(python_call_expr)
        if not ok:
            return ASTValidationResult(False, reason, "", None, {})

    if isinstance(arguments, str):
        try:
            parsed = json.loads(arguments)
        except json.JSONDecodeError as exc:
            return ASTValidationResult(False, f"malformed_json_arguments:{exc.msg}", "", None, {})
    elif isinstance(arguments, Mapping):
        parsed = dict(arguments)
    else:
        return ASTValidationResult(False, "arguments_must_be_mapping_or_json", "", None, {})

    if not isinstance(parsed, dict):
        return ASTValidationResult(False, "arguments_root_must_be_object", "", None, {})

    injection_err = _scan_values_for_code_injection(parsed)
    if injection_err:
        return ASTValidationResult(False, injection_err, "", None, {})

    if required_keys:
        missing = [k for k in required_keys if k not in parsed]
        if missing:
            return ASTValidationResult(False, f"missing_required_keys:{','.join(sorted(missing))}", "", None, {})

    if allowed_keys is not None:
        unexpected = [k for k in parsed if k not in set(allowed_keys)]
        if unexpected:
            return ASTValidationResult(False, f"undeclared_argument_keys:{','.join(sorted(unexpected))}", "", None, {})

    # Construct a canonical Python AST call representation and verify it parses cleanly via ast.parse
    kw_parts = [f"{k}={repr(parsed[k])}" for k in sorted(parsed.keys())]
    py_repr = f"{clean_name}({', '.join(kw_parts)})"
    ok_ast, ast_reason = _walk_python_expr_ast(py_repr)
    if not ok_ast:
        return ASTValidationResult(False, ast_reason, "", None, {})

    normalized = f"{clean_name}({canonical_json(parsed)})"
    return ASTValidationResult(
        valid=True,
        reason="deterministic_ast_pass",
        normalized_call=normalized,
        ast_sha256=sha256_hex(normalized),
        parsed_arguments=parsed,
    )
