import importlib, inspect, json, pkgutil, dataclasses

def clip(s, n):
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[: n - 3] + "..."

def emit(cid, claim, ok, observed):
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
          "observed": clip(observed, 260), "bug_specific": False, "scope": "here"}), flush=True)

def safe(cid, claim, fn):
    try:
        emit(cid, claim, True, fn())
    except Exception as e:
        emit(cid, claim, False, "%s: %s" % (type(e).__name__, e))

mods = []
pkg = importlib.import_module("openminion")
for mi in pkgutil.walk_packages(pkg.__path__, "openminion."):
    try:
        mods.append(importlib.import_module(mi.name))
    except Exception:
        pass

def f1():
    cls = None
    for m in mods:
        o = getattr(m, "RuntimeContext", None)
        if isinstance(o, type):
            cls = o
            break
    if cls is None:
        return "no RuntimeContext class"
    if dataclasses.is_dataclass(cls):
        parts = []
        for f in dataclasses.fields(cls):
            t = f.type if isinstance(f.type, str) else getattr(f.type, "__name__", str(f.type))
            if f.default is not dataclasses.MISSING:
                d = f.default
            elif f.default_factory is not dataclasses.MISSING:
                d = "FACT"
            else:
                d = "REQ"
            parts.append("%s:%s=%s" % (f.name, t, d))
        return "DC %s %s" % (cls.__module__.split(".")[-1], ",".join(parts))
    return "init(%s) ann=%s" % (",".join(inspect.signature(cls.__init__).parameters[1:]), list(getattr(cls, "__annotations__", {})))

def f2():
    fns, clss = [], []
    for m in mods:
        for n, o in list(vars(m).items()):
            short = m.__name__.split(".")[-1]
            if inspect.isfunction(o) and o.__module__.startswith("openminion"):
                if any(k in n.lower() for k in ("context", "registry", "blocked", "catalog")):
                    try:
                        ps = ",".join(inspect.signature(o).parameters)
                    except Exception:
                        ps = "?"
                    fns.append("%s.%s(%s)" % (short, n, ps))
            if inspect.isclass(o) and any(k in n for k in ("Registry", "Catalog")):
                meths = [x for x in dir(o) if not x.startswith("_")]
                clss.append("%s.%s:%s" % (short, n, ",".join(meths)))
    clss.sort(key=lambda s: 0 if "Registry" in s else 1)
    fns.sort(key=lambda s: 0 if "context" in s.lower() else 1)
    return ("CLS " + ";".join(clss) + " | FN " + ";".join(fns))

def f3():
    out = []
    for m in mods:
        for n, o in list(vars(m).items()):
            if inspect.isclass(o) and any(k in n for k in ("Policy", "Backend")):
                try:
                    ip = ",".join(inspect.signature(o.__init__).parameters[1:])
                except Exception:
                    ip = "?"
                out.append("%s.%s(%s)" % (m.__name__.split(".")[-1], n, ip))
    out.sort(key=lambda s: 0 if ("Local" in s or "Memory" in s) else 1)
    return ";".join(out)

safe("y1", "RuntimeContext fields", f1)
safe("y2", "registry/catalog/context API", f2)
safe("y3", "policy and backend classes", f3)
print("DONE")
