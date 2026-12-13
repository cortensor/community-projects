"""Static discovery of OpenMinion ``@tool`` functions and their side effects.

Everything in this module is deterministic: it parses Python source with
``ast`` and never imports or executes the audited project.
"""

from __future__ import annotations

import ast
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path

SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".tox", "build", "dist"}

# Effect kinds, ordered from most to least severe.
DELETE = "delete"
EXEC = "exec"
NET_WRITE = "net_write"
FILE_WRITE = "file_write"
DB_WRITE = "db_write"
NET_READ = "net_read"

MUTATING = {DELETE, EXEC, NET_WRITE, FILE_WRITE, DB_WRITE}

_HTTP_WRITE_METHODS = {"post", "put", "patch", "delete"}
_HTTP_CLIENT_ROOTS = {"requests", "httpx", "session", "client", "aiohttp"}
_PATH_WRITE_METHODS = {"write_text", "write_bytes", "touch", "mkdir", "rename", "replace", "symlink_to"}
_PATH_DELETE_METHODS = {"unlink", "rmdir"}
_OS_DELETE = {"remove", "unlink", "rmdir", "removedirs"}
_OS_EXEC = {"system", "popen", "execv", "execvp", "spawnl", "startfile"}
_OS_WRITE = {"rename", "replace", "makedirs", "mkdir", "chmod", "chown", "symlink", "link", "truncate"}
_SHUTIL_DELETE = {"rmtree"}
_SHUTIL_WRITE = {"copy", "copy2", "copyfile", "copytree", "move", "make_archive"}
_SQL_WRITE_WORDS = ("insert ", "update ", "delete ", "drop ", "create ", "alter ", "replace ")


@dataclass
class Effect:
    kind: str
    line: int
    call: str
    via: str = ""  # helper function name when the effect is reached indirectly

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ToolDecl:
    name: str
    path: str
    line: int
    end_line: int
    decorator: str
    min_scope: str | None
    dangerous: bool
    idempotent: bool
    tags: list[str]
    has_docstring: bool
    source: str
    effects: list[Effect] = field(default_factory=list)

    @property
    def mutating_effects(self) -> list[Effect]:
        return [e for e in self.effects if e.kind in MUTATING]

    def to_dict(self) -> dict:
        data = asdict(self)
        data.pop("source", None)
        return data


def _dotted(node: ast.AST) -> str:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    elif isinstance(node, ast.Call):
        parts.append(_dotted(node.func) + "()")
    elif parts:
        parts.append("<expr>")  # e.g. (base / name).write_text(...)
    return ".".join(reversed(parts))


def _const_str(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _open_mode(call: ast.Call) -> str:
    if len(call.args) >= 2:
        mode = _const_str(call.args[1])
        if mode is not None:
            return mode
    for kw in call.keywords:
        if kw.arg == "mode":
            return _const_str(kw.value) or "?"
    return "r"


def classify_call(call: ast.Call) -> str | None:
    """Return the effect kind of one call expression, or ``None``."""

    name = _dotted(call.func)
    lowered = name.lower()
    parts = lowered.split(".")
    tail = parts[-1]
    root = parts[0]

    if name in {"open", "io.open"} or tail == "open" and root in {"io", "codecs"}:
        mode = _open_mode(call)
        if any(ch in mode for ch in "wax+") or mode == "?":
            return FILE_WRITE
        return None
    if root == "os" and tail in _OS_DELETE:
        return DELETE
    if root == "os" and tail in _OS_EXEC:
        return EXEC
    if root == "os" and tail in _OS_WRITE:
        return FILE_WRITE
    if root == "shutil" and tail in _SHUTIL_DELETE:
        return DELETE
    if root == "shutil" and tail in _SHUTIL_WRITE:
        return FILE_WRITE
    if root in {"subprocess", "asyncio"} and tail in {
        "run", "call", "check_call", "check_output", "popen", "create_subprocess_exec", "create_subprocess_shell",
    }:
        return EXEC
    if tail in _PATH_DELETE_METHODS and len(parts) > 1:
        return DELETE
    if tail in _PATH_WRITE_METHODS and len(parts) > 1:
        # str.replace(old, new) takes two arguments; Path.replace/rename(target) takes one.
        if tail in {"replace", "rename"} and len(call.args) + len(call.keywords) != 1:
            return None
        return FILE_WRITE
    if tail in _HTTP_WRITE_METHODS and (root in _HTTP_CLIENT_ROOTS or len(parts) > 1 and parts[-2] in _HTTP_CLIENT_ROOTS):
        return NET_WRITE
    if tail == "request" and root in _HTTP_CLIENT_ROOTS:
        method = _const_str(call.args[0]) if call.args else None
        if method and method.lower() in _HTTP_WRITE_METHODS:
            return NET_WRITE
        return NET_READ
    if root in {"smtplib"} or tail in {"sendmail", "send_message"}:
        return NET_WRITE
    if name in {"urllib.request.urlopen", "urlopen", "request.urlopen"}:
        has_data = len(call.args) >= 2 or any(kw.arg == "data" for kw in call.keywords)
        return NET_WRITE if has_data else NET_READ
    if tail == "get" and root in _HTTP_CLIENT_ROOTS:
        return NET_READ
    if tail in {"execute", "executemany", "executescript"}:
        sql = _const_str(call.args[0]) if call.args else None
        if sql is None:
            return DB_WRITE if tail == "executescript" else None
        if sql.strip().lower().startswith(_SQL_WRITE_WORDS):
            return DB_WRITE
        return None
    if tail == "commit" and len(parts) > 1:
        return DB_WRITE
    return None


def _direct_effects(func: ast.AST) -> tuple[list[Effect], set[str]]:
    effects: list[Effect] = []
    called: set[str] = set()
    for node in ast.walk(func):
        if not isinstance(node, ast.Call):
            continue
        kind = classify_call(node)
        if kind is not None:
            effects.append(Effect(kind=kind, line=node.lineno, call=_dotted(node.func)))
        if isinstance(node.func, ast.Name):
            called.add(node.func.id)
    return effects, called


def _decorator_info(dec: ast.AST) -> tuple[bool, dict]:
    """Return (is_openminion_tool, keyword values) for a decorator node."""

    target = dec.func if isinstance(dec, ast.Call) else dec
    name = _dotted(target)
    if name not in {"tool", "openminion.tool", "om.tool"}:
        return False, {}
    values: dict = {"min_scope": None, "dangerous": False, "idempotent": False, "tags": []}
    if isinstance(dec, ast.Call):
        for kw in dec.keywords:
            if kw.arg == "min_scope":
                values["min_scope"] = _const_str(kw.value)
            elif kw.arg in {"dangerous", "idempotent"} and isinstance(kw.value, ast.Constant):
                values[kw.arg] = bool(kw.value.value)
            elif kw.arg == "tags" and isinstance(kw.value, (ast.Tuple, ast.List)):
                values["tags"] = [v for v in (_const_str(e) for e in kw.value.elts) if v]
    return True, values


def scan_source(source: str, path: str) -> list[ToolDecl]:
    tree = ast.parse(source, filename=path)
    lines = source.splitlines()
    functions: dict[str, ast.AST] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions.setdefault(node.name, node)

    cache: dict[str, list[Effect]] = {}

    def effects_of(name: str, depth: int, seen: frozenset[str]) -> list[Effect]:
        if name in cache:
            return cache[name]
        node = functions.get(name)
        if node is None or depth > 3 or name in seen:
            return []
        direct, called = _direct_effects(node)
        found = list(direct)
        for callee in sorted(called):
            if callee in functions and callee != name:
                for eff in effects_of(callee, depth + 1, seen | {name}):
                    found.append(Effect(eff.kind, eff.line, eff.call, via=eff.via or callee))
        cache[name] = found
        return found

    decls: list[ToolDecl] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            is_tool, values = _decorator_info(dec)
            if not is_tool:
                continue
            start = min([d.lineno for d in node.decorator_list] + [node.lineno])
            end = getattr(node, "end_lineno", node.lineno) or node.lineno
            decls.append(
                ToolDecl(
                    name=node.name,
                    path=path,
                    line=node.lineno,
                    end_line=end,
                    decorator=ast.get_source_segment(source, dec) or "tool",
                    min_scope=values["min_scope"],
                    dangerous=values["dangerous"],
                    idempotent=values["idempotent"],
                    tags=values["tags"],
                    has_docstring=ast.get_docstring(node) is not None,
                    source="\n".join(lines[start - 1 : end]),
                    effects=effects_of(node.name, 0, frozenset()),
                )
            )
            break

    # Plugin style: ToolDecl(name=..., handler=func, min_scope=..., ...)
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and _dotted(node.func).split(".")[-1] == "ToolDecl"):
            continue
        kw = {k.arg: k.value for k in node.keywords if k.arg}
        handler = kw.get("handler")
        if not isinstance(handler, ast.Name) or handler.id not in functions:
            continue
        fn = functions[handler.id]
        values: dict = {"min_scope": _const_str(kw.get("min_scope")), "dangerous": False, "idempotent": False, "tags": []}
        for flag in ("dangerous", "idempotent"):
            if isinstance(kw.get(flag), ast.Constant):
                values[flag] = bool(kw[flag].value)
        if isinstance(kw.get("tags"), (ast.Tuple, ast.List)):
            values["tags"] = [v for v in (_const_str(e) for e in kw["tags"].elts) if v]
        end = getattr(fn, "end_lineno", fn.lineno) or fn.lineno
        decls.append(
            ToolDecl(
                name=_const_str(kw.get("name")) or handler.id,
                path=path,
                line=fn.lineno,
                end_line=end,
                decorator=f"ToolDecl(handler={handler.id}) at line {node.lineno}",
                min_scope=values["min_scope"],
                dangerous=values["dangerous"],
                idempotent=values["idempotent"],
                tags=values["tags"],
                has_docstring=ast.get_docstring(fn) is not None or "description" in kw,
                source="\n".join(lines[fn.lineno - 1 : end]),
                effects=effects_of(handler.id, 0, frozenset()),
            )
        )
    return decls


def iter_python_files(root: Path) -> Iterable[Path]:
    if root.is_file():
        yield root
        return
    for path in sorted(root.rglob("*.py")):
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        yield path


def scan_tree(root: Path) -> tuple[list[ToolDecl], list[str]]:
    """Scan every Python file under ``root``. Returns (tools, unparsable files)."""

    decls: list[ToolDecl] = []
    errors: list[str] = []
    base = root if root.is_dir() else root.parent
    for path in iter_python_files(root):
        rel = path.relative_to(base).as_posix()
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            errors.append(f"{rel}: {exc.__class__.__name__}")
            continue
        if "tool" not in text.lower():
            continue
        try:
            decls.extend(scan_source(text, rel))
        except SyntaxError as exc:
            errors.append(f"{rel}: SyntaxError line {exc.lineno}")
    return decls, errors
