import json, os, sqlite3, subprocess, sys

def cli(args):
    p = subprocess.run([sys.executable, "-m", "openminion"] + args, capture_output=True, text=True, timeout=300)
    return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()

def flat(s, n=190):
    s = " ".join((s or "").split())
    return s[:n]

def show(cid, claim, ok, obs, scope="here"):
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
          "observed": flat(obs, 240), "bug_specific": False, "scope": scope}, ensure_ascii=False))

DB = os.path.join(os.getcwd(), "recon_probe.db")
for f in (DB,):
    if os.path.exists(f):
        os.remove(f)

rc, out, err = cli(["storage", "migrate", "--help"])
flags = [w for w in out.split() if w.startswith("--")]
show("r1", "recon: storage migrate flags", True, "rc=%s flags=%s err=%s" % (rc, ",".join(sorted(set(flags)))[:150], flat(err, 60)))

rc, out, err = cli(["storage", "migrate", "--sqlite", DB, "--module", "session", "--json"])
show("r2", "recon: sqlite module migrate session", True, "rc=%s out=%s err=%s" % (rc, flat(out), flat(err)))

rc, out, err = cli(["storage", "migrate", "--sqlite", DB, "--module", "artifact", "--json"])
show("r3", "recon: sqlite module migrate artifact (second module)", True, "rc=%s out=%s err=%s" % (rc, flat(out), flat(err)))

try:
    con = sqlite3.connect(DB)
    tables = [r[0] for r in con.execute("select name from sqlite_master where type='table' order by name")]
    parts = []
    for t in tables:
        if t.startswith("alembic") or "meta" in t or t in ("sessions", "events"):
            try:
                rows = list(con.execute("select * from %s" % t))
                parts.append("%s=%s" % (t, rows)[:70])
            except Exception as e:
                parts.append("%s=err" % t)
    show("r4", "recon: sqlite ledger tables after two module migrations", True,
         "tables=%s ledgers=%s" % (",".join(tables)[:120], " ".join(parts)[:150]))
except Exception as e:
    show("r4", "recon: sqlite ledger tables", False, "err %s" % e)

print("DONE")
