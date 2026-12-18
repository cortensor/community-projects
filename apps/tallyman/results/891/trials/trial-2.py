#!/usr/bin/env python3
"""Compact API discovery for the session-timeline probe."""
import ast
import importlib.util
import inspect
import json
import subprocess
import sys
from dataclasses import fields, is_dataclass
from pathlib import Path


def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
                                "observed": str(observed)[:300],
                                "bug_specific": bool(bug_specific),
                                "scope": scope}, ensure_ascii=False), flush=True)


def cut(s, n=110):
    return str(s).replace("\n", " ")[:n]


def cli(*args, timeout=120):
    p = subprocess.run([sys.executable, "-m", "openminion", *args],
                       capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


spec = importlib.util.find_spec("openminion")
PKG = Path(spec.origin).parent

try:
    from openminion.modules.storage.runtime import session_store as ss
    emit("d1", "store module public names", True,
         cut(",".join(n for n in dir(ss) if not n.startswith("_"))))
except Exception as exc:
    emit("d1", "store module public names", False, cut(f"EXC {exc!r}"))
    ss = None

if ss is not None:
    try:
        classes = [(n, getattr(ss, n)) for n in dir(ss)
                   if not n.startswith("_") and inspect.isclass(getattr(ss, n))]
        emit("d2", "store classes", True, cut(",".join(n for n, _ in classes)))
        ranked = sorted(classes, key=lambda kv: len([m for m in dir(kv[1]) if not m.startswith("_")]),
                        reverse=True)
        cname, cls = ranked[0]
        meths = [m for m in dir(cls) if not m.startswith("_") and callable(getattr(cls, m))]
        emit("d3", f"{cname} public methods", True, cut(",".join(meths)))
        sigs = []
        for m in meths:
            low = m.lower()
            if any(k in low for k in ("event", "session", "append", "record", "list", "read", "create", "open")):
                try:
                    sigs.append(f"{m}{inspect.signature(getattr(cls, m))}")
                except Exception:
                    sigs.append(m)
        emit("d4", f"{cname} key signatures", True, cut(" | ".join(sigs), 300))
    except Exception as exc:
        emit("d2", "store classes", False, cut(f"EXC {exc!r}"))

    try:
        recs = []
        for n, c in classes:
            if is_dataclass(c):
                recs.append(f"{n}(" + ",".join(f.name for f in fields(c)) + ")")
        emit("d5", "store dataclass fields", True, cut(" | ".join(recs), 300))
    except Exception as exc:
        emit("d5", "store dataclass fields", False, cut(f"EXC {exc!r}"))

try:
    from openminion.cli.presentation import session_timeline as st
    emit("d6", "timeline module names", True,
         cut(",".join(n for n in dir(st) if not n.startswith("_"))))
    sigs = []
    for fn in ("build_timeline", "render_timeline", "timeline_payload", "summarize"):
        f = getattr(st, fn, None)
        if f is not None:
            try:
                sigs.append(f"{fn}{inspect.signature(f)}")
            except Exception:
                sigs.append(fn)
    emit("d7", "timeline api signatures", True, cut(" | ".join(sigs), 300))
except Exception as exc:
    emit("d6", "timeline module names", False, cut(f"EXC {exc!r}"))

try:
    found = []
    for p in sorted(PKG.rglob("*.py")):
        try:
            t = p.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        if '"/timeline"' not in t and "'/timeline'" not in t:
            continue
        tree = ast.parse(t)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                seg = ast.get_source_segment(t, node) or ""
                if "/timeline" in seg:
                    found.append(f"{p.relative_to(PKG)}:{node.name}:{node.lineno}")
    emit("d8", "/timeline handler functions", True, cut(" | ".join(found), 300))
except Exception as exc:
    emit("d8", "/timeline handler functions", False, cut(f"EXC {exc!r}"))

for cid, args in [("d9", ("sessions", "list", "--json")),
                  ("d10", ("sessions", "timeline", "nosuch-abc123")),
                  ("d11", ("sessions", "timeline",)),
                  ("d12", ("sessions", "timeline", "--limit", "0", "nosuch-abc123"))]:
    try:
        rc, o, e = cli(*args)
        emit(cid, f"cli {' '.join(args)}", True, cut(f"rc={rc} OUT={o.strip()} ERR={e.strip()}", 300))
    except Exception as exc:
        emit(cid, f"cli {' '.join(args)}", False, cut(f"EXC {exc!r}"))

print("DONE", flush=True)
