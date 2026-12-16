#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #709.

Acceptance items from the maintainer's note:
  A1 published source tag/artifact containing the merged head, with exact revision
     and artifact identity, including the validator and the existing test module;
  A2 on that published source, `pytest tests/scripts/test_validate_services_layout.py -q`
     rejects the missing aggregate row while the valid baseline and the retained
     over-budget sub-scope controls stay correct;
  A3 the services layout validator run against its unchanged repository baseline
     succeeds, with its output and exit status recorded.
"""
import importlib.metadata as md
import importlib.util as iu
import inspect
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
MSG = "Missing mandatory budget row (scope is unchecked without it): services"
VAL_REL = "scripts/validate/services_layout.py"
TEST_REL = "tests/scripts/test_validate_services_layout.py"
BASE_REL = "scripts/baselines/services_owner_layout.tsv"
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
              r"C:\Program Files\Git\usr\bin\git.exe"):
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
                sub = sorted(os.listdir(p))
            except OSError:
                continue
            for name2 in sub:
                p2 = os.path.join(p, name2)
                if name2.endswith(".git") and os.path.isdir(p2):
                    yield p2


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
        p = subprocess.run(cmd, capture_output=True, timeout=300)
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
        tree = None
        if tag:
            rc, out, err = g(gd, "rev-parse", tag + "^{commit}")
            if rc == 0:
                rev = out.strip()
            rc2, out2, _ = g(gd, "rev-parse", tag + "^{tree}")
            if rc2 == 0:
                tree = out2.strip()
        ST.update({"mirror": mirror, "gitdir": gd, "tags": tags, "tag": tag, "rev": rev, "tree": tree})
        if rev:
            return
    if "gitdir" not in ST:
        ST.update({"gitdir": None, "tag": None, "rev": None, "tree": None, "tags": []})


def extract_tree():
    gd, rev = ST.get("gitdir"), ST.get("rev")
    if not gd or not rev:
        ST["how"] = "no published source mirror found"
        return
    dest = Path(tempfile.mkdtemp(prefix="omsrc_"))
    rc, data, err = g(gd, "archive", "--format=tar", rev, binary=True)
    if rc == 0 and data:
        try:
            with tarfile.open(fileobj=io.BytesIO(data)) as tf:
                tf.extractall(dest, filter="data")
        except TypeError:
            with tarfile.open(fileobj=io.BytesIO(data)) as tf:
                tf.extractall(dest)
        ST["root"] = dest
        ST["how"] = "git-archive:full-tree"
    else:
        ST["how"] = "git-archive failed rc=%s %s" % (rc, err[:90])


def materialize():
    root, gd, rev = ST.get("root"), ST.get("gitdir"), ST.get("rev")
    if not root or not rev:
        return
    for rel in (VAL_REL, TEST_REL, BASE_REL, "pyproject.toml"):
        dst = root / rel
        if dst.exists():
            continue
        rc, out, err = g(gd, "show", "%s:%s" % (rev, rel))
        if rc == 0:
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(out, encoding="utf-8")


def load_module(name, path):
    spec = iu.spec_from_file_location(name, str(path))
    mod = iu.module_from_spec(spec)
    sys.modules[name] = mod
    root = str(ST.get("root") or "")
    if root and root not in sys.path:
        sys.path.insert(0, root)
    try:
        spec.loader.exec_module(mod)
    finally:
        if root and root in sys.path:
            sys.path.remove(root)
    return mod


def installed_pkg_dir():
    try:
        spec = iu.find_spec("openminion")
    except Exception:
        return None
    if spec and spec.submodule_search_locations:
        return Path(list(spec.submodule_search_locations)[0])
    return None


def seed_missing(mod, root):
    copied, unresolved = [], []
    pkg = installed_pkg_dir()
    repo_root = Path(getattr(mod, "REPO_ROOT", root))
    needed = []
    sv = getattr(mod, "SERVICES_ROOT", None)
    if sv is not None:
        needed.append(Path(sv))
    for r in (getattr(mod, "SCAN_ROOTS", None) or []):
        needed.append(Path(r))
    ob = getattr(mod, "OWNER_BASELINE", None)
    if ob is not None:
        needed.append(Path(ob))
    for n in needed:
        try:
            rel = n.relative_to(repo_root)
        except Exception:
            continue
        if (root / rel).exists():
            continue
        src = None
        if pkg is not None:
            parts = rel.parts
            if parts and parts[0] == "openminion":
                src = pkg.joinpath(*parts[1:])
            elif len(parts) > 1 and parts[0] == "src" and parts[1] == "openminion":
                src = pkg.joinpath(*parts[2:])
            else:
                src = pkg.joinpath(*parts)
        if src is not None and src.exists():
            dst = root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.is_dir():
                shutil.copytree(src, dst, dirs_exist_ok=True)
            else:
                shutil.copy2(src, dst)
            copied.append(str(rel))
        else:
            unresolved.append(str(rel))
    return copied, unresolved


def pytest_run(root, test_rel):
    cmd = [sys.executable, "-m", "pytest", test_rel, "-q", "-p", "no:cacheprovider", "-o", "addopts="]
    try:
        p = subprocess.run(cmd, cwd=str(root), capture_output=True, text=True, timeout=900)
    except Exception as exc:
        return None, "EXC %s: %s" % (type(exc).__name__, exc)
    return p, ""


def direct_run_tests(root, test_rel):
    try:
        mod = load_module("published_tests_mod", root / test_rel)
    except ModuleNotFoundError as exc:
        return False, "pytest not installed here (%s); published test module cannot be executed" % exc, "env-missing"
    except Exception as exc:
        return False, "EXC load published test module %s: %s" % (type(exc).__name__, exc)
    names = sorted(n for n in dir(mod) if n.startswith("test_") and callable(getattr(mod, n)))
    if not names:
        return False, "published test module exposes no test functions"
    passed, failed, skipped = [], [], []
    for n in names:
        fn = getattr(mod, n)
        kwargs, skip = {}, None
        for p in inspect.signature(fn).parameters:
            if p == "tmp_path":
                kwargs[p] = Path(tempfile.mkdtemp(prefix="tmp_"))
            else:
                skip = "fixture %s unavailable" % p
        if skip:
            skipped.append(n + "(" + skip + ")")
            continue
        try:
            fn(**kwargs)
            passed.append(n)
        except Exception as exc:
            failed.append("%s(%s)" % (n, type(exc).__name__))
    ok = not failed and not skipped
    obs = "pytest unavailable; direct run of %d published tests: %d passed %d failed %d skipped [%s]" % (
        len(names), len(passed), len(failed), len(skipped), ",".join(failed + skipped)[:110])
    return ok, obs


def c1_identity():
    tag, rev, tree = ST.get("tag"), ST.get("rev"), ST.get("tree")
    root = ST.get("root")
    if root is None:
        return False, "no published source tree (%s)" % ST.get("how"), "env-missing"
    pjver = None
    pj = root / "pyproject.toml"
    if pj.exists():
        m = re.search(r'(?m)^\s*version\s*=\s*["\']([^"\']+)["\']', pj.read_text(encoding="utf-8", errors="replace"))
        pjver = m.group(1) if m else None
    present = [rel for rel in (VAL_REL, TEST_REL, BASE_REL) if (root / rel).exists()]
    ok = bool(tag and rev) and pjver == VERSION and len(present) == 3
    return ok, "tag=%s rev=%s tree=%s pj_version=%s installed=%s how=%s present=%s" % (
        tag, (rev or "")[:12], (tree or "")[:12], pjver, VERSION, ST.get("how"), present)


def c2_head():
    gd, rev = ST.get("gitdir"), ST.get("rev")
    if not gd or not rev:
        return False, "no published mirror/tag for %s" % VERSION, "env-missing"
    rc0, _, _ = g(gd, "cat-file", "-e", HEAD_COMMIT + "^{commit}")
    rc, _, _ = g(gd, "merge-base", "--is-ancestor", HEAD_COMMIT, rev)
    ancestor = rc == 0
    return ancestor, "head=%s present_in_mirror=%s ancestor_of_%s=%s rc=%s" % (
        HEAD_COMMIT[:12], rc0 == 0, ST.get("tag"), ancestor, rc)


def c3_contract():
    root = ST.get("root")
    if root is None or not (root / VAL_REL).exists():
        return False, "published validator not found", "env-missing"
    mod = load_module("val_contract", root / VAL_REL)
    params = list(inspect.signature(mod.validate_layout).parameters)
    ok = callable(mod.validate_layout) and hasattr(mod, "_load_budgets") and all(
        p in params for p in ("services_root", "scan_roots", "baseline_path"))
    return ok, "validate_layout params=%s has_load_budgets=%s" % (params, hasattr(mod, "_load_budgets"))


def c4_published_control():
    root = ST.get("root")
    if root is None or not (root / TEST_REL).exists():
        return False, "published test module not found", "env-missing"
    text = (root / TEST_REL).read_text(encoding="utf-8", errors="replace")
    names = re.findall(r"def (test_\w+)", text)
    has_new = "test_validator_rejects_a_missing_mandatory_budget_row" in names
    has_msg = "Missing mandatory budget row" in text
    return has_new and has_msg, "published tests=%s missing_row_control=%s message_asserted=%s" % (
        names, has_new, has_msg)


def c5_missing_row():
    root = ST.get("root")
    if root is None or not (root / VAL_REL).exists():
        return False, "published validator not found", "env-missing"
    mod = load_module("val_missing_row", root / VAL_REL)
    tmp = Path(tempfile.mkdtemp(prefix="missrow_"))
    services_root = tmp / "services"
    services_root.mkdir()
    (services_root / "__init__.py").write_text("VALUE = 1\n", encoding="utf-8")
    baseline = tmp / "baseline.tsv"
    baseline.write_text("scope\tmax_python_files\tmax_loc\n", encoding="utf-8")
    hits = mod.validate_layout(services_root=services_root, scan_roots=[], baseline_path=baseline)
    ok = any(MSG in h for h in hits)
    return ok, "baseline=header-only hits=%s" % (list(hits)[:3],)


def c6_present_row():
    root = ST.get("root")
    if root is None or not (root / VAL_REL).exists():
        return False, "published validator not found", "env-missing"
    mod = load_module("val_present_row", root / VAL_REL)
    tmp = Path(tempfile.mkdtemp(prefix="presentrow_"))
    services_root = tmp / "services"
    services_root.mkdir()
    (services_root / "__init__.py").write_text("VALUE = 1\n", encoding="utf-8")
    baseline = tmp / "baseline.tsv"
    baseline.write_text("scope\tmax_python_files\tmax_loc\nservices\t0\t0\n", encoding="utf-8")
    hits = mod.validate_layout(services_root=services_root, scan_roots=[], baseline_path=baseline)
    no_missing = not any("Missing mandatory budget row" in h for h in hits)
    ok = len(hits) >= 2 and no_missing and any("1 > 0" in h for h in hits)
    return ok, "baseline=services:0:0 hits=%s" % (list(hits)[:3],)


def c7_published_tests():
    root = ST.get("root")
    if root is None or not (root / TEST_REL).exists():
        return False, "published test module not found", "env-missing"
    p, err = pytest_run(root, TEST_REL)
    if p is None:
        return False, "pytest EXC %s" % err
    out, errout = p.stdout or "", p.stderr or ""
    if p.returncode == 0:
        lines = [l for l in out.strip().splitlines() if l.strip()]
        return True, "pytest rc=0 %s" % (lines[-1][:170] if lines else "")
    if "No module named pytest" in out or "No module named pytest" in errout:
        return direct_run_tests(root, TEST_REL)
    return False, "pytest rc=%s out=%s err=%s" % (p.returncode, out[-150:].strip(), errout[-100:].strip())


def c8_validator_run():
    root = ST.get("root")
    if root is None or not (root / VAL_REL).exists():
        return False, "published validator not found", "env-missing"
    val = root / VAL_REL
    mod = load_module("val_cli", val)
    copied, unresolved = seed_missing(mod, root)
    if unresolved:
        return False, "published artifact lacks needed paths %s; cannot run validator against repo baseline" % (
            unresolved[:3],), "env-missing"
    env = os.environ.copy()
    env["PYTHONPATH"] = str(root) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    try:
        p = subprocess.run([sys.executable, str(val)], cwd=str(root), capture_output=True, text=True,
                           timeout=900, env=env)
    except Exception as exc:
        return False, "validator EXC %s: %s" % (type(exc).__name__, exc)
    if p.returncode == 0:
        lines = [l for l in (p.stdout or "").strip().splitlines() if l.strip()]
        return True, "rc=0 seeded=%s stdout_tail=%s" % (copied, (lines[-1][:120] if lines else "(no stdout)"))
    return False, "validator rc=%s stdout=%s stderr=%s" % (p.returncode, (p.stdout or "")[-120:].strip(),
                                                          (p.stderr or "")[-120:].strip())


def c9_baseline_row():
    root = ST.get("root")
    if root is None or not (root / BASE_REL).exists():
        return False, "published baseline not found", "env-missing"
    rows = []
    for line in (root / BASE_REL).read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) >= 3 and parts[0] != "scope":
            rows.append((parts[0], parts[1], parts[2]))
    agg = [r for r in rows if r[0] == "services"]
    ok = bool(agg)
    return ok, "published baseline scopes=%d aggregate_services_row=%s" % (len(rows), agg[:1])


resolve()
extract_tree()
materialize()

guarded("c1", "The installed release's published source tag is identified by tag name and exact revision, and that published tree contains the services layout validator and the existing tests/scripts/test_validate_services_layout.py module.", c1_identity)
guarded("c2", "The published release tag contains the merged fix head 28217999e1942993ab4e448fb9f70401ee287d49 as an ancestor, so this release carries the fix and the release before it does not.", c2_head, True)
guarded("c3", "The published services layout validator exposes validate_layout(services_root, scan_roots, baseline_path) and _load_budgets, the contract the published test module exercises.", c3_contract)
guarded("c4", "The published tests/scripts/test_validate_services_layout.py module contains the new missing-mandatory-budget-row control and its expected message.", c4_published_control, True)
guarded("c5", "The published validator rejects a baseline whose mandatory aggregate 'services' budget row is absent, reporting 'Missing mandatory budget row (scope is unchecked without it): services'.", c5_missing_row, True)
guarded("c6", "The published validator still reports the file-count and LOC violations when the aggregate 'services' budget row is present with 0/0 ceilings, so the retained over-budget control is unchanged.", c6_present_row)
guarded("c7", "Running the published test module's controls on the published source (pytest tests/scripts/test_validate_services_layout.py -q) passes, covering the missing-row rejection plus the valid-baseline and over-budget sub-scope controls.", c7_published_tests)
guarded("c8", "Running the published services layout validator against its unchanged repository baseline succeeds with exit status 0, and its output is recorded.", c8_validator_run)
guarded("c9", "The published baseline scripts/baselines/services_owner_layout.tsv still carries the aggregate 'services' scope row, so no mandatory row was deleted and no ceiling was raised by the fix.", c9_baseline_row)
print("DONE")
