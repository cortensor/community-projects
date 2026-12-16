import json, os, sqlite3, subprocess, sys, inspect

def cli(args):
    p = subprocess.run([sys.executable, "-m", "openminion"] + args, capture_output=True, text=True, timeout=300)
    return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()

def flat(s, n=120):
    return " ".join((s or "").split())[:n]

def show(cid, claim, ok, obs):
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
          "observed": flat(obs), "bug_specific": False, "scope": "here"}, ensure_ascii=False))

DB = os.path.join(os.getcwd(), "p.db")
open(DB, "a").close()
rc, out, err = cli(["storage", "migrate", "--sqlite", DB, "--module", "session", "--json"])
try:
    j = json.loads(out) if out.startswith("{") else None
    keys = list(j["modules"][0].keys()) if j and j.get("modules") else ["nonjson"]
    m0 = j["modules"][0] if j and j.get("modules") else {}
    obs1 = "rc=%s keys=%s st=%s app=%s err=%s" % (rc, ",".join(keys), m0.get("status"), m0.get("applied"), flat(m0.get("error") or m0.get("message"), 40))
except Exception as e:
    obs1 = "rc=%s out=%s" % (rc, flat(out))
show("s1", "sqlite module migrate session (fresh db)", True, obs1)

rc2, out2, err2 = cli(["storage", "migrate", "--sqlite", DB, "--module", "artifact", "--json"])
try:
    j2 = json.loads(out2) if out2.startswith("{") else None
    m1 = j2["modules"][0] if j2 and j2.get("modules") else {}
    obs2 = "rc=%s st=%s app=%s err=%s" % (rc2, m1.get("status"), m1.get("applied"), flat(m1.get("error") or m1.get("message"), 50))
except Exception:
    obs2 = "rc=%s out=%s" % (rc2, flat(out2))
show("s2", "sqlite second module migrate artifact", True, obs2)

try:
    con = sqlite3.connect(DB)
    tabs = [r[0] for r in con.execute("select name from sqlite_master where type='table' order by name")]
    av = list(con.execute("select * from alembic_version")) if "alembic_version" in tabs else []
    show("s3", "ledger tables after two module migrations", True,
         "tabs=%s av=%s" % (",".join(tabs)[:70], str(av)[:50]))
except Exception as e:
    show("s3", "ledger tables", False, "err %s" % e)

try:
    from openminion.modules.storage.runtime.context import build_runtime_storage
    show("s4", "build_runtime_storage signature", True, str(inspect.signature(build_runtime_storage))[:130])
except Exception as e:
    show("s4", "sig", False, "err %s" % e)

import openminion
PKG = os.path.dirname(os.path.abspath(openminion.__file__))
hits = []
for root, dirs, files in os.walk(PKG):
    for f in files:
        if f.endswith(".py"):
            p = os.path.join(root, f)
            try:
                for i, l in enumerate(open(p, encoding="utf-8", errors="replace"), 1):
                    if "alembic_version" in l or "version_table" in l:
                        hits.append("%s:%d %s" % (os.path.relpath(p, PKG), i, l.strip()))
            except Exception:
                pass
show("s5", "installed source ledger usage", True, " || ".join(hits[:2])[:150])
print("DONE")
