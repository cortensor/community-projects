import hashlib, json, os, importlib.metadata as md
import openminion

base = os.path.dirname(openminion.__file__)

def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
          "observed": str(observed)[:100], "bug_specific": bool(bug_specific),
          "scope": scope}, ensure_ascii=False), flush=True)

def sha_file(p):
    try:
        return hashlib.sha256(open(p, "rb").read()).hexdigest()[:6]
    except OSError:
        return "ERR"

def sha_dir(path):
    h = hashlib.sha256()
    for root, dirs, files in os.walk(path):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for f in sorted(files):
            if f.endswith((".pyc", ".pyo")):
                continue
            fp = os.path.join(root, f)
            rel = os.path.relpath(fp, path).replace(os.sep, "/")
            h.update(rel.encode())
            try:
                h.update(open(fp, "rb").read())
            except OSError:
                pass
    return h.hexdigest()[:6]

def inv(dirpath):
    out = []
    try:
        names = sorted(os.listdir(dirpath))
    except OSError:
        return out
    for n in names:
        if n == "__pycache__":
            continue
        p = os.path.join(dirpath, n)
        out.append(f"{n}:{sha_dir(p) if os.path.isdir(p) else sha_file(p)}")
    return out

try:
    v = getattr(openminion, "__version__", None) or md.version("openminion")
except Exception:
    v = "?"

emit("x1", "top-level package tree hashes", True,
     f"{v} " + " ".join(inv(base))[:88])
emit("x2", "modules/ subtree hashes", True,
     " ".join(inv(os.path.join(base, "modules")))[:100])
emit("x3", "modules/brain/ subtree hashes", True,
     " ".join(inv(os.path.join(base, "modules", "brain")))[:100])
emit("x4", "approval/ file hashes", True,
     " ".join(inv(os.path.join(base, "modules", "brain", "runtime", "approval")))[:100])
print("DONE", flush=True)
