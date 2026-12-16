import importlib
import importlib.metadata as imd
import inspect
import json
import os
import re
import sys


def emit(cid, claim, ok, observed, bug=False, scope="here"):
    obs = str(observed if observed is not None else "")[:280].replace("\n", " | ")
    sys.stdout.write("CHECK " + json.dumps({
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": obs,
        "bug_specific": bool(bug),
        "scope": scope,
    }) + "\n")
    sys.stdout.flush()


def safe(cid, claim, fn):
    try:
        ok, obs = fn()
        emit(cid, claim, ok, obs)
    except Exception as exc:
        emit(cid, claim, False, "EXC %s: %s" % (type(exc).__name__, exc))


def roots():
    cands = list(sys.path)
    try:
        import openminion as _om
        cands += list(getattr(_om, "__path__", []))
    except Exception:
        pass
    res, seen = [], set()
    for p in cands:
        if p and os.path.isdir(p) and p not in seen:
            seen.add(p)
            res.append(p)
    return res


def dotted_for_path(p):
    best = None
    for root in roots():
        if p.startswith(root + os.sep):
            rel = os.path.relpath(p, root)
            d = rel[:-3].replace(os.sep, ".") if rel.endswith(".py") else rel.replace(os.sep, ".")
            if best is None or len(d.split(".")) < len(best.split(".")):
                best = d
    return best


def imp_rel(rel):
    for root in roots():
        p = os.path.join(root, rel)
        if os.path.isfile(p):
            d = dotted_for_path(p)
            if not d:
                continue
            try:
                return importlib.import_module(d), d, p
            except Exception:
                continue
    return None, None, None


def find_class_file(cls, start_dirs, cap=8000):
    count = 0
    for d in start_dirs:
        if not d or not os.path.isdir(d):
            continue
        for dp, dn, fns in os.walk(d):
            dn[:] = [x for x in dn if x != "__pycache__"]
            for fn in fns:
                if not fn.endswith(".py"):
                    continue
                count += 1
                if count > cap:
                    return None
                p = os.path.join(dp, fn)
                try:
                    t = open(p, encoding="utf-8", errors="replace").read()
                except Exception:
                    continue
                if re.search(r"^class\s+" + re.escape(cls) + r"\b", t, re.M):
                    return p
    return None


policy = None
policy_dotted = ""
policy_path = ""
for rel in ("openminion/modules/task/project/policy.py",
            "modules/task/project/policy.py",
            "openminion/task/project/policy.py",
            "task/project/policy.py"):
    try:
        m, d, p = imp_rel(rel)
    except Exception:
        m, d, p = None, None, None
    if m is not None:
        policy, policy_dotted, policy_path = m, d, p
        break

scope = getattr(policy, "security_repair_child_scope", None) if policy is not None else None
src = ""
if scope is not None:
    try:
        src = inspect.getsource(scope)
    except Exception as exc:
        src = "SRCERR " + str(exc)
sig = "?"
if scope is not None:
    try:
        sig = str(inspect.signature(scope))
    except Exception as exc:
        sig = "SIGERR " + str(exc)


def _d1():
    d = imd.distribution("openminion")
    fs = [str(f) for f in (d.files or [])]
    wheel = any(f.endswith("/WHEEL") for f in fs)
    record = any(f.endswith("/RECORD") for f in fs)
    meta = any(f.endswith("/METADATA") for f in fs)
    direct = any(f.endswith("direct_url.json") for f in fs)
    installer = ""
    for f in fs:
        if f.endswith("/INSTALLER"):
            try:
                installer = (d.read_text("INSTALLER") or "").strip()
            except Exception:
                installer = "?"
    return True, "ver=%s files=%d WHEEL=%s RECORD=%s META=%s direct_url=%s installer=%s" % (
        d.version, len(fs), wheel, record, meta, direct, installer)


safe("d1", "distribution provenance", _d1)
safe("d2", "scope signature", lambda: (True, "mod=%s sig=%s mutate=%s update=%s len=%d" % (
    policy_dotted, sig, "mutate_task_metadata" in src, "update_task_metadata" in src, len(src))))

for i, (a, b) in enumerate([(0, 280), (280, 560), (560, 840), (840, 1120), (1120, 1400)]):
    safe("d%d" % (3 + i), "scope source chunk %d" % i, lambda a=a, b=b: (True, src[a:b]))

safe("d8", "scope literals", lambda: (True, "keys=%s raises=%s" % (
    ",".join(sorted(set(re.findall(r'"([A-Za-z_][A-Za-z0-9_]*)"', src))))[:170],
    ",".join(sorted(set(re.findall(r'raise\s+([A-Za-z_][A-Za-z0-9_]*)', src)))))))

safe("d9", "policy exports", lambda: (True, ",".join(sorted(
    n for n in dir(policy) if not n.startswith("_") and callable(getattr(policy, n, None))))[:280]))

_tm = None
_tm_dotted = ""
try:
    import openminion as _om2
    _tm = getattr(_om2, "TaskManager", None)
    if _tm is not None:
        _tm_dotted = "openminion.TaskManager"
except Exception:
    _tm = None

if _tm is None:
    _starts = []
    _d = os.path.dirname(policy_path) if policy_path else ""
    while _d and os.path.basename(_d) != "task":
        _nd = os.path.dirname(_d)
        if _nd == _d:
            break
        _d = _nd
    if _d and os.path.basename(_d) == "task":
        _starts.append(_d)
    if policy_path:
        _starts.append(os.path.dirname(policy_path))
    try:
        _tp = find_class_file("TaskManager", _starts)
    except Exception:
        _tp = None
    if _tp:
        try:
            _dd = dotted_for_path(_tp)
            _mod = importlib.import_module(_dd)
            _tm = getattr(_mod, "TaskManager")
            _tm_dotted = _dd
        except Exception:
            _tm = None


def _d10():
    if _tm is None:
        return False, "TaskManager not found"
    try:
        isig = str(inspect.signature(_tm.__init__))
    except Exception as exc:
        isig = "ERR " + str(exc)
    meths = sorted(n for n in dir(_tm) if not n.startswith("_"))
    return True, "TM=%s init=%s methods=%s" % (_tm_dotted, isig, ",".join(meths)[:150])


safe("d10", "TaskManager class", _d10)


def _d11():
    if _tm is None:
        return False, "TaskManager not found"
    parts = []
    for n in ("create_task", "add_task", "new_task", "get_task", "update_task_metadata",
              "mutate_task_metadata", "save_checkpoint", "get_latest_checkpoint", "list_tasks"):
        f = getattr(_tm, n, None)
        if f is None:
            continue
        try:
            parts.append(n + str(inspect.signature(f)))
        except Exception:
            parts.append(n + "?")
    return True, "; ".join(parts)[:280]


safe("d11", "TaskManager method signatures", _d11)


def _d12():
    start = []
    d = os.path.dirname(policy_path) if policy_path else ""
    while d and os.path.basename(d) != "task":
        nd = os.path.dirname(d)
        if nd == d:
            break
        d = nd
    if d and os.path.basename(d) == "task":
        start.append(d)
    out = []
    walk = os.walk(start[0]) if start else []
    for dp, dn, fns in walk:
        dn[:] = [x for x in dn if x != "__pycache__"]
        for fn in fns:
            if not fn.endswith(".py"):
                continue
            p = os.path.join(dp, fn)
            try:
                t = open(p, encoding="utf-8", errors="replace").read()
            except Exception:
                continue
            for m in re.finditer(r"^class\s+(\w+)\b", t, re.M):
                cname = m.group(1)
                if "Repository" in cname or "Store" in cname:
                    meths = sorted(set(re.findall(r"^\s+def\s+(\w+)", t, re.M)))
                    rel = [x for x in meths if "metadata" in x or "mutate" in x or "checkpoint" in x]
                    out.append("%s:%s" % (cname, ",".join(rel)))
    return True, " | ".join(out)[:280]


safe("d12", "repository classes", _d12)


def _d13():
    out = []
    for rel in ("openminion/modules/task/runtime/lifecycle_models.py",
                "modules/task/runtime/lifecycle_models.py",
                "openminion/task/runtime/lifecycle_models.py"):
        m, d, p = imp_rel(rel)
        if m is None:
            continue
        for cname in dir(m):
            obj = getattr(m, cname)
            if inspect.isclass(obj) and cname.startswith("Task"):
                fields = getattr(obj, "__dataclass_fields__", None)
                if fields:
                    out.append("%s(%s)" % (cname, ",".join(list(fields.keys()))))
    return True, " | ".join(out)[:280]


safe("d13", "task record models", _d13)
sys.stdout.write("DONE\n")
sys.stdout.flush()
