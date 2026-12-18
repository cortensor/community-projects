import importlib, importlib.metadata, inspect, json, os, socket, subprocess, sys, traceback

def trunc(s, n=300):
    s = (s or "").replace("\n", " | ")
    return s[:n]

def emit(cid, claim, ok, observed, bug=False, scope="here"):
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
          "observed": trunc(observed), "bug_specific": bool(bug), "scope": scope}, ensure_ascii=False))

PKG = None
try:
    import openminion
    PKG = os.path.dirname(os.path.abspath(openminion.__file__))
    try:
        ver = importlib.metadata.version("openminion")
    except Exception as e:
        ver = "n/a:%s" % e
    emit("d1", "recon: installed distribution identity", True, "version=%s path=%s" % (ver, PKG))
except Exception as e:
    emit("d1", "recon: installed distribution identity", False, "err %s" % e)

try:
    sock = "closed"
    try:
        with socket.create_connection(("127.0.0.1", 5432), timeout=3):
            sock = "open"
    except Exception as e:
        sock = "closed:%s" % type(e).__name__
    mods = []
    for m in ("psycopg", "psycopg2", "sqlalchemy", "alembic"):
        try:
            mod = importlib.import_module(m)
            mods.append("%s=%s" % (m, getattr(mod, "__version__", "?")))
        except Exception:
            mods.append("%s=MISSING" % m)
    env = {k: v for k, v in os.environ.items() if any(t in k.upper() for t in ("PG", "DATABASE", "POSTGRES", "SQLITE"))}
    emit("d2", "recon: postgres reachability and driver availability", True, "sock5432=%s mods=%s env=%s" % (sock, ",".join(mods), env))
except Exception as e:
    emit("d2", "recon: postgres reachability", False, "err %s" % e)

def cli(args):
    try:
        p = subprocess.run([sys.executable, "-m", "openminion"] + args, capture_output=True, text=True, timeout=180)
        return "rc=%s out=%s err=%s" % (p.returncode, p.stdout.strip()[:1200], p.stderr.strip()[:600])
    except Exception as e:
        return "err %s" % e

emit("d3", "recon: top level CLI help", True, cli(["--help"]))
emit("d4", "recon: storage migrate CLI help", True, cli(["storage", "migrate", "--help"]))

try:
    from openminion.modules.storage.runtime.context import build_runtime_storage
    emit("d5", "recon: build_runtime_storage signature", True,
         "sig=%s doc=%s" % (inspect.signature(build_runtime_storage), (inspect.getdoc(build_runtime_storage) or "")[:120]))
except Exception as e:
    emit("d5", "recon: build_runtime_storage signature", False, "err %s" % e)

def grep_lines(needles, limit=6):
    hits = []
    for root, dirs, files in os.walk(PKG or "."):
        for f in files:
            if not f.endswith(".py"):
                continue
            p = os.path.join(root, f)
            try:
                with open(p, encoding="utf-8", errors="replace") as fh:
                    for i, line in enumerate(fh, 1):
                        if any(n in line for n in needles):
                            hits.append("%s:%d:%s" % (os.path.relpath(p, PKG), i, line.strip()))
            except Exception:
                pass
    return " ;; ".join(hits[:limit])

emit("d6", "recon: postgres_url config usages", True, grep_lines(["postgres_url"]))
emit("d7", "recon: alembic version table usages", True, grep_lines(["version_table", "alembic_version"]))

try:
    paths = []
    for root, dirs, files in os.walk(PKG or "."):
        for f in files:
            if f.endswith(".py"):
                rel = os.path.relpath(os.path.join(root, f), PKG)
                if any(t in rel for t in ("migrat", "alembic", "module", "storage")):
                    paths.append(rel)
    emit("d8", "recon: storage/migration module file layout", True, " ;; ".join(sorted(paths)[:40]))
except Exception as e:
    emit("d8", "recon: layout", False, "err %s" % e)

try:
    from openminion.base.config.parser import openminion_config_from_dict
    src = inspect.getsource(openminion_config_from_dict)
    emit("d9", "recon: openminion_config_from_dict source head", True, src[:280])
except Exception as e:
    emit("d9", "recon: openminion_config_from_dict", False, "err %s" % e)

print("DONE")
