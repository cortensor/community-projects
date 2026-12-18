import importlib, inspect, json, pkgutil, sys

MAXOBS = 300

def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    obs = " ".join(str(observed).split())
    if len(obs) > MAXOBS:
        obs = obs[: MAXOBS - 3] + "..."
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
          "observed": obs, "bug_specific": bool(bug_specific), "scope": scope}), flush=True)

def safe(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        emit(cid, claim, True, fn(), bug_specific, scope)
    except Exception as e:
        emit(cid, claim, False, "%s: %s" % (type(e).__name__, e), bug_specific, scope)

def sig_of(o):
    try:
        return str(inspect.signature(o))
    except Exception:
        return "<nosig>"

def src_of(o):
    try:
        return inspect.getsource(o)
    except Exception as e:
        return "<nosrc %s>" % e

_wc = {}
def walk_pkgs(pkgname):
    if pkgname in _wc:
        return _wc[pkgname]
    mods = []
    try:
        pkg = importlib.import_module(pkgname)
    except Exception:
        _wc[pkgname] = mods
        return mods
    for mi in pkgutil.walk_packages(pkg.__path__, pkg.__name__ + "."):
        try:
            mods.append(importlib.import_module(mi.name))
        except Exception:
            pass
    _wc[pkgname] = mods
    return mods

def f_version():
    import importlib.metadata as md
    import openminion
    return "dist=%s attr=%s" % (md.version("openminion"), getattr(openminion, "__version__", None))

def f_plugin_classes():
    m = importlib.import_module("openminion.tools.file.plugin")
    out = []
    for n in dir(m):
        o = getattr(m, n)
        if inspect.isclass(o) and getattr(o, "__module__", "").startswith("openminion.tools.file"):
            out.append("%s%s" % (n, sig_of(o)))
    return " ; ".join(out)

def f_plugin_funcs():
    m = importlib.import_module("openminion.tools.file.plugin")
    out = []
    for n in dir(m):
        o = getattr(m, n)
        if inspect.isfunction(o) and getattr(o, "__module__", "").startswith("openminion.tools.file"):
            out.append("%s%s" % (n, sig_of(o)))
    return " ; ".join(out)

def f_plugin_imports():
    m = importlib.import_module("openminion.tools.file.plugin")
    out = []
    for n in dir(m):
        o = getattr(m, n)
        mod = getattr(o, "__module__", None)
        if mod and not mod.startswith("openminion.tools.file") and (inspect.isfunction(o) or inspect.isclass(o)):
            out.append("%s<-%s" % (n, mod))
    return " ; ".join(out)

def f_registrar():
    m = importlib.import_module("openminion.tools.file.registrar")
    out = []
    for n in dir(m):
        if n.startswith("__"):
            continue
        o = getattr(m, n)
        try:
            ln = len(o)
        except Exception:
            ln = ""
        out.append("%s:%s(len=%s)" % (n, type(o).__name__, ln))
    return " ; ".join(out)

def f_model_ids_colls():
    m = importlib.import_module("openminion.modules.tool.contracts.model_ids")
    out = []
    for n in dir(m):
        o = getattr(m, n)
        if isinstance(o, (list, tuple, set, frozenset)):
            try:
                items = list(o)
            except Exception:
                continue
            if "file.mkdir" in items or "file.copy" in items:
                out.append("%s(len=%d)" % (n, len(items)))
    return " ; ".join(out)

def f_policy_defaults():
    m = importlib.import_module("openminion.modules.tool.runtime.policy_defaults")
    out = []
    for n in dir(m):
        o = getattr(m, n)
        if isinstance(o, (list, tuple)):
            try:
                items = list(o)
            except Exception:
                continue
            if any("file.copy" in str(i) or "file.mkdir" in str(i) for i in items):
                out.append("%s=%s" % (n, items))
    return " ; ".join(out)

def f_policy_checks_names():
    m = importlib.import_module("openminion.modules.tool.runtime.policy_checks")
    return " ; ".join("%s%s" % (n, sig_of(getattr(m, n))) for n in dir(m) if not n.startswith("_"))

def f_readonly_src():
    m = importlib.import_module("openminion.modules.tool.runtime.policy_checks")
    return src_of(getattr(m, "is_tool_blocked_by_readonly", None))

def f_ctx_class():
    m = importlib.import_module("openminion.tools.file.plugin")
    c = getattr(m, "RuntimeContext", None)
    if c is None:
        return "no RuntimeContext in plugin namespace"
    ann = getattr(c, "__annotations__", {})
    return "%s.%s init=%s ann=%s" % (c.__module__, c.__name__, sig_of(c.__init__), list(ann))

def f_ctx_methods():
    m = importlib.import_module("openminion.tools.file.plugin")
    c = getattr(m, "RuntimeContext", None)
    if c is None:
        return "no RuntimeContext"
    out = []
    for n in dir(c):
        if n.startswith("_"):
            continue
        o = getattr(c, n)
        out.append("%s%s" % (n, sig_of(o) if callable(o) else ""))
    return " ; ".join(out)

def find_cls(pred):
    for pkgname in ("openminion.tools", "openminion.modules.tool", "openminion.base", "openminion.services"):
        for m in walk_pkgs(pkgname):
            for n in dir(m):
                o = getattr(m, n, None)
                if isinstance(o, type) and pred(n, o):
                    return o
    return None

def f_backend_classes():
    names = []
    for pkgname in ("openminion.tools", "openminion.modules.tool", "openminion.base"):
        for m in walk_pkgs(pkgname):
            for n in dir(m):
                o = getattr(m, n, None)
                if isinstance(o, type) and ("copy_file" in vars(o) or "mkdir" in vars(o)):
                    names.append("%s.%s copy_file=%s mkdir=%s" % (m.__name__, n, "copy_file" in vars(o), "mkdir" in vars(o)))
    return " ; ".join(sorted(set(names)))

def f_memory_backend():
    c = find_cls(lambda n, o: "Memory" in n and ("Backend" in n or "Store" in n))
    if c is None:
        return "no Memory backend class found"
    return "%s.%s init=%s" % (c.__module__, c.__name__, sig_of(c.__init__))

def f_resolve_path_meta():
    m = importlib.import_module("openminion.tools.file.plugin")
    rp = getattr(m, "resolve_path", None)
    if rp is None:
        return "no resolve_path"
    return "%s.%s %s" % (rp.__module__, rp.__name__, sig_of(rp))

def f_resolve_path_src():
    m = importlib.import_module("openminion.tools.file.plugin")
    return src_of(getattr(m, "resolve_path", None))[:300]

def f_get_backend_src():
    m = importlib.import_module("openminion.tools.file.plugin")
    return src_of(getattr(m, "_get_backend", None))[:300]

def f_backend_mkdir_src():
    c = find_cls(lambda n, o: "copy_file" in vars(o))
    if c is None:
        return "no backend class"
    return src_of(vars(c).get("mkdir"))[:300]

def f_backend_copy_src():
    c = find_cls(lambda n, o: "copy_file" in vars(o))
    if c is None:
        return "no backend class"
    return src_of(vars(c).get("copy_file"))[:300]

def f_runtime_names():
    m = importlib.import_module("openminion.modules.tool.runtime")
    return " ; ".join(sorted(n for n in dir(m) if not n.startswith("_")))

def f_invoke_funcs():
    out = []
    for pkgname in ("openminion.modules.tool", "openminion.base"):
        for m in walk_pkgs(pkgname):
            for n in dir(m):
                o = getattr(m, n)
                if inspect.isfunction(o) and any(k in n.lower() for k in ("invoke", "dispatch", "execute", "call_tool", "run_tool", "handle_tool")):
                    out.append("%s.%s%s" % (m.__name__, n, sig_of(o)))
    return " ; ".join(sorted(set(out)))

def f_api_names():
    m = importlib.import_module("openminion.api")
    return " ; ".join(sorted(n for n in dir(m) if not n.startswith("_")))

def f_top_names():
    import openminion
    return " ; ".join(sorted(n for n in dir(openminion) if not n.startswith("_")))

def f_toolspec_classes():
    names = []
    for pkgname in ("openminion.modules.tool", "openminion.tools", "openminion.base"):
        for m in walk_pkgs(pkgname):
            for n in dir(m):
                o = getattr(m, n, None)
                if isinstance(o, type) and ("ToolSpec" in n or "Registry" in n):
                    names.append("%s.%s" % (m.__name__, n))
    return " ; ".join(sorted(set(names)))

safe("r1", "installed version", f_version)
safe("r2", "plugin classes", f_plugin_classes)
safe("r3", "plugin functions", f_plugin_funcs)
safe("r4", "plugin imported helpers", f_plugin_imports)
safe("r5", "registrar attrs", f_registrar)
safe("r6", "model id collections", f_model_ids_colls)
safe("r7", "policy defaults", f_policy_defaults)
safe("r8", "policy check names", f_policy_checks_names)
safe("r9", "readonly helper source", f_readonly_src)
safe("r10", "RuntimeContext class", f_ctx_class)
safe("r11", "RuntimeContext methods", f_ctx_methods)
safe("r12", "backend classes", f_backend_classes)
safe("r13", "memory backend class", f_memory_backend)
safe("r14", "resolve_path meta", f_resolve_path_meta)
safe("r15", "resolve_path source", f_resolve_path_src)
safe("r16", "_get_backend source", f_get_backend_src)
safe("r17", "backend.mkdir source", f_backend_mkdir_src)
safe("r18", "backend.copy_file source", f_backend_copy_src)
safe("r19", "runtime pkg names", f_runtime_names)
safe("r20", "invoke-like functions", f_invoke_funcs)
safe("r21", "api names", f_api_names)
safe("r22", "top level names", f_top_names)
safe("r23", "toolspec/registry classes", f_toolspec_classes)
print("DONE")
