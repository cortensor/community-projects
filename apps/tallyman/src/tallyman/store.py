"""On-disk layout: results/<issue>/{thread,case,verdict,diagnostics}.json, probe.py, prev.log, fix.log."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from .models import IssueCase, Thread, Verdict

M = TypeVar("M", bound=BaseModel)


def results_root() -> Path:
    return Path(os.environ.get("TALLYMAN_RESULTS", "results")).resolve()


def results_dir(n: int) -> Path:
    d = results_root() / str(n)
    d.mkdir(parents=True, exist_ok=True)
    return d


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def write_json(path: Path, data: BaseModel | dict | list) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = data.model_dump(mode="json", by_alias=True) if isinstance(data, BaseModel) else data
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return path


def read_model(path: Path, model: type[M]) -> M | None:
    if not path.exists():
        return None
    return model.model_validate_json(path.read_text(encoding="utf-8"))


def read_case(n: int) -> IssueCase | None:
    return read_model(results_root() / str(n) / "case.json", IssueCase)


def read_thread(n: int) -> Thread | None:
    return read_model(results_root() / str(n) / "thread.json", Thread)


def read_verdict(n: int) -> Verdict | None:
    return read_model(results_root() / str(n) / "verdict.json", Verdict)


def read_probe(n: int) -> str | None:
    p = results_root() / str(n) / "probe.py"
    return p.read_text(encoding="utf-8") if p.exists() else None


def all_verdicts() -> list[Verdict]:
    root = results_root()
    if not root.exists():
        return []
    out = []
    for d in sorted(root.iterdir(), key=lambda p: int(p.name) if p.name.isdigit() else 0):
        if d.is_dir() and d.name.isdigit():
            v = read_verdict(int(d.name))
            if v:
                out.append(v)
    return out
