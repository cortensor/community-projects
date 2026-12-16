#!/usr/bin/env python3
"""Targeted API discovery for the session-timeline probe (issue #891)."""
import ast
import importlib.util
import inspect
import json
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path


def emit(cid, claim, ok, observed):
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
                                 "observed": str(observed)[:300],
                                 "bug_specific": False, "scope": "here"}), flush=True)


def gate():
    p = subprocess.run([sys.executable, "-m", "openminion", "sessions", "timeline", "--help"],
                       capture_output=True, text=True, timeout=120)
    if p.returncode != 0:
        raise AssertionError("x")


def c(s, n=260):
    return re.sub(r"\s+", " ", str(s)).strip()[:n]


spec = importlib.util.find_spec("openminion")
PKG = Path(spec.origin).parent

# D1 - store class + method signatures
try:
    gate()
    from openminion.modules.storage.runtime import session_store as ss
    cls = None
    for n in dir(ss):
        o = getattr(ss, n)
        if inspect.isclass(o) and hasattr(o, "append_event"):
            cls = o
            break
    init = str(inspect.signature(cls.__init__))
    sigs = []
    for m in sorted(dir(cls)):
        if m.startswith("_"):
            continue
        low = m.lower()
        if any(k in low for k in ("event", "session", "create", "append", "list", "open", "ensure", "start")):
            try:
                sigs.append(f"{m}{inspect.signature(getattr(cls, m))}")
            except Exception:
                sigs.append(m)
    emit("D1", "discovery: session store class and event/session method signatures", True,
         c(f"{cls.__name__}{init} :: {' | '.join(sigs)}"))
except Exception as e:
    emit("D1", "discovery: session store class and event/session method signatures", False,
         f"{type(e).__name__}: {e}")

# D2 - sqlite schema
try:
    gate()
    subprocess.run([sys.executable, "-m", "openminion", "sessions", "list", "--json"],
                   capture_output=True, text=True, timeout=120)
    roots = [os.environ.get("OPENMINION_DATA_ROOT"), os.environ.get("OPENMINION_HOME"),
             os.getcwd(), os.path.expanduser("~")]
    files = []
    for r in roots:
        if r and Path(r).exists():
            for p in Path(r).rglob("*"):
                if p.is_file() and p.suffix.lower() in (".db", ".sqlite", ".sqlite3"):
                    files.append(p)
    out = []
    for p in sorted(set(files))[:3]:
        try:
            con = sqlite3.connect(p)
            tabs = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            out.append(f"{p.name}:{tabs}")
            for t in tabs:
                if "event" in t.lower() or "session" in t.lower():
                    cols = [(r[1], r[2], r[3]) for r in con.execute(f"PRAGMA table_info({t})")]
                    out.append(f"{t}=" + ",".join(f"{n}:{ty}{'!' if nf else ''}" for n, ty, nf in cols))
            con.close()
        except Exception as e:
            out.append(f"{p.name}:ERR {e!r}")
    emit("D2", "discovery: sqlite files, tables and columns for session events", True,
         c(" ; ".join(out)))
except Exception as e:
    emit("D2", "discovery: sqlite files, tables and columns for session events", False,
         f"{type(e).__name__}: {e}")

# D3 - presentation API signatures + store call
try:
    gate()
    from openminion.cli.presentation import session_timeline as st
    sigs = []
    for fn in ("build_timeline", "render_timeline", "timeline_payload"):
        f = getattr(st, fn, None)
        if f is not None:
            try:
                sigs.append(f"{fn}{inspect.signature(f)}")
            except Exception:
                sigs.append(fn)
    src = Path(st.__file__).read_text(encoding="utf-8", errors="replace")
    calls = re.findall(r"[\w\.]{0,30}\.[a-z_]*events?[a-z_]*\([^)\n]{0,70}", src)
    emit("D3", "discovery: timeline presentation API signatures and store read call", True,
         c(" | ".join(sigs) + " || " + " ; ".join(calls[:3])))
except Exception as e:
    emit("D3", "discovery: timeline presentation API signatures and store read call", False,
         f"{type(e).__name__}: {e}")

# D4 - event vocabulary + constants
try:
    gate()
    from openminion.cli.presentation import session_timeline as st
    src = Path(st.__file__).read_text(encoding="utf-8", errors="replace")
    vocab = sorted(set(re.findall(r'"([a-z][a-z_]{0,20}\.[a-z][a-z_.]{0,30})"', src)))
    consts = [l.strip() for l in src.splitlines() if "Final" in l or l.strip().startswith("_")]
    emit("D4", "discovery: event type vocabulary and constants in the installed timeline module", True,
         c("VOC=" + ",".join(vocab) + " || CONST=" + " ; ".join(consts[:10])))
except Exception as e:
    emit("D4", "discovery: event type vocabulary and constants in the installed timeline module", False,
         f"{type(e).__name__}: {e}")

# D5 - slash handler + top level commands
try:
    gate()
    hits = []
    for p in sorted(PKG.rglob("*.py")):
        try:
            t = p.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        if '"/timeline"' in t or "'/timeline'" in t:
            tree = ast.parse(t)
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    seg = ast.get_source_segment(t, node) or ""
                    if "/timeline" in seg:
                        hits.append(f"{p.relative_to(PKG)}:{node.name}")
    p = subprocess.run([sys.executable, "-m", "openminion", "--help"], capture_output=True,
                       text=True, timeout=120)
    m = re.search(r"\{([^}]*)\}", p.stdout)
    emit("D5", "discovery: /timeline handler location and top-level CLI commands", True,
         c("slash=" + ";".join(hits[:3]) + " || cmds=" + (m.group(1) if m else "?")))
except Exception as e:
    emit("D5", "discovery: /timeline handler location and top-level CLI commands", False,
         f"{type(e).__name__}: {e}")

print("DONE", flush=True)
