"""Pure AST inspection of Python module public exports and signatures."""

from __future__ import annotations

import ast
from pydantic import BaseModel, Field


class PythonModuleExports(BaseModel):
    """Extracted top-level symbols, __all__ exports, and function parameters."""

    all_exports: set[str] = Field(default_factory=set)
    lazy_exports: set[str] = Field(default_factory=set)
    definitions: set[str] = Field(default_factory=set)
    call_signatures: dict[str, list[str]] = Field(default_factory=dict)

    def has_symbol(self, symbol: str) -> bool:
        """Return True if symbol exists in declared exports or top-level definitions."""
        if self.all_exports:
            return symbol in self.all_exports or symbol in self.lazy_exports
        return symbol in self.lazy_exports or symbol in self.definitions


def _extract_string_set(node: ast.AST) -> set[str]:
    values: set[str] = set()
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        for elt in node.elts:
            if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                values.add(elt.value)
    return values


def _extract_dict_keys(node: ast.AST) -> set[str]:
    if not isinstance(node, ast.Dict):
        return set()
    keys: set[str] = set()
    for key in node.keys:
        if isinstance(key, ast.Constant) and isinstance(key.value, str):
            keys.add(key.value)
    return keys


def inspect_python_source(source_text: str) -> PythonModuleExports:
    """Parse Python source via AST without executing any module code."""
    tree = ast.parse(source_text)
    exports = PythonModuleExports()

    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            exports.definitions.add(stmt.name)
            params = [a.arg for a in stmt.args.posonlyargs + stmt.args.args + stmt.args.kwonlyargs]
            exports.call_signatures[stmt.name] = params
            continue

        if isinstance(stmt, ast.ClassDef):
            exports.definitions.add(stmt.name)
            continue

        if isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if isinstance(target, ast.Name) and target.id == "__all__":
                    exports.all_exports.update(_extract_string_set(stmt.value))
                elif isinstance(target, ast.Name) and target.id == "_LAZY_EXPORTS":
                    exports.lazy_exports.update(_extract_dict_keys(stmt.value))
            continue

        if isinstance(stmt, ast.ImportFrom):
            for alias in stmt.names:
                exported_name = alias.asname or alias.name
                if exported_name != "*":
                    exports.definitions.add(exported_name)

    return exports
