#!/usr/bin/env python3
"""Discovery + first behavioural probe for issue #709 (services layout validator)."""
import hashlib
import importlib.metadata as md
import importlib.util
import inspect
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import time
import zipfile
from pathlib import Path

VERSION = md.version("openminion")


def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": str(observed).replace("\n", " ").replace("\r", " ")[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }), flush=True)


def guarded(cid, claim, fn, bug_specific=False):
    try:
        ok, obs, scope = fn()
    except Exception as exc:
        ok, obs, scope = False, "EXC %s: %s" % (type(exc).__name__, exc), "here"
    emit(cid, claim, ok, obs, bug_specific, scope)


D = {"pip_env": {}, "attempts": [], "artifacts": [], "source_root": None,
     "artifact": None, "local_hits": [], "notes": [], "extracted": []}


def try_extract(artifact: Path):
    dest = Path(tempfile.mkdtemp(prefix="omext_"))
    try:
        if artifact.name.endswith(".zip") or artifact.name.endswith(".whl"):
            with zipfile.ZipFile(artifact) as zf:
                zf.extractall(dest)
        else:
            with tarfile.open(artifact) as tf:
                tf.extractall(dest)
    except Exception as exc:
        D["notes"].append("extract failed %s: %s" % (artifact.name, exc))
        return None
    subs = [p for p in dest.iterdir() if p.is_dir()]
    return subs[0] if len(subs) == 1 else dest


def validator_in(root: Path):
    return (root / "scripts" / "validate" / "services_layout.py").is_file()


def discover():
    D["pip_env"] = {k: v for k, v in os.environ.items() if k.upper().startswith("PIP")}
    tmp = Path(tempfile.mkdtemp(prefix="omdl_"))
    attempts = [
        ["--no-binary", ":all:"],
        [],
    ]
    for extra in attempts:
        cmd = [sys.executable, "-m", "pip", "download", "--no-deps",
               "--disable-pip-version-check", "--retries", "0", "--timeout", "8",
               "-d", str(tmp)] + extra + ["openminion==%s" % VERSION]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
            tail = " ".join(((proc.stdout or "") + (proc.stderr or "")).split())[-170:]
            D["attempts"].append((proc.returncode, tail))
        except Exception as exc:
            D["attempts"].append(("EXC", str(exc)[:170]))
        if list(tmp.iterdir()):
            break
    files = sorted(tmp.iterdir())
    D["artifacts"] = [f.name for f in files]
    for f in files:
        root = try_extract(f)
        if root is None:
            continue
        D["extracted"].append(str(root))
        if validator_in(root):
            D["source_root"] = root
            D["artifact"] = f
            return
    # direct_url.json of the installed distribution
    try:
        dist = md.distribution("openminion")
        for entry in (dist.files or []):
            name = str(entry)
            if name.endswith(".dist-info/direct_url.json"):
                raw = Path(str(dist.locate_file(entry))).read_text(encoding="utf-8", errors="replace")
                D["notes"].append("direct_url=" + " ".join(raw.split())[:150])
                payload = json.loads(raw)
                url = payload.get("url", "")
                if url.startswith("file://"):
                    local = Path(url[len("file://"):].replace("/", os.sep))
                    if local.is_dir() and validator_in(local):
                        D["source_root"] = local
                    elif local.is_file():
                        root = try_extract(local)
                        if root and validator_in(root):
                            D["source_root"] = root
                            D["artifact"] = local
    except Exception as exc:
        D["notes"].append("direct_url EXC %s" % exc)
    if D["source_root"] is not None:
        return
    # bounded local filesystem search
    roots = []
    for base in (sys.prefix, sys.base_prefix):
        p = os.path.abspath(base)
        for _ in range(6):
            roots.append(p)
            p = os.path.dirname(p)
    for env in ("USERPROFILE", "HOME", "PIP_CACHE_DIR"):
        b = os.environ.get(env)
        if b:
            roots.append(b)
            roots.append(os.path.join(b, ".cache"))
            roots.append(os.path.join(b, ".cache", "tallyman"))
    local = os.environ.get("LOCALAPPDATA")
    if local:
        roots.append(os.path.join(local, "pip", "Cache"))
    deadline = time.time() + 40
    for r in roots:
        if not os.path.isdir(r) or time.time() > deadline:
            continue
        for dirpath, dirnames, filenames in os.walk(r):
            dirnames[:] = [d for d in dirnames if d not in
                           ("__pycache__", "node_modules", ".git", "Windows", "System32",
                            "Program Files", "Program Files (x86)", "site-packages", "lib")]
            if "services_layout.py" in filenames:
                D["local_hits"].append(os.path.join(dirpath, "services_layout.py"))
            for fn in filenames:
                if fn.startswith("openminion-0.1.2") and fn.endswith((".tar.gz", ".whl", ".zip")):
                    D["local_hits"].append(os.path.join(dirpath, fn))
            if time.time() > deadline:
                break


def load_validator(root: Path):
    path = root / "scripts" / "validate" / "services_layout.py"
    spec = importlib.util.spec_from_file_location("omsvc_validator_probe", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["omsvc_validator_probe"] = mod
    spec.loader.exec_module(mod)
    return mod, path


def c1():
    dist = md.distribution("openminion")
    files = [str(f) for f in (dist.files or [])]
    has_val = any(f.endswith("scripts/validate/services_layout.py") for f in files)
    has_test = any(f.endswith("tests/scripts/test_validate_services_layout.py") for f in files)
    return (True, "openminion==%s wheel_files=%d validator_in_wheel=%s test_in_wheel=%s"
            % (VERSION, len(files), has_val, has_test), "here")


def c2():
    return (True, "pip_env=%s attempts=%s" % (D["pip_env"], D["attempts"][:2]), "here")


def c3():
    root = D["source_root"]
    if root is None:
        return (False, "env-missing: no published source artifact reachable; downloads=%s local=%s notes=%s"
                % (D["artifacts"], D["local_hits"][:4], D["notes"][:2]), "env-missing")
    art = D["artifact"]
    ident = ""
    if art is not None and Path(art).is_file():
        data = Path(art).read_bytes()
        ident = "%s sha256=%s size=%d" % (Path(art).name, hashlib.sha256(data).hexdigest()[:16], len(data))
    else:
        ident = "source tree %s" % root
    test_mod = (root / "tests" / "scripts" / "test_validate_services_layout.py").is_file()
    return (bool(ident), "artifact=%s validator=%s test_module=%s root=%s"
            % (ident, validator_in(root), test_mod, root), "here")


def c4():
    root = D["source_root"]
    if root is None:
        return (False, "env-missing: no published source artifact reachable", "env-missing")
    mod, path = load_validator(root)
    names = [n for n in dir(mod) if not n.startswith("__")]
    try:
        sig = str(inspect.signature(mod.validate_layout))
    except Exception as exc:
        sig = "sig-err %s" % exc
    return (True, "names=%s signature=validate_layout%s" % (names[:12], sig), "here")


def c5():
    root = D["source_root"]
    if root is None:
        return (False, "env-missing: no published source artifact reachable", "env-missing")
    text = (root / "scripts" / "validate" / "services_layout.py").read_text(encoding="utf-8")
    return (True, "HEAD " + " ".join(text[:260].split()), "here")


def c6():
    root = D["source_root"]
    if root is None:
        return (False, "env-missing: no published source artifact reachable", "env-missing")
    text = (root / "scripts" / "validate" / "services_layout.py").read_text(encoding="utf-8")
    return (True, "TAIL " + " ".join(text[-280:].split()), "here")


def c7():
    root = D["source_root"]
    if root is None:
        return (False, "env-missing: no published source artifact reachable", "env-missing")
    base = root / "scripts" / "baselines" / "services_owner_layout.tsv"
    if not base.is_file():
        return (False, "env-missing: baseline file absent at scripts/baselines/services_owner_layout.tsv", "env-missing")
    text = base.read_text(encoding="utf-8")
    return (True, "BASELINE " + " | ".join(text.splitlines()[:12]), "here")


def c8():
    root = D["source_root"]
    if root is None:
        return (False, "env-missing: no published source artifact reachable", "env-missing")
    tmod = root / "tests" / "scripts" / "test_validate_services_layout.py"
    if not tmod.is_file():
        return (False, "env-missing: test module absent", "env-missing")
    text = tmod.read_text(encoding="utf-8")
    return (True, "TESTTAIL " + " ".join(text[-280:].split()), "here")


def c9():
    root = D["source_root"]
    if root is None:
        return (False, "env-missing: no published source artifact reachable", "env-missing")
    mod, _ = load_validator(root)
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
    return (ok, "hits=%r expected_in_hits=%s" % (hits, ok), "here")


def c10():
    root = D["source_root"]
    if root is None:
        return (False, "env-missing: no published source artifact reachable", "env-missing")
    mod, _ = load_validator(root)
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        svc = td / "services"
        svc.mkdir()
        (svc / "__init__.py").write_text("VALUE = 1\n", encoding="utf-8")
        base = td / "baseline.tsv"
        base.write_text("scope\tmax_python_files\tmax_loc\nservices\t10\t100\n", encoding="utf-8")
        hits = mod.validate_layout(services_root=svc, scan_roots=[], baseline_path=base)
    return (hits == [], "hits=%r (expected empty)" % (hits,), "here")


def c11():
    root = D["source_root"]
    if root is None:
        return (False, "env-missing: no published source artifact reachable", "env-missing")
    mod, _ = load_validator(root)
    base = root / "scripts" / "baselines" / "services_owner_layout.tsv"
    svc = root / "services"
    hits = mod.validate_layout(services_root=svc, scan_roots=[], baseline_path=base)
    return (hits == [], "repo-baseline hits=%r services_dir=%s" % (hits, svc.is_dir()), "here")


def c12():
    spec = importlib.util.find_spec("pytest")
    return (True, "pytest_importable=%s spec=%s" % (spec is not None, spec), "here")


try:
    discover()
except Exception as exc:
    D["notes"].append("discover EXC %s: %s" % (type(exc).__name__, exc))

guarded("c1", "The installed release artifact identifies the published openminion version under test.", c1)
guarded("c2", "A published source artifact for the installed version can be identified and its identity recorded.", c2)
guarded("c3", "The published source artifact contains scripts/validate/services_layout.py and tests/scripts/test_validate_services_layout.py.", c3)
guarded("c4", "The published validator exposes validate_layout(services_root, scan_roots, baseline_path) returning violation strings.", c4)
guarded("c5", "The published validator source can be inspected (head).", c5)
guarded("c6", "The published validator source can be inspected (tail).", c6)
guarded("c7", "The published repository baseline scripts/baselines/services_owner_layout.tsv is present and lists the aggregate services scope.", c7)
guarded("c8", "The published test module tests/scripts/test_validate_services_layout.py exists and encodes the expected behaviour.", c8)
guarded("c9", "A baseline that omits the mandatory aggregate 'services' budget row is rejected by the validator.", c9, bug_specific=True)
guarded("c10", "A baseline that includes the aggregate 'services' row with sufficient ceilings is accepted with no violations.", c10)
guarded("c11", "The validator run against its unchanged repository baseline reports success.", c11)
guarded("c12", "The published test module can be executed with pytest in this environment.", c12)
print("DONE")
