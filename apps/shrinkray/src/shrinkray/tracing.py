"""Argument-level invocation tracing for shrinkray recorder runs."""

from __future__ import annotations

import inspect
import json
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from openminion.modules.tool.plugin_api import stable_invocation_hash

_lock = threading.Lock()


def _jsonable(value: Any) -> Any:
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    return repr(value)


def _hash(tool_name: str, args: dict[str, Any]) -> str:
    return stable_invocation_hash(tool=tool_name, method="default", args=args)


def _defaults_stripped(args: dict[str, Any], impl: Callable[..., Any] | None) -> dict[str, Any]:
    if impl is None:
        return dict(args)
    try:
        signature = inspect.signature(impl)
    except (TypeError, ValueError):
        return dict(args)
    stripped = dict(args)
    for name, parameter in signature.parameters.items():
        if (
            name in stripped
            and parameter.default is not inspect.Parameter.empty
            and stripped[name] == parameter.default
        ):
            stripped.pop(name)
    return stripped


class TraceWriter:
    """Append-only JSONL writer for tool invocations."""

    def __init__(self, path: str | Path, session_id: str | None = None) -> None:
        self.path = Path(path)
        self.session_id = session_id
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def record(
        self,
        *,
        tool_name: str,
        args: dict[str, Any],
        impl: Callable[..., Any] | None = None,
    ) -> str:
        args = _jsonable(dict(args))
        hashes = [_hash(tool_name, args)]
        stripped = _defaults_stripped(args, impl)
        stripped_hash = _hash(tool_name, stripped)
        if stripped_hash not in hashes:
            hashes.append(stripped_hash)
        row = {
            "invocation_id": uuid.uuid4().hex,
            "invocation_hash": hashes[0],
            "invocation_hashes": hashes,
            "tool": tool_name,
            "method": "default",
            "args": args,
            "ts": time.time(),
        }
        if self.session_id:
            row["session_id"] = self.session_id
        with _lock:
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(row, sort_keys=True) + "\n")
        return hashes[0]
