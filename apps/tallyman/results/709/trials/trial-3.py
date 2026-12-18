#!/usr/bin/env python3
"""Trial 3: resolve the published source tag for the installed release and read the validator contract."""
import hashlib
import importlib.metadata as md
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

VERSION = md.version("openminion")
HEAD_COMMIT = "28217999e1942993ab4e448fb9f70401ee287d49"
ST = {}


def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": bool(ok),
        "observed": str(observed).replace("\n", " ").replace("\r", " ")[:300],
        "bug_specific": bool(bug_specific), "scope": scope,
    }), flush=True)


def guarded(cid, claim, fn, bug_specific=False):
    try:
        res = fn()
        ok, obs = res[0], res[1]
        scope = res[2] if len(res) > 2 else "here"
    except Exception as exc:
        ok, obs, scope = False, "EXC %s: %s" % (type(exc).__name__, exc), "here"
    emit(cid, claim, ok, obs, bug_specific, scope)


def git_exe():
    p = shutil.which("git")
    if p:
        return p
    for c in (r"C:\Program Files\Git\cmd\git.exe", r"C:\Program Files\Git\bin\git.exe",
              r"C:\Program Files (x86)\Git\cmd\git.exe", r"C:\Program Files\Git\usr\bin\git.exe"):
        if os.path.isfile(c):
            return c
    return None


GIT = git_exe()


def find_mirrors():
    seen = set()
    bases = []
    for env in ("USERPROFILE", "HOME"):
        b = os.environ.get(env)
        if b:
            bases.append(os.path.join(b, ".cache", "tallyman"))
            bases.append(os.path.join(b, ".cache"))
    bases.append(r"C:\Users\egori\.cache\tallyman")
    for b in bases:
        if not b or b in seen or not os.path.isdir(b):
            continue
        seen.add(b)
        try:
            names = sorted(os.listdir(b))
        except OSError:
            continue
        for name in names:
            p = os.path.join(b, name)
            if not os.path.isdir(p):
                continue
            if name.endswith(".git"):
                yield p
                continue
            try:
                for name2 in sorted(os.listdir(p)):
                    p2 = os.path.join(p, name2)
                    if name2.endswith(".git") and os.path.isdir(p2):
                        yield p2
            except OSError:
                pass


def gitdir_of(mirror):
    inner = os.path.join(mirror, ".git")
    if os.path.isdir(inner):
        return inner
    if os.path.isfile(os.path.join(mirror, "HEAD")):
        return mirror
    return None


def g(gitdir, *args, binary=False):
    cmd = [GIT, "--git-dir", gitdir] + list(args)
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=240)
    except Exception as exc:
        return 255, (b"" if binary else ""), str(exc)
    return p.returncode, (p.stdout if binary else p.stdout.decode("utf-8", "replace")), p.stderr.decode("utf-8", "replace")


def resolve():
    for mirror in find_mirrors():
        gd = gitdir_of(mirror)
        if not gd:
            continue
        rc, out, err = g(gd, "tag", "--list")
        if rc != 0:
            continue
        tags = [t.strip() for t in out.splitlines() if t.strip()]
        cands = [t for t in tags if t in (VERSION, "v" + VERSION) or t.endswith("/" + VERSION)
                 or t.endswith("-v" + VERSION) or t.endswith("-" + VERSION)]
        if not cands:
            cands = [t for t in tags if VERSION in t]
        tag = sorted(cands)[0] if cands else None
        rev = None
        if tag:
            rc, out, err = g(gd, "rev-parse", tag + "^{commit}")
            if rc == 0:
                rev = out.strip()
        ST.update({"mirror": mirror, "gitdir": gd, "tags": tags, "tag": tag, "rev": rev})
        if rev:
            return
    if "gitdir" not in ST:
        for mirror in find_mirrors():
            gd = gitdir_of(mirror)
            if gd:
                ST.update({"mirror": mirror, "gitdir": gd, "tags": [], "tag": None, "rev": None})
                return


def extract_tree():
    gd, rev = ST.get("gitdir"), ST.get("rev")
    if not gd or not rev:
        return
    dest = Path(tempfile.mkdtemp(prefix="omsrc_"))
    rc, out, err = g(gd, "ls-tree", "--name-only", rev)
    tops = set(out.split()) if rc == 0 else set()
    want = [t for t in ("scripts", "tests", "openminion", "pyproject.toml", "setup.py", "src") if t in tops]
    rc2, data, err2 = g(gd, "archive", "--format=tar", rev, *want, binary=True)
    if rc2 == 0 and data:
        with tarfile.open(fileobj=io.BytesIO(data)) as tf:
            tf.extractall(dest)
        ST["root"] = dest
        ST["how"] = "git-archive:" + ",".join(want)
        return
    ST["how"] = "archive-failed rc=%s err=%s tops=%s" % (rc2, err2[:80], sorted(tops)[:8])


def load_validator():
    root = ST.get("root")
    if root is None:
        return
    path = root / "scripts" / "validate" / "services_layout.py"
    if not path.is_file():
        return
    ST["validator_path"] = path
    ST["validator_text"] = path.read_text(encoding="utf-8", errors="replace")
    ST["validator_sha"] = hashlib.sha256(path.read_bytes()).hexdigest()
    spec = importlib.util.spec_from_file_location("omsvc_validator_probe", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["omsvc_validator_probe"] = mod
    spec.loader.exec_module(mod)
    ST["mod"] = mod


def c1():
    root = ST.get("root")
    pj = ""
    if root is not None:
        p = root / "pyproject.toml"
        if p.is_file():
            m = re.search(r'version\s*=\s*"([^"]+)"', p.read_text(encoding="utf-8", errors="replace"))
            pj = m.group(1) if m else "?"
    ok = bool(ST.get("rev"))
    return (ok, "git=%s tag=%s rev=%s tree_how=%s pj_ver=%s installed=%s" % (
        os.path.basename(GIT or "none"), ST.get("tag"), (ST.get("rev") or "-")[:12],
        ST.get("how", "-")[:40], pj, VERSION), "here")


def c2():
    gd, rev = ST.get("gitdir"), ST.get("rev")
    if not gd or not rev:
        return (False, "env-missing: no published source tag resolved", "env-missing")
    rc, _, err = g(gd, "merge-base", "--is-ancestor", HEAD_COMMIT, rev)
    rc2, tree, _ = g(gd, "rev-parse", rev + "^{tree}")
    return (rc == 0, "is_ancestor(rc=%d) tree=%s tags=%d head_present=%s" % (
        rc, tree.strip()[:12], len(ST.get("tags", [])), rc == 0), "here")


def c3():
    txt = ST.get("validator_text")
    if not txt:
        return (False, "env-missing: validator source not extracted", "env-missing")
    lines = [l.strip() for l in txt.splitlines()
             if re.search(r"^\s*(def |[A-Z_]+\s*=)|required|mandatory|Missing", l)]
    return (True, "SRC1 " + " | ".join(lines)[:290], "here")


def c4():
    txt = ST.get("validator_text")
    if not txt:
        return (False, "env-missing: validator source not extracted", "env-missing")
    lines = [l.strip() for l in txt.splitlines()
             if re.search(r"add_argument|argv|services_root|scan_roots|baseline_path|def main|__main__|exit", l)]
    return (True, "SRC2 " + " | ".join(lines)[:290], "here")


def c5():
    root = ST.get("root")
    if root is None:
        return (False, "env-missing: no source tree", "env-missing")
    base = root / "scripts" / "baselines" / "services_owner_layout.tsv"
    tmod = root / "tests" / "scripts" / "test_validate_services_layout.py"
    bt = base.read_text(encoding="utf-8", errors="replace") if base.is_file() else "NO_BASELINE"
    tn = re.findall(r"^def (\w+)", tmod.read_text(encoding="utf-8", errors="replace"), re.M) if tmod.is_file() else []
    return (base.is_file() and tmod.is_file(),
            "BASELINE %s | TESTS %s | pytest=%s" % (
                " ".join(bt.split())[:110], ",".join(tn)[:110],
                importlib.util.find_spec("pytest") is not None), "here")


def c6():
    mod = ST.get("mod")
    if mod is None:
        return (False, "env-missing: validator module not loadable", "env-missing")
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        svc = td / "services"
        svc.mkdir()
        (svc / "__init__.py").write_text("VALUE = 1\n", encoding="utf-8")
        base = td / "baseline.tsv"
        base.write_text("scope\tmax_python_files\tmax_loc\n", encoding="utf-8")
        hits = mod.validate_layout(services_root=svc, scan_roots=[], baseline_path=base)
    msg = "Missing mandatory budget row (scope is unchecked without it): services"
    ok = msg in hits
    return (ok, "hits=%s msg_present=%s" % (hits, ok), "here")


try:
    resolve()
    extract_tree()
    load_validator()
except Exception as exc:
    ST["fatal"] = "%s: %s" % (type(exc).__name__, exc)

guarded("c1", "A published source tag for the installed release is resolved and its exact revision recorded.", c1)
guarded("c2", "The published source tag contains the merged fix commit 28217999e1942993ab4e448fb9f70401ee287d49.", c2)
guarded("c3", "The published validator source defines the mandatory-budget contract.", c3)
guarded("c4", "The published validator source exposes its entry points and layout arguments.", c4)
guarded("c5", "The published source contains the repository baseline and the existing test module.", c5)
guarded("c6", "A baseline omitting the mandatory aggregate 'services' budget row is rejected by the validator.", c6, bug_specific=True)
print("DONE")
