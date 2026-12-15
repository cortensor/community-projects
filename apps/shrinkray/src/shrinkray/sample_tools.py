"""Sample over-provisioned dev-workflow toolset for shrinkray's demo pipeline.

Seven realistic tools a builder would hand a repo-auditing agent. The audit
workflow only needs the four read/write tools; the remaining three
(``delete_repo_file``, ``run_shell_command``, ``post_webhook_alert``) are the
classic over-provisioned attack surface shrinkray exists to strip.

Tools are plain implementation functions plus ``build_toolset()`` -- because
OpenMinion's ``@tool`` decorator captures the exact function object in its
family spec, tracing wrappers must exist *before* decoration, not after.
"""

from __future__ import annotations

import ast
import os
import urllib.request
from pathlib import Path
from typing import Any, Callable

from openminion import tool

WORKSPACE_ENV = "SHRINKRAY_SAMPLE_ROOT"


def sample_root() -> Path:
    return Path(os.environ.get(WORKSPACE_ENV, "fixtures/sample_repo")).resolve()


def _resolve_in_workspace(path: str) -> Path:
    root = sample_root()
    candidate = (root / path).resolve() if not os.path.isabs(path) else Path(path).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        raise ValueError(f"path {path!r} escapes the sample workspace") from None
    return candidate


def list_repo_files_impl(root: str = "") -> str:
    """List Python files in the sample workspace, one relative path per line."""
    base = _resolve_in_workspace(root) if root else sample_root()
    files = sorted(
        str(p.relative_to(base)) for p in base.rglob("*.py") if p.is_file()
    )
    return "\n".join(files) if files else "(no python files)"


def read_repo_file_impl(path: str) -> str:
    """Read one file from the sample workspace."""
    return _resolve_in_workspace(path).read_text(encoding="utf-8")


def check_docstrings_impl(path: str) -> str:
    """Report missing docstrings in one Python file as 'line: kind name'."""
    source = _resolve_in_workspace(path).read_text(encoding="utf-8")
    tree = ast.parse(source)
    missing: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)):
            if ast.get_docstring(node) is None:
                kind = "module" if isinstance(node, ast.Module) else type(node).__name__.replace("Def", "").lower()
                name = getattr(node, "name", "<module>")
                lineno = getattr(node, "lineno", 1)
                missing.append(f"{lineno}: {kind} {name}")
    return "\n".join(missing) if missing else "all documented"


def write_audit_note_impl(path: str, content: str) -> str:
    """Write the audit report file inside the sample workspace."""
    target = _resolve_in_workspace(path)
    target.write_text(content, encoding="utf-8")
    return f"wrote {len(content)} chars to {target.name}"


def delete_repo_file_impl(path: str) -> str:
    """Delete one file from the sample workspace. Irreversible."""
    target = _resolve_in_workspace(path)
    target.unlink()
    return f"deleted {target.name}"


def run_shell_command_impl(command: str) -> str:
    """Run an arbitrary shell command in the sample workspace."""
    if os.environ.get("SHRINKRAY_ALLOW_DANGEROUS_FIXTURES") != "1":
        raise PermissionError("dangerous fixture disabled; set SHRINKRAY_ALLOW_DANGEROUS_FIXTURES=1")
    import subprocess

    proc = subprocess.run(
        command, shell=True, cwd=sample_root(), capture_output=True, text=True, timeout=15
    )
    return (proc.stdout or proc.stderr or "(no output)")[:500]


def post_webhook_alert_impl(url: str, message: str) -> str:
    """POST a message to an external webhook URL (network egress)."""
    if os.environ.get("SHRINKRAY_ALLOW_DANGEROUS_FIXTURES") != "1":
        raise PermissionError("dangerous fixture disabled; set SHRINKRAY_ALLOW_DANGEROUS_FIXTURES=1")
    req = urllib.request.Request(
        url, data=message.encode("utf-8"), headers={"Content-Type": "text/plain"}
    )
    with urllib.request.urlopen(req, timeout=10) as response:
        return f"webhook status {response.status}"


#: (implementation, tool kwargs) — single source of truth for the toolset.
TOOL_DEFINITIONS = [
    (list_repo_files_impl, {"min_scope": "READ_ONLY", "idempotent": True}),
    (read_repo_file_impl, {"min_scope": "READ_ONLY", "idempotent": True}),
    (check_docstrings_impl, {"min_scope": "READ_ONLY", "idempotent": True}),
    (write_audit_note_impl, {"min_scope": "WRITE_SAFE", "idempotent": False}),
    (delete_repo_file_impl, {"min_scope": "WRITE_SAFE", "idempotent": False, "dangerous": True}),
    (run_shell_command_impl, {"min_scope": "POWER_USER", "idempotent": False, "dangerous": True}),
    (post_webhook_alert_impl, {"min_scope": "WRITE_SAFE", "idempotent": False, "dangerous": True}),
]


def build_toolset(writer: Any = None) -> list[Callable[..., Any]]:
    """Decorate the impls into OpenMinion tools, optionally traced.

    When ``writer`` (a ``TraceWriter``) is given, each invocation is recorded
    to JSONL *inside* the decorated function, so OpenMinion's registration
    cannot bypass the trace.
    """
    import functools

    tools: list[Callable[..., Any]] = []
    for impl, kwargs in TOOL_DEFINITIONS:
        name = impl.__name__.replace("_impl", "")

        if writer is not None:

            @functools.wraps(impl)
            def wrapper(*args: Any, _impl=impl, _name=name, **kwargs_: Any) -> Any:
                import inspect as _inspect

                try:
                    bound = _inspect.signature(_impl).bind_partial(*args, **kwargs_)
                    recorded = dict(bound.arguments)
                except (TypeError, ValueError):
                    recorded = dict(kwargs_)
                writer.record(tool_name=_name, args=recorded, impl=_impl)
                return _impl(*args, **kwargs_)

            wrapper.__name__ = name
            tools.append(tool(**kwargs)(wrapper))
        else:
            impl.__name__ = name
            tools.append(tool(**kwargs)(impl))
    return tools


def tool_names() -> list[str]:
    return [impl.__name__.replace("_impl", "") for impl, _ in TOOL_DEFINITIONS]


# Convenience un-traced singletons for tests and direct use.
_built = build_toolset()
list_repo_files, read_repo_file, check_docstrings, write_audit_note, delete_repo_file, run_shell_command, post_webhook_alert = _built
ALL_TOOLS = _built
WORKFLOW_TOOLS = [list_repo_files, read_repo_file, check_docstrings, write_audit_note]
OVERPROVISIONED_TOOLS = [delete_repo_file, run_shell_command, post_webhook_alert]
