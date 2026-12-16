import importlib, inspect, json, pkgutil, re

def clip(s, n=80):
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[: n - 3] + "..."

def emit(cid, claim, ok, observed, bug=False):
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
          "observed": clip(observed), "bug_specific": bug, "scope": "here"}), flush=True)

def safe(cid, claim, fn, bug=False):
    try:
        emit(cid, claim, True, fn(), bug)
    except Exception as e:
        emit(cid, claim, False, "%s: %s" % (type(e).__name__, e), bug)

ALL = []
def walk():
    pkg = importlib.import_module("openminion")
    for mi in pkgutil.walk_packages(pkg.__path__, "openminion."):
        try:
            ALL.append(importlib.import_module(mi.name))
        except Exception:
            pass
walk()

def sig(o):
    try:
        return str(inspect.signature(o))
    except Exception:
        return "()"

def initp(cls):
    try:
        return ",".join(list(inspect.signature(cls.__init__).parameters)[1:])
    except Exception:
        return "?"

def f_ctx():
    m = importlib.import_module("openminion.tools.file.plugin")
    c = getattr(m, "RuntimeContext", None)
    if c is None:
        for mod in ALL:
            for n, o in vars(mod).items():
                if isinstance(o, type) and n == "RuntimeContext":
                    return "%s init=%s" % (o.__module__, initp(o))
        return "no RuntimeContext"
    return "%s init=%s" % (c.__module__, initp(c))

def f_ctxattrs():
    m = importlib.import_module("openminion.tools.file.plugin")
    src = inspect.getsource(m)
    return sorted(set(re.findall(r"ctx\.(\w+)", src)))

def f_getbackend():
    m = importlib.import_module("openminion.tools.file.plugin")
    return inspect.getsource(m._get_backend)

def f_backends():
    out = []
    for mod in ALL:
        for n, o in list(vars(mod).items()):
            if isinstance(o, type):
                ms = [x for x in ("mkdir", "copy_file", "trash") if x in vars(o)]
                if "mkdir" in ms or "copy_file" in ms:
                    out.append("%s.%s(%s)[%s]" % (o.__module__.split(".")[-1], n, initp(o), ",".join(ms)))
    return " ; ".join(sorted(set(out)))

def f_memory():
    out = []
    for mod in ALL:
        for n, o in list(vars(mod).items()):
            if isinstance(o, type) and "memory" in (n + o.__module__).lower():
                meths = [x for x in ("mkdir", "copy_file", "trash", "write_file") if x in vars(o)]
                out.append("%s.%s(%s)[%s]" % (o.__module__.split(".")[-1], n, initp(o), ",".join(meths)))
    return " ; ".join(sorted(set(out)))

def f_speccls():
    out = []
    for mod in ALL:
        for n, o in list(vars(mod).items()):
            if isinstance(o, type) and "ToolSpec" in n:
                fields = list(getattr(o, "__annotations__", {}).keys())
                out.append("%s.%s%s" % (o.__module__.split(".")[-1], n, fields))
    return " ; ".join(sorted(set(out)))

def f_specfac():
    out = []
    for mod in ALL:
        for n, o in list(vars(mod).items()):
            if inspect.isfunction(o) and ("spec" in n.lower() or "registry" in n.lower()):
                if o.__module__.startswith("openminion"):
                    out.append("%s.%s%s" % (o.__module__.split(".")[-1], n, sig(o)))
    return " ; ".join(sorted(set(out)))

safe("x1", "RuntimeContext class and init params", f_ctx)
safe("x2", "ctx attributes used by file plugin", f_ctxattrs)
safe("x3", "_get_backend source", f_getbackend)
safe("x4", "backend classes with mkdir/copy_file", f_backends)
safe("x5", "memory backend classes", f_memory)
safe("x6", "ToolSpec classes", f_speccls)
safe("x7", "spec/registry factory functions", f_specfac)
print("DONE")
