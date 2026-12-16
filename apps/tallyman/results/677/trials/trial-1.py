import importlib, inspect, json, pathlib, dataclasses

PKG = None

def emit(i, text):
    print("CHECK " + json.dumps({"id": i, "claim": "probe discovery: installed openminion API surface",
          "pass": True, "observed": str(text)[:290], "bug_specific": False, "scope": "here"},
          ensure_ascii=False), flush=True)

def sig(obj, name):
    f = getattr(obj, name, None)
    if f is None:
        return f"{name}=MISSING"
    try:
        s = f"{name}{inspect.signature(f)}"
        if inspect.iscoroutinefunction(f):
            s = "async " + s
        return s
    except Exception as e:
        return f"{name}=sigerr:{type(e).__name__}"

def strip_doc(src):
    i = src.find('"""')
    if i == -1:
        return src
    j = src.find('"""', i + 3)
    if j == -1:
        return src
    return src[j + 3:]

try:
    import openminion
    from importlib.metadata import version
    emit("v1", f"dist={version('openminion')} file={openminion.__file__}")
    PKG = pathlib.Path(openminion.__file__).parent
except Exception as e:
    emit("v1", f"ERR {type(e).__name__}: {e}")

try:
    from openminion.modules.memory.storage.sqlite.store import SQLiteMemoryStore as S
    emit("v2", sig(S, "__init__"))
    emit("v3", sig(S, "upsert"))
    emit("v4", "upsert params: " + ",".join(inspect.signature(S.upsert).parameters))
    emit("v5", sig(S, "list") + " || " + sig(S, "list_all"))
    emit("v6", sig(S, "search"))
    emit("v7", sig(S, "retrieve_by_entities"))
    emit("v8", sig(S, "get") + " || " + sig(S, "history"))
except Exception as e:
    emit("v2", f"ERR {type(e).__name__}: {e}")

try:
    from openminion.modules.memory.storage import base as B

    def flds(c):
        try:
            return ",".join(f.name for f in dataclasses.fields(c))
        except Exception:
            return ",".join(getattr(c, "model_fields", {}))

    emit("v9", "SearchQueryOptions=" + flds(B.SearchQueryOptions))
    emit("v10", "ListQueryOptions=" + flds(B.ListQueryOptions))
    emit("v11", "MemoryRecord=" + flds(B.MemoryRecord))
except Exception as e:
    emit("v9", f"ERR {type(e).__name__}: {e}")

try:
    from openminion.modules.memory.storage.sqlite import search as ss
    emit("v12", sig(ss, "expiry_clause"))
    emit("v13", strip_doc(inspect.getsource(ss.expiry_clause))[:280])
    emit("v14", sig(ss, "expiry_bind_params") + " :: " + strip_doc(inspect.getsource(ss.expiry_bind_params))[:180])
    emit("v15", "ss.search=" + sig(ss, "search") + " ss.rbe=" + sig(ss, "retrieve_by_entities"))
except Exception as e:
    emit("v12", f"ERR {type(e).__name__}: {e}")

if PKG:
    try:
        hits = []
        for p in sorted(PKG.rglob("*.py")):
            try:
                t = p.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            if "expiry_clause" in t:
                hits.append(str(p.relative_to(PKG)))
        emit("v16", "expiry_clause in: " + ", ".join(hits))
        hits2 = []
        for p in sorted(PKG.rglob("*.py")):
            try:
                t = p.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            if "expires_at" in t:
                hits2.append(str(p.relative_to(PKG)))
        emit("v17", "expires_at in: " + ", ".join(hits2))
        lines = []
        for p in sorted((PKG / "modules/memory/storage/sqlite").glob("*.py")):
            for i, line in enumerate(p.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                if "expiry" in line:
                    lines.append(f"{p.name}:{i}:{line.strip()[:40]}")
        emit("v18", " || ".join(lines)[:280])
        pdir = PKG / "modules/memory/storage/postgres"
        emit("v19", "pg files: " + ",".join(sorted(p.name for p in pdir.glob("*.py"))) if pdir.exists() else "NO PG DIR")
        gl = []
        for p in sorted((PKG / "modules/memory/storage/postgres").glob("*.py")):
            for i, line in enumerate(p.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                if "expiry" in line.lower():
                    gl.append(f"{p.name}:{i}:{line.strip()[:35]}")
        emit("v20", "pg expiry lines: " + " || ".join(gl)[:250])
    except Exception as e:
        emit("v16", f"ERR {type(e).__name__}: {e}")

print("DONE")
