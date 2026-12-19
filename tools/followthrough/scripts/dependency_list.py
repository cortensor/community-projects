"""Write docs/DEPENDENCIES.md: every Python package the agent installs, with the licence its own metadata states.

The package list and versions come from uv.lock (run-time packages only, pytest and its helpers left out). The
licence is read from the installed package, so run it after `uv sync`:

    uv run python scripts/dependency_list.py
"""

import tomllib
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "DEPENDENCIES.md"
PROJECT = "followthrough"
HEAD = """# Python dependencies

{count} packages are locked for run time: `openminion`, which is the only direct dependency, and what it needs.
Generated from `uv.lock` and each installed package's own metadata by `uv run python scripts/dependency_list.py`.
Services, container images and fonts are listed in the README under
[External dependencies](../README.md#external-dependencies).

| Package | Version | Licence in the package metadata |
|---|---|---|
"""


def runtime_packages(lock: dict) -> dict[str, str]:
    """Name and version of every package reachable from the project's run-time dependencies, extras included."""
    packages = {p["name"]: p for p in lock["package"]}
    seen: set[tuple[str, str | None]] = set()
    queue: list[tuple[str, str | None]] = [(PROJECT, None)]
    while queue:
        name, extra = queue.pop()
        if (name, extra) in seen:
            continue
        seen.add((name, extra))
        package = packages[name]
        wanted = package.get("optional-dependencies", {}).get(extra, []) if extra else package.get("dependencies", [])
        for dep in wanted:
            queue += [(dep["name"], None), *((dep["name"], e) for e in dep.get("extra", []))]
    return {name: packages[name]["version"] for name in sorted({n for n, _ in seen} - {PROJECT})}


def licence(name: str) -> str:
    try:
        info = metadata.metadata(name)
    except metadata.PackageNotFoundError:
        return "not read: the lock file installs it on another platform only"
    classifiers = [c.split("::")[-1].strip() for c in info.get_all("Classifier") or [] if c.startswith("License")]
    return info.get("License-Expression") or "; ".join(classifiers) or info.get("License") or "not stated"


def render(packages: dict[str, str]) -> str:
    rows = "".join(f"| `{name}` | {version} | {licence(name)} |\n" for name, version in packages.items())
    return HEAD.format(count=len(packages)) + rows


if __name__ == "__main__":
    found = runtime_packages(tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8")))
    DOC.write_text(render(found), encoding="utf-8")
    print(f"{DOC.relative_to(ROOT)}: {len(found)} packages")
