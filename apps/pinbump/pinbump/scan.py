"""Deterministic project scan: pinned version and OpenMinion usage sites.

Nothing in this module calls a model. The agent only ever sees facts that this
scan (or the changelog parser) produced, so every claim in the final report can
be traced back to a file and line.
"""

from __future__ import annotations

import ast
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

PACKAGE = "openminion"
SKIP_FILES = {"UPGRADE_REPORT.md"}  # PinBump's own output must not feed the next scan
SCRIPT_NAMES = {"Makefile", "Dockerfile", "Justfile", "justfile", "Procfile"}
SKIP_DIRS = {".pinbump-cache", ".git", ".venv", "venv", "node_modules", "__pycache__", ".om", ".openminion", "build", "dist", ".tox"}
TEXT_SUFFIXES = {".py", ".sh", ".md", ".toml", ".yml", ".yaml", ".json", ".txt", ".cfg", ".ini"}
_PIN = re.compile(rf"(?<![\w\-]){PACKAGE}\s*(?:\[[^\]]*\])?\s*(==|>=|~=)\s*([0-9][0-9A-Za-z.\-+]*)")
_CLI = re.compile(rf"\b{PACKAGE}[ \t]+([a-z][a-z\-]+)(?:[ \t]+([a-z][a-z\-]+))?")


@dataclass(frozen=True)
class Pin:
    version: str
    path: str
    line: int
    operator: str = "=="  # ">=" and "~=" are floors: the version the project was last known to work with


@dataclass(frozen=True)
class Usage:
    symbol: str  # e.g. "Agent", "openminion.api.APIRuntime", "cli:setup"
    path: str
    line: int
    text: str


@dataclass
class ProjectScan:
    root: Path
    pins: list[Pin] = field(default_factory=list)
    usages: list[Usage] = field(default_factory=list)

    @property
    def pinned_version(self) -> str | None:
        return self.pins[0].version if self.pins else None

    def symbols(self) -> set[str]:
        """Every distinct name a changelog entry could mention.

        Only the leaf of a dotted import is kept (``build_sandbox_adapter``, not
        ``modules`` or ``runtime``), because package path segments appear in
        almost every changelog entry and drown the real matches.
        """

        names: set[str] = set()
        for usage in self.usages:
            if usage.symbol.startswith("cli:"):
                names.update(usage.symbol[4:].split())
            else:
                names.add(usage.symbol.rsplit(".", 1)[-1])
        names.discard(PACKAGE)
        return names


def _iter_files(root: Path):
    for path in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        if path.name in SKIP_FILES:
            continue
        if path.is_file() and (path.suffix in TEXT_SUFFIXES or path.name in SCRIPT_NAMES or path.name.startswith("requirements")):
            yield path


def find_pins(root: Path) -> list[Pin]:
    pins: list[Pin] = []
    for path in _iter_files(root):
        if path.name == "uv.lock":
            continue  # handled below; lockfile format is not "pkg==ver"
        if not (path.name == "pyproject.toml" or path.name.startswith("requirements") or path.suffix == ".txt"):
            continue
        for lineno, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
            match = _PIN.search(line)
            if match:
                pins.append(Pin(match.group(2), str(path.relative_to(root)), lineno, match.group(1)))
    lock = root / "uv.lock"
    if lock.exists() and not pins:
        data = tomllib.loads(lock.read_text())
        for pkg in data.get("package", []):
            if pkg.get("name") == PACKAGE:
                pins.append(Pin(pkg["version"], "uv.lock", 0))
    pins.sort(key=lambda p: p.operator != "==")  # exact pins win over floors
    return pins


class _ImportVisitor(ast.NodeVisitor):
    def __init__(self, rel: str, lines: list[str]):
        self.rel = rel
        self.lines = lines
        self.aliases: dict[str, str] = {}  # local name -> dotted openminion path
        self.usages: list[Usage] = []

    def _add(self, symbol: str, node: ast.AST) -> None:
        line = getattr(node, "lineno", 0)
        text = self.lines[line - 1].strip() if 0 < line <= len(self.lines) else ""
        self.usages.append(Usage(symbol, self.rel, line, text[:160]))

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.name == PACKAGE or alias.name.startswith(PACKAGE + "."):
                self.aliases[alias.asname or alias.name.split(".")[0]] = alias.name if alias.asname else PACKAGE
                self._add(alias.name, node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = node.module or ""
        if module == PACKAGE or module.startswith(PACKAGE + "."):
            for alias in node.names:
                dotted = f"{module}.{alias.name}"
                self.aliases[alias.asname or alias.name] = dotted
                self._add(dotted, node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        chain: list[str] = []
        cur: ast.AST = node
        while isinstance(cur, ast.Attribute):
            chain.append(cur.attr)
            cur = cur.value
        if isinstance(cur, ast.Name) and cur.id in self.aliases:
            self._add(".".join([self.aliases[cur.id], *reversed(chain)]), node)
            return  # do not descend: inner attributes are part of this chain
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        # keyword arguments passed to OpenMinion callables (e.g. Agent(forced_tools=...))
        func = node.func
        name = func.id if isinstance(func, ast.Name) else None
        if name and name in self.aliases:
            self._add(self.aliases[name], node)  # the call site itself, even with only positional args
            for kw in node.keywords:
                if kw.arg:
                    self._add(f"{self.aliases[name]}.{kw.arg}", node)
        self.generic_visit(node)


def find_usages(root: Path) -> list[Usage]:
    usages: list[Usage] = []
    for path in _iter_files(root):
        rel = str(path.relative_to(root))
        text = path.read_text(errors="replace")
        lines = text.splitlines()
        if path.suffix == ".py":
            try:
                tree = ast.parse(text)
            except SyntaxError:
                continue
            visitor = _ImportVisitor(rel, lines)
            visitor.visit(tree)
            usages.extend(visitor.usages)
        if path.suffix in {".py", ".sh", ".md", ".toml", ".yml", ".yaml", ".txt"} or path.name in SCRIPT_NAMES:
            for lineno, line in enumerate(lines, 1):
                for match in _CLI.finditer(line):
                    if path.suffix == ".py" and "import" in line:
                        continue
                    words = " ".join(w for w in match.groups() if w)
                    if words.split()[0] in _CLI_COMMANDS:
                        usages.append(Usage(f"cli:{words}", rel, lineno, line.strip()[:160]))
    return usages


# Top-level `openminion` CLI commands (0.1.x). Used to avoid treating prose such as
# "openminion runtime" as a command invocation.
_CLI_COMMANDS = {
    "config", "api", "acp", "autonomy", "browser", "data", "daemon", "service", "run", "schedule",
    "room", "channel", "sessions", "session", "sidecar", "tools", "toolctl", "time", "gateway", "agent",
    "agent-check", "message", "plugins", "doctor", "status", "tasks", "replay", "checkpoint", "rewind",
    "branch", "export", "setup", "storage", "verify", "version", "scaffold", "cron", "debug", "skill",
    "identity", "memory", "graph", "project-learning", "mcp",
}


def scan_project(root: str | Path) -> ProjectScan:
    root = Path(root).resolve()
    return ProjectScan(root=root, pins=find_pins(root), usages=find_usages(root))
