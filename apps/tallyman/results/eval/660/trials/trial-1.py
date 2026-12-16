#!/usr/bin/env python3
"""Reconnaissance: inventory the published openminion API for issue #660."""
import inspect
import json
import pathlib
import re
import traceback

def emit(cid, claim, ok, obs, bug_specific=False, scope="here"):
    obs = str(obs)
    if len(obs) > 300:
        obs = obs[:300]
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": bool(ok), "observed": obs,
        "bug_specific": bool(bug_specific), "scope": scope}), flush=True)

def run(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        ok, obs = fn()
        emit(cid, claim, ok, obs, bug_specific, scope)
    except Exception:
        emit(cid, claim, False, "EXC " + traceback.format_exc()[-290:], bug_specific, scope)

def dump_source(prefix, claim, obj, nchunks=9):
    try:
        src = inspect.getsource(obj)
    except Exception as exc:
        emit(prefix + "0", claim, False, "EXC " + repr(exc))
        return
    n = 0
    for i in range(nchunks):
        piece = src[i * 285:(i + 1) * 285]
        if not piece.strip():
            break
        n += 1
        emit("%s%d" % (prefix, n), claim, True,
             "[%d] %s" % (i * 285, piece.replace("\n", "\\n")))

import openminion
root = pathlib.Path(openminion.__file__).resolve().parent

def c1():
    return True, "pkg=%s ver=%s root=%s" % (openminion.__name__, getattr(openminion, "__version__", "?"), root)

run("c1", "recon: locate installed openminion package", c1)

try:
    from openminion.modules.brain.loop.tools import duplicate_batch as db
    dump_source("c2", "recon: source of _duplicate_batch_answer_only_messages",
                db._duplicate_batch_answer_only_messages)
    def sig_db():
        return True, str(inspect.signature(db._duplicate_batch_answer_only_messages))
    run("c2s", "recon: signature of _duplicate_batch_answer_only_messages", sig_db)
    def dir_db():
        names = [n for n in dir(db) if not n.startswith("__")]
        return True, ",".join(names)[:290]
    run("c2d", "recon: module attrs of duplicate_batch", dir_db)
except Exception:
    emit("c2x", "recon: import duplicate_batch", False, "EXC " + traceback.format_exc()[-290:])

try:
    from openminion.modules.brain.loop.tools import budget_control as bc
    dump_source("c3", "recon: source of _force_circular_pattern_answer_only_finalization",
                bc._force_circular_pattern_answer_only_finalization)
    dump_source("c4", "recon: source of _circular_answer_only_messages",
                bc._circular_answer_only_messages)
    def sig_bc():
        return True, str(inspect.signature(bc._force_circular_pattern_answer_only_finalization))
    run("c3s", "recon: signature of _force_circular_pattern_answer_only_finalization", sig_bc)
    def dir_bc():
        names = [n for n in dir(bc) if not n.startswith("__")]
        return True, ",".join(names)[:290]
    run("c3d", "recon: module attrs of budget_control", dir_bc)
except Exception:
    emit("c3x", "recon: import budget_control", False, "EXC " + traceback.format_exc()[-290:])

def scan_defs():
    out = []
    for f in sorted(root.rglob("*.py")):
        try:
            txt = f.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        for i, line in enumerate(txt.splitlines(), 1):
            s = line.strip()
            if re.match(r"^(async def|def|class)\s+\w*[Ss]teer", s):
                out.append("%s:%d:%s" % (f.relative_to(root), i, s))
    return out

def steer_chunks(cid, idx):
    try:
        defs = scan_defs()
    except Exception:
        return False, "EXC " + traceback.format_exc()[-280:]
    piece = "; ".join(defs[idx * 6:(idx + 1) * 6])
    return bool(piece), piece[:290]

for i in range(8):
    run("c5%d" % i, "recon: steering-related definitions inventory", lambda i=i: steer_chunks("c5", i))

def agent_sig():
    return True, str(inspect.signature(openminion.Agent))[:290]
run("c6", "recon: openminion.Agent signature", agent_sig)
dump_source("c7", "recon: source of openminion.Agent.__init__", openminion.Agent.__init__)

def pkg_listing():
    entries = sorted(p.name + ("/" if p.is_dir() else "") for p in root.iterdir())
    return True, ",".join(entries)[:290]
run("c8", "recon: top-level installed package listing", pkg_listing)

def tools_listing():
    tdir = root / "tools"
    entries = sorted(p.name for p in tdir.iterdir()) if tdir.is_dir() else []
    return True, ",".join(entries)[:290]
run("c9", "recon: openminion/tools listing", tools_listing)

def loop_tools_listing():
    ldir = root / "modules" / "brain" / "loop" / "tools"
    entries = sorted(p.name for p in ldir.iterdir()) if ldir.is_dir() else []
    return True, ",".join(entries)[:290]
run("c10", "recon: brain/loop/tools listing", loop_tools_listing)

def api_exports():
    import openminion.api as api
    return True, ",".join(sorted(n for n in dir(api) if not n.startswith("_")))[:290]
run("c11", "recon: openminion.api exports", api_exports)

def scan_steer_current():
    out = []
    for f in sorted(root.rglob("*.py")):
        try:
            txt = f.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        for i, line in enumerate(txt.splitlines(), 1):
            if "steer_current" in line:
                out.append("%s:%d:%s" % (f.relative_to(root), i, line.strip()))
    return out

def sc_chunks(idx):
    try:
        rows = scan_steer_current()
    except Exception:
        return False, "EXC " + traceback.format_exc()[-280:]
    piece = " | ".join(rows[idx * 5:(idx + 1) * 5])
    return bool(piece), piece[:290]

for i in range(8):
    run("c12%d" % i, "recon: steer_current usage inventory", lambda i=i: sc_chunks(i))

print("DONE")
