"""A per-run copy of a task. The agent only ever edits this copy, never the task itself."""
from __future__ import annotations

import difflib
import json
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

ALLOWED_SUFFIXES = {".v", ".sv", ".vh", ".md"}


class WorkspaceError(ValueError):
    pass


@dataclass
class Workspace:
    task_dir: Path
    root: Path
    task: dict
    patches: list[dict] = field(default_factory=list)

    @classmethod
    def create(cls, task_dir: Path, runs_dir: Path) -> "Workspace":
        task_dir = Path(task_dir).resolve()
        if not (task_dir / "task.json").is_file():
            raise WorkspaceError(f"{task_dir} has no task.json")
        stamp = time.strftime("%Y%m%d-%H%M%S")
        root = Path(runs_dir).resolve() / f"{task_dir.name}-{stamp}-{time.perf_counter_ns() % 100000:05d}"
        work = root / "work"
        shutil.copytree(task_dir, work, ignore=shutil.ignore_patterns("task.json", "*.out"))
        task = json.loads((task_dir / "task.json").read_text())
        return cls(task_dir=task_dir, root=root, task=task)

    @property
    def work(self) -> Path:
        return self.root / "work"

    @property
    def name(self) -> str:
        return self.task_dir.name

    def resolve(self, rel: str) -> Path:
        rel = (rel or "").strip().lstrip("/\\")
        p = (self.work / rel).resolve()
        if self.work.resolve() not in p.parents:
            raise WorkspaceError(f"path {rel!r} is outside the workspace")
        if p.suffix not in ALLOWED_SUFFIXES:
            raise WorkspaceError(f"only {sorted(ALLOWED_SUFFIXES)} files can be read or patched")
        if not p.is_file():
            raise WorkspaceError(f"no such file: {rel}")
        return p

    def numbered(self, rel: str) -> str:
        text = self.resolve(rel).read_text()
        return "\n".join(f"{i:4d}| {line}" for i, line in enumerate(text.splitlines(), 1))

    def apply_replace(self, rel: str, old: str, new: str) -> str:
        """Replace exactly one occurrence of `old` with `new`. Returns a unified diff."""
        if rel.strip().lower().startswith("tb") or Path(rel).name.startswith("tb"):
            raise WorkspaceError("the testbench is the reference and must not be edited")
        p = self.resolve(rel)
        text = p.read_text()
        n = text.count(old) if old else 0
        if n != 1:
            raise WorkspaceError(f"`old` must match exactly once in {rel}, it matched {n} times")
        updated = text.replace(old, new, 1)
        diff = "".join(difflib.unified_diff(text.splitlines(True), updated.splitlines(True),
                                            fromfile=f"a/{rel}", tofile=f"b/{rel}"))
        p.write_text(updated)
        self.patches.append({"file": rel, "old": old, "new": new, "diff": diff})
        return diff

    def combined_diff(self) -> str:
        """Diff of every file versus the original task."""
        out = []
        for p in sorted(self.work.rglob("*")):
            if p.suffix not in ALLOWED_SUFFIXES or not p.is_file():
                continue
            rel = p.relative_to(self.work).as_posix()
            orig = self.task_dir / rel
            a = orig.read_text().splitlines(True) if orig.is_file() else []
            b = p.read_text().splitlines(True)
            out.append("".join(difflib.unified_diff(a, b, fromfile=f"a/{rel}", tofile=f"b/{rel}")))
        return "".join(out)
