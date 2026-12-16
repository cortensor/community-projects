import importlib
import inspect
import json
import os
import re
import sys

import openminion

PKG_PARENT = os.path.dirname(os.path.dirname(os.path.abspath(openminion.__file__)))


def dotted(path):
    rel = os.path.relpath(os.path.abspath(path), PKG_PARENT)
    return rel[:-3].replace(os.sep, ".") if rel.endswith(".py") else rel.replace(os.sep, ".")


def emit(cid, claim, ok, observed, bug=False, scope="here"):
    sys.stdout.write("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": bool(ok),
        "observed": str(observed)[:280].replace("\n", " | "),
        "bug_specific": bool(bug), "scope": scope}) + "\n")
    sys.stdout.flush()


policy = importlib.import_module("openminion.modules.task.project.policy")
scope = policy.security_repair_child_scope
src = inspect.getsource(scope)

calls = re.findall(r"(?:manager|repo|lifecycle_repository|_lifecycle_repository)\.([a-zA-Z_]+)\(", src)
keys = re.findall(r'\["([a-zA-Z_]+)"\]', src)
raises = re.findall(r"raise\s+([A-Za-z_]+)", src)
funcs = re.findall(r"\b([a-z_][a-z0-9_]*)\(", src)
try:
    sig = str(inspect.signature(scope))
except Exception as exc:
    sig = "ERR" + str(exc)
summary = "sig=%s calls=%s keys=%s raises=%s mutate=%s update=%s" % (
    sig, ",".join(dict.fromkeys(calls)), ",".join(dict.fromkeys(keys)),
    ",".join(sorted(set(raises))), "mutate_task_metadata" in src, "update_task_metadata" in src)
emit("a1", "scope API surface", True, summary)

tm_path = None
for dp, dn, fns in os.walk(os.path.dirname(os.path.abspath(openminion.__file__))):
    dn[:] = [x for x in dn if x != "__pycache__"]
    for fn in fns:
        if fn.endswith(".py"):
            p = os.path.join(dp, fn)
            try:
                t = open(p, encoding="utf-8", errors="replace").read()
            except Exception:
                continue
            if re.search(r"^class\s+TaskManager\b", t, re.M):
                tm_path = p
                break
    if tm_path:
        break
info = "no TaskManager"
if tm_path:
    mod = importlib.import_module(dotted(tm_path))
    TM = getattr(mod, "TaskManager")
    try:
        isig = str(inspect.signature(TM.__init__))
    except Exception as exc:
        isig = "ERR" + str(exc)
    wanted = ("create_task", "add_task", "get_task", "update_task_metadata",
              "mutate_task_metadata", "save_checkpoint", "get_latest_checkpoint", "list_tasks")
    parts = []
    for n in wanted:
        f = getattr(TM, n, None)
        if f is None:
            continue
        try:
            parts.append(n + str(inspect.signature(f)).replace("self, ", "").replace("(self)", "()"))
        except Exception:
            parts.append(n + "?")
    others = [n for n in dir(TM) if not n.startswith("_") and "task" in n and n not in wanted]
    info = "path=%s init=%s meths=%s others=%s" % (dotted(tm_path), isig, ";".join(parts), ",".join(others)[:60])
emit("a2", "TaskManager API surface", True, info)
sys.stdout.write("DONE\n")
sys.stdout.flush()
