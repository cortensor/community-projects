"""Look inside one installed release without running model-written code.

A fixed script runs in the release's own environment and answers one of four
questions about the package: search its source, read a file, describe an
object, or print a command's help.
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from .runner import isolated_env

KINDS = ("search", "file", "object", "help")
MAX_OUTPUT = 2500

SCRIPT = r"""
import importlib, importlib.metadata, inspect, re, subprocess, sys
package, what, query = sys.argv[1:4]


def files():
    for f in importlib.metadata.distribution(package).files or []:
        if f.suffix == ".py" and ".." not in f.parts:
            yield f


def tops():
    names = set()
    for f in importlib.metadata.distribution(package).files or []:
        head = f.parts[0] if f.parts else ""
        if head.endswith((".dist-info", ".data")) or head in ("..", "__pycache__"):
            continue
        name = head[:-3] if head.endswith(".py") else head
        if name.isidentifier() and (head.endswith(".py") or len(f.parts) > 1):
            names.add(name)
    return names


def own(name):
    if name.split(".")[0] in tops():
        return True
    print(f"only the package's own modules: {', '.join(sorted(tops())) or '(none found)'}")
    return False


def search():
    hits = 0
    for f in files():
        try:
            lines = f.locate().read_text(encoding="utf-8").splitlines()
        except (OSError, ValueError):
            continue
        for n, line in enumerate(lines, 1):
            if query.lower() in line.lower():
                print(f"{f.as_posix()}:{n}: {line.strip()[:140]}")
                hits += 1
                if hits >= 25:
                    return print("(more matches not shown)")
    if not hits:
        print("no match")


def file():
    m = re.fullmatch(r"(.+?)(?::(\d+))?", query)
    start = int(m[2] or 1)
    for f in files():
        if f.as_posix() == m[1].replace("\\", "/"):
            lines = f.locate().read_text(encoding="utf-8").splitlines()
            for n, line in enumerate(lines[start - 1 : start + 59], start):
                print(f"{n}: {line}")
            return
    print("no such .py file in the package")


def signature(obj):
    try:
        return str(inspect.signature(obj))
    except (TypeError, ValueError):
        return ""


def object_():
    if not own(query):
        return
    parts = query.split(".")
    for i in range(len(parts), 0, -1):
        try:
            obj = importlib.import_module(".".join(parts[:i]))
            break
        except ModuleNotFoundError:
            continue
    else:
        return print("can't import", parts[0])
    for name in parts[i:]:
        obj = getattr(obj, name)
    print(query + signature(obj))
    print((inspect.getdoc(obj) or "(no docstring)")[:600])
    if inspect.isclass(obj) or inspect.ismodule(obj):
        for name in dir(obj):
            if not name.startswith("_"):
                print(" ", name + signature(getattr(obj, name, None)))


def help_():
    words = query.split()
    if words[-1:] == ["--help"]:
        words.pop()
    if not words or not all(re.fullmatch(r"[A-Za-z][\w.-]*", w) for w in words):
        return print("use: <module> [subcommand ...]")
    if not own(words[0]):
        return
    p = subprocess.run(
        [sys.executable, "-m", *words, "--help"], capture_output=True, text=True, timeout=60
    )
    print(p.stdout or p.stderr)


{"search": search, "file": file, "object": object_, "help": help_}[what]()
"""


def inspect_release(python: Path, package: str, what: str, query: str, timeout: float = 90) -> str:
    with tempfile.TemporaryDirectory(prefix="firstbad-", ignore_cleanup_errors=True) as work:
        script = Path(work) / "inspect_release.py"
        script.write_text(SCRIPT, encoding="utf-8")
        env = {**isolated_env(Path(work)), "PYTHONIOENCODING": "utf-8"}
        try:
            proc = subprocess.run(
                [str(python), "-I", str(script), package, what, query],
                cwd=work,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return f"timed out after {timeout:.0f}s"
    text = proc.stdout.strip()
    if proc.returncode != 0:
        text = (text + "\n" + "\n".join(proc.stderr.strip().splitlines()[-3:])).strip()
    return text if len(text) <= MAX_OUTPUT else text[:MAX_OUTPUT] + "\n(cut)"
