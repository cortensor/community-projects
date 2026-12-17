"""Where the starter keeps its state.

Everything lives under `.starter/` in the project folder, so the starter never
touches your global `~/.openminion` and a fresh clone always starts clean.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _find_project_root(start: Path) -> Path:
    for candidate in (start, *start.parents):
        pyproject = candidate / "pyproject.toml"
        if pyproject.is_file() and 'name = "cortensor-starter"' in pyproject.read_text(
            encoding="utf-8", errors="replace"
        ):
            return candidate
    return start


@dataclass(frozen=True)
class StarterPaths:
    root: Path

    @property
    def state(self) -> Path:
        return self.root / ".starter"

    @property
    def openminion_home(self) -> Path:
        return self.state / "home"

    @property
    def config(self) -> Path:
        return self.openminion_home / ".openminion" / "agents.json"

    @property
    def receipts(self) -> Path:
        return self.state / "receipts.jsonl"

    @property
    def drafts(self) -> Path:
        return self.root / "reports" / "drafts"

    @property
    def data(self) -> Path:
        return Path(__file__).resolve().parent / "data"


def project_paths() -> StarterPaths:
    """Resolve the project root from STARTER_ROOT or the current folder."""
    override = os.environ.get("STARTER_ROOT", "").strip()
    start = Path(override).expanduser().resolve() if override else Path.cwd().resolve()
    return StarterPaths(root=_find_project_root(start))


def use_project_home(paths: StarterPaths) -> None:
    """Point OpenMinion at the project-local home. Call before importing openminion."""
    paths.openminion_home.mkdir(parents=True, exist_ok=True)
    os.environ["OPENMINION_HOME"] = str(paths.openminion_home)
    os.environ.pop("OPENMINION_DATA_ROOT", None)
    os.environ.pop("OPENMINION_CONFIG_PATH", None)
