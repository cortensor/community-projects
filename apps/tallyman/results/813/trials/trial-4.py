import json, importlib, importlib.util, inspect, os, re, subprocess, sys

def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    try:
        print("CHECK " + json.dumps({"id": str(cid), "claim": str(claim), "pass": bool(ok),
              "observed": str(observed)[:300], "bug_specific": bool(bug_specific),
              "scope": scope}, ensure_ascii=False), flush=True)
    except Exception:
        pass

def cond(s, n=280):
    return " ".join(str(s).split())[:n]

BUDGET = [70]
def emit_src(cid, s):
    s = str(s)
    for i in range(0, len(s), 280):
        if BUDGET[0] <= 0:
            return
        BUDGET[0] -= 1
        emit("%s_%02d" % (cid, i // 280), "source chunk", True, s[i:i + 280])

import openminion
emit("ver", "installed openminion version", True, getattr(openminion, "__version__", "n/a"))

pkgdir = None
try:
    pkgdir = os.path.dirname(importlib.util.find_spec("openminion").origin)
    emit("pkgdir", "installed package directory", True, pkgdir)
except Exception as e:
    emit("pkgdir", "installed package directory", False, repr(e))

def listdir(rel):
    out = []
    try:
        for n in sorted(os.listdir(os.path.join(pkgdir, rel))):
            if n.endswith(".py"):
                out.append(n)
    except Exception as e:
        out = ["ERR " + repr(e)]
    return ",".join(out)

for rel, cid in (("modules/tool", "ls_tool"), ("modules/tool/runtime", "ls_rt"),
                 ("modules/tool/registry", "ls_reg"), ("tools/file", "ls_file"),
                 ("modules/tool/contracts", "ls_con")):
    emit(cid, "module listing " + rel, True, listdir(rel))

hits = []
stop = False
for root, dirs, files in os.walk(pkgdir):
    dirs[:] = [d for d in dirs if d != "__pycache__"]
    for f in sorted(files):
        if stop:
            break
        if f.endswith(".py"):
            p = os.path.join(root, f)
            rel = os.path.relpath(p, pkgdir)
            try:
                with open(p, "r", encoding="utf-8", errors="replace") as fh:
                    for i, line in enumerate(fh, 1):
                        if re.search(r"file[._]mkdir|file[._]copy", line):
                            hits.append("%s:%d: %s" % (rel, i, line.strip()))
            except Exception:
                pass
            if len(hits) > 40:
                stop = True
blob = " || ".join(hits)
for i in range(0, len(blob), 280):
    emit("hits%02d" % (i // 280), "source hits for file.mkdir/file.copy", True, blob[i:i + 280])

def dump_mod(modname, cid, kws=("mkdir", "copy"), all_fns=False):
    try:
        m = importlib.import_module(modname)
    except Exception as e:
        emit(cid + "_err", "import " + modname, False, repr(e))
        return None
    emit(cid + "_names", "public names of " + modname, True,
         ",".join(sorted(n for n in vars(m) if not n.startswith("__"))))
    for n, v in vars(m).items():
        if n.startswith("__"):
            continue
        if not (inspect.isfunction(v) or inspect.isclass(v)):
            try:
                r = repr(v)
            except Exception:
                continue
            if "mkdir" in r.lower() or "copy" in r.lower():
                emit_src(cid + "_const_" + n, r)
            continue
        if getattr(v, "__module__", "") != m.__name__:
            continue
        try:
            s = inspect.getsource(v)
        except Exception:
            continue
        if all_fns or any(k in s.lower() or k in n.lower() for k in kws):
            emit_src(cid + "_fn_" + n, s)
    return m

dump_mod("openminion.tools.file.registrar", "reg", kws=("mkdir", "copy"), all_fns=True)
dump_mod("openminion.tools.file.plugin", "plug", kws=("mkdir", "copy"))

try:
    ctxmod = importlib.import_module("openminion.modules.tool.runtime.context")
    RC = ctxmod.RuntimeContext
    import dataclasses
    if dataclasses.is_dataclass(RC):
        emit("ctxfields", "RuntimeContext dataclass fields", True,
             ",".join(str(f.name) + ":" + str(f.type) for f in dataclasses.fields(RC)))
    else:
        emit("ctxfields", "RuntimeContext is dataclass?", True, str(dataclasses.is_dataclass(RC)))
    emit("ctxmod_names", "context module names", True,
         ",".join(sorted(n for n in vars(ctxmod) if not n.startswith("__"))))
    try:
        rc = RC()
        emit("ctxnew", "RuntimeContext() instance", True,
             cond(repr(rc)) + " || attrs=" + ",".join(sorted(vars(rc).keys())) if hasattr(rc, "__dict__") else cond(repr(rc)))
    except Exception as e:
        emit("ctxnew", "RuntimeContext() instance", False, repr(e))
except Exception as e:
    emit("ctx", "context module", False, repr(e))

try:
    regmod = importlib.import_module("openminion.modules.tool.registry")
    emit("regmod_names", "registry module names", True,
         ",".join(sorted(n for n in vars(regmod) if not n.startswith("__"))))
    for n, c in vars(regmod).items():
        if inspect.isclass(c) and getattr(c, "__module__", "") == regmod.__name__:
            emit("regcls_" + n, "registry class methods", True,
                 ",".join(sorted(a for a in vars(c) if callable(getattr(c, a, None)))))
except Exception as e:
    emit("regmod", "registry module", False, repr(e))

try:
    cat = importlib.import_module("openminion.modules.tool.registry.catalog")
    emit("specfields", "ToolSpec fields", True,
         ",".join(str(k) for k in getattr(cat.ToolSpec, "model_fields", {}).keys()))
except Exception as e:
    emit("specfields", "ToolSpec fields", False, repr(e))

try:
    pc = importlib.import_module("openminion.modules.tool.runtime.policy_checks")
    emit("pc_names", "policy_checks names", True,
         ",".join(sorted(n for n in vars(pc) if not n.startswith("__"))))
    for n in ("is_tool_blocked_by_readonly",):
        if hasattr(pc, n):
            emit_src("pcfn_" + n, inspect.getsource(getattr(pc, n)))
except Exception as e:
    emit("pc", "policy_checks module", False, repr(e))

for args in (["--help"], ["tools", "--help"], ["tool", "--help"]):
    try:
        p = subprocess.run([sys.executable, "-m", "openminion"] + args,
                           capture_output=True, text=True, timeout=90)
        emit("cli_" + "_".join(args), "CLI " + " ".join(args), True,
             cond((p.stdout or "") + " ERRS:" + (p.stderr or "")))
    except Exception as e:
        emit("cli_" + "_".join(args), "CLI " + " ".join(args), False, repr(e))

print("DONE")
