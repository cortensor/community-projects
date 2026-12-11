"""Findings log: one JSON line per OpenMinion SDK call Hallmarked makes.

Each worker process writes its own file, so no cross-process locking is
needed; within a process, writes are serialised by a lock.

Scrubbing covers every string leaf of a record (recursively) before it is
written. Masked: values of environment variables whose names end in _API_KEY,
_KEY, _TOKEN, _SECRET or _PASSWORD (values of 6+ characters; the _KEY
suffix can over-mask ordinary words, which is accepted), literal values
passed as FindingsLog(secrets=...) (any length), bearer tokens and sk- style
keys. Not covered: secrets that appear in none of those forms (for example a
key held only in a config file and not passed in), or transformed copies of a
secret (base64, URL-encoded, split across fields). A failure to write the log
never replaces the call's own result or exception; it prints a warning to
stderr.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import sys
import threading
import time
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path
from typing import Any, Iterable, Iterator

_SECRET_SUFFIXES = ("_API_KEY", "_KEY", "_TOKEN", "_SECRET", "_PASSWORD")
_PATTERNS = (
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]+"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{8,}"),
)


def scrub(text: str, secrets: Iterable[str] = ()) -> str:
    """Mask secrets in text; literal values are masked longest-first."""
    values = [v for n, v in os.environ.items()
              if n.upper().endswith(_SECRET_SUFFIXES) and len(v) >= 6]
    values += [v for v in secrets if v]
    for value in sorted(set(values), key=len, reverse=True):
        text = text.replace(value, "***")
    text = _PATTERNS[0].sub(lambda m: m.group(1) + "***", text)
    return _PATTERNS[1].sub("***", text)


def _scrub_leaves(obj: Any, secrets: tuple[str, ...],
                  _path: frozenset[int] = frozenset()) -> Any:
    if isinstance(obj, str):
        return scrub(obj, secrets)
    if isinstance(obj, (dict, list, tuple, set, frozenset)):
        if id(obj) in _path:
            return "<cycle>"
        path = _path | {id(obj)}
        if isinstance(obj, dict):
            return {(scrub(k, secrets) if isinstance(k, str) else k):
                    _scrub_leaves(v, secrets, path) for k, v in obj.items()}
        items = [_scrub_leaves(v, secrets, path) for v in obj]
        if isinstance(obj, (set, frozenset)):
            items.sort(key=str)
        return items
    return obj


def openminion_version() -> str | None:
    """Installed OpenMinion version, or None when it is not installed."""
    try:
        return metadata.version("openminion")
    except metadata.PackageNotFoundError:
        return None


_VERSION = openminion_version()


def note_workaround(record: dict[str, Any], reason: str) -> None:
    record["workaround"] = reason


class FindingsLog:
    def __init__(self, path: Path, secrets: Iterable[str] = ()) -> None:
        self.path = Path(path)
        self._secrets = tuple(secrets)
        self._lock = threading.Lock()

    @contextlib.contextmanager
    def call(self, block: str, operation: str, provider: str,
             model: str) -> Iterator[dict[str, Any]]:
        record: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "block": block, "operation": operation,
            "provider": provider, "model": model,
            "openminion_version": _VERSION,
            "outcome": "ok", "exception_type": None, "message": None,
            "duration_ms": 0, "tokens": None, "run_id": None,
            "workaround": None,
        }
        start = time.perf_counter()
        try:
            yield record
        except BaseException as exc:
            record["outcome"] = "error"
            record["exception_type"] = type(exc).__name__
            record["message"] = str(exc)
            raise
        finally:
            record["duration_ms"] = int((time.perf_counter() - start) * 1000)
            try:
                self._append(record)
            except Exception as log_exc:  # never mask the call's own outcome
                try:
                    print(f"hallmarked findings: could not write {self.path}: "
                          f"{type(log_exc).__name__}", file=sys.stderr)
                except (OSError, ValueError):
                    pass

    def _append(self, record: dict[str, Any]) -> None:
        clean = _scrub_leaves(record, self._secrets)
        line = json.dumps(clean, ensure_ascii=False,
                          default=lambda o: scrub(str(o), self._secrets))
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
                fh.flush()
