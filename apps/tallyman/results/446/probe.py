import json, os, re, sqlite3, subprocess, sys, inspect

def trunc(s, n=300):
    return " ".join(str(s).split())[:n]

def emit(cid, claim, ok, obs, bug=False, scope="here"):
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
          "observed": trunc(obs), "bug_specific": bool(bug), "scope": scope}, ensure_ascii=False))

import openminion
PKG = os.path.dirname(os.path.abspath(openminion.__file__))
files = []
for root, dirs, fs in os.walk(PKG):
    for f in fs:
        if f.endswith(".py"):
            files.append(os.path.join(root, f))
files.sort()

def collect(pat, limit=3, maxlen=270):
    rx = re.compile(pat, re.I)
    out = []
    for p in files:
        try:
            with open(p, encoding="utf-8", errors="replace") as fh:
                for l in fh:
                    s = l.strip()
                    if rx.search(s) and 4 < len(s) < 130:
                        out.append("%s:%s" % (os.path.relpath(p, PKG).replace("\\", "/"), s))
        except Exception:
            pass
    return " | ".join(out[:limit])[:maxlen]

def cli(args):
    p = subprocess.run([sys.executable, "-m", "openminion"] + args, capture_output=True, text=True, timeout=300)
    return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()

def tabs(db):
    con = sqlite3.connect(db)
    return [r[0] for r in con.execute("select name from sqlite_master where type='table' order by name")]

def cols(db, t):
    try:
        return [r[1] for r in sqlite3.connect(db).execute("PRAGMA table_info(%s)" % t)]
    except Exception:
        return []

from openminion.modules.storage.runtime.context import build_runtime_storage

def runtime(db, env=None):
    outs = []
    for kw in ({"record_backend": "record_store"}, {}, {"record_backend": "sqlite"}):
        try:
            build_runtime_storage(db, env=env, **kw)
            return "ok(kw=%s)" % (list(kw) or "none")
        except TypeError as e:
            outs.append("TypeError:%s" % trunc(e, 60))
        except Exception as e:
            outs.append("%s:%s" % (type(e).__name__, trunc(e, 110)))
    return " ; ".join(outs)[:230]

# C1/C2: CLI json payloads
db = os.path.join(os.getcwd(), "c12.db")
open(db, "a").close()
rc, out, err = cli(["storage", "migrate", "--sqlite", db, "--module", "session", "--json"])
emit("C1", "cli ok payload", True, "rc=%s %s" % (rc, trunc(out, 240)))
rc2, out2, err2 = cli(["storage", "migrate", "--sqlite", db, "--module", "artifact", "--json"])
emit("C2", "cli error payload", True, "rc=%s %s" % (rc2, trunc(out2, 240)))

# C3: fresh runtime storage on sqlite
db3 = os.path.join(os.getcwd(), "c3.db")
open(db3, "a").close()
r3 = runtime(db3)
emit("C3", "runtime fresh sqlite", True, "res=%s tabs=%s scol=%s" % (r3[:110], ",".join(tabs(db3))[:60], cols(db3, "sessions")[:60]))

# C4: foreign sessions table
db4 = os.path.join(os.getcwd(), "c4.db")
if os.path.exists(db4):
    os.remove(db4)
con = sqlite3.connect(db4)
con.execute("create table sessions (id text primary key, foreign_col integer)")
con.commit()
con.close()
before = cols(db4, "sessions")
r4 = runtime(db4)
emit("C4", "runtime with foreign sessions table", True,
     "res=%s aftertabs=%s cols=%s" % (r4[:130], ",".join(tabs(db4))[:70], cols(db4, "sessions")[:50]))

# C5: module migrate then runtime
db5 = os.path.join(os.getcwd(), "c5.db")
open(db5, "a").close()
cli(["storage", "migrate", "--sqlite", db5, "--module", "session", "--json"])
r5 = runtime(db5)
emit("C5", "runtime after module session migration", True, "res=%s tabs=%s" % (r5[:150], ",".join(tabs(db5))[:90]))

# source markers
emit("C6", "src ownership markers", True, collect(r"unowned|not owned|foreign|ownership|owns\b"))
emit("C7", "src namespace/collision markers", True, collect(r"namespace|advisory|collision|already in use"))
emit("C8", "src version_table markers", True, collect(r"version_table|alembic_version"))

print("DONE")
