#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #805 (memctl default config derivation).

Contract from the maintainer acceptance note:
  * fresh standalone / default-integrated / data-root-only memctl invocations
    must derive their documented default paths (no memory.yaml demanded),
  * explicit-argument and MEMCTL_CONFIG missing files, dangling defaults and
    malformed files must still fail WITHOUT creating a database,
  * a present config and a db override must retain their precedence,
  * record package version, selected roots/backend and cleanup outcome.
"""
from __future__ import annotations

import contextlib
import importlib.metadata as importlib_metadata
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

OM_HOME_ENV = "OPENMINION_HOME"
OM_DATA_ENV = "OPENMINION_DATA_ROOT"
MEMCTL_ENV = "MEMCTL_CONFIG"
DEFECT_MARKERS = ("config file not found", "FileNotFoundError")
DB_SUFFIXES = {".db", ".sqlite", ".sqlite3"}

RUNNER_HOME = Path(os.environ.get("HOME", tempfile.gettempdir()))
ROOT = Path(tempfile.mkdtemp(prefix="memctl805_"))
CMD = "search"
HAS_DB_FLAG = False


class EnvMissing(Exception):
    """Raised when a check cannot run in this environment."""


# --------------------------------------------------------------- utilities
def emit(cid, claim, passed, observed, bug_specific=False, scope="here"):
    payload = {
        "id": cid,
        "claim": claim,
        "pass": bool(passed),
        "observed": str(observed).replace("\n", " ").strip()[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }
    print("CHECK " + json.dumps(payload, ensure_ascii=False), flush=True)


def run_check(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        ok, obs = fn()
    except EnvMissing as exc:
        ok, obs, scope = False, "env-missing: %s" % exc, "env-missing"
    except Exception as exc:  # noqa: BLE001
        ok, obs = False, "EXCEPTION %s: %s" % (type(exc).__name__, exc)
    emit(cid, claim, ok, obs, bug_specific=bug_specific, scope=scope)


def cli_base():
    exe = shutil.which("memctl")
    if exe:
        return [exe]
    return [
        sys.executable,
        "-c",
        "import sys;from openminion.modules.memory.cli import main;sys.argv[0]='memctl';main()",
    ]


def run_cli(args, env, cwd, timeout=90):
    cmd = cli_base() + [str(a) for a in args]
    proc = subprocess.run(
        cmd,
        env=env,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        errors="replace",
        timeout=timeout,
    )
    out = (proc.stdout or "") + "\n" + (proc.stderr or "")
    return proc.returncode, out


def scenario_env(home, om_home=None, data_root=None, extra=None):
    env = {}
    for key, value in os.environ.items():
        if key.startswith("OPENMINION") or key.startswith("MEMCTL"):
            continue
        env[key] = value
    env["HOME"] = str(home)
    env["USERPROFILE"] = str(home)
    env.pop("XDG_CONFIG_HOME", None)
    if om_home is not None:
        env[OM_HOME_ENV] = str(om_home)
    if data_root is not None:
        env[OM_DATA_ENV] = str(data_root)
    if extra:
        env.update({str(k): str(v) for k, v in extra.items()})
    return env


@contextlib.contextmanager
def patched_env(home=None, om_home=None, data_root=None, memctl=None):
    saved = dict(os.environ)
    try:
        for key in list(os.environ):
            if key.startswith("OPENMINION") or key.startswith("MEMCTL"):
                del os.environ[key]
        if home is not None:
            os.environ["HOME"] = str(home)
            os.environ["USERPROFILE"] = str(home)
        if om_home is not None:
            os.environ[OM_HOME_ENV] = str(om_home)
        if data_root is not None:
            os.environ[OM_DATA_ENV] = str(data_root)
        if memctl is not None:
            os.environ[MEMCTL_ENV] = str(memctl)
        yield
    finally:
        os.environ.clear()
        os.environ.update(saved)


def fresh(name):
    path = ROOT / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def db_files(root):
    found = []
    if not root.exists():
        return found
    for item in sorted(root.rglob("*")):
        if not item.is_file():
            continue
        if item.suffix.lower() in DB_SUFFIXES or item.name.endswith(("-wal", "-shm")):
            found.append(item)
    return found


def snapshot(root):
    out = set()
    if root.exists():
        for item in root.rglob("*"):
            if item.is_file():
                out.add(str(item))
    return out


def defect_markers(out):
    return [m for m in DEFECT_MARKERS if m in out]


def cmd_args():
    return ["search", "probe"] if CMD == "search" else [CMD]


def is_usage_error(rc, out):
    if rc == 0:
        return False
    low = out.lower()
    return (
        "unrecognized arguments" in low
        or "invalid choice" in low
        or "no such option" in low
        or ("usage:" in low and rc == 2)
        or "unknown option" in low
    )


def run_cli_with_db(args, db_path, env, cwd):
    attempts = []
    if HAS_DB_FLAG:
        attempts.append(["--db", str(db_path)] + list(args))
        attempts.append(list(args) + ["--db", str(db_path)])
    best = (1, "", [])
    for attempt in attempts:
        rc, out = run_cli(attempt, env, cwd)
        best = (rc, out, attempt)
        if not is_usage_error(rc, out):
            return rc, out, attempt
    return best


# ------------------------------------------------------- config discovery
def yaml_text(version, store):
    lines = ["version: %d" % version, "memctl:", "  store:"]
    for key, value in store.items():
        if isinstance(value, dict):
            lines.append("    %s:" % key)
            for sub_key, sub_value in value.items():
                lines.append("      %s: '%s'" % (sub_key, sub_value))
        else:
            lines.append("    %s: '%s'" % (key, value))
    return "\n".join(lines) + "\n"


def resolved_store_path(cfg):
    store = getattr(cfg, "store", None)
    if store is None:
        return None
    value = getattr(store, "sqlite_path", None)
    if value is None:
        value = getattr(store, "db_path", None)
    return None if value is None else Path(value)


def build_config(home, target):
    """Build a memory config file that the installed parser accepts.

    Returns (config_path, resolved_sqlite_path, note).
    """
    from openminion.modules.memory.config import load_config

    targets = [
        target,
        home / ".openminion" / "custom-memory.db",
        home / "custom-memory.db",
    ]
    store_variants = [
        {"backend": "sqlite", "sqlite_path": "T"},
        {"backend": "sqlite", "db_path": "T"},
        {"backend": "sqlite", "path": "T"},
        {"backend": "sqlite", "database": "T"},
        {"backend": "sqlite", "sqlite": "T"},
        {"backend": "sqlite", "sqlite": {"path": "T"}},
    ]
    fallback = None
    notes = []
    for candidate_target in targets:
        for version in (1, 2):
            for variant in store_variants:
                store = {
                    key: (str(candidate_target) if val == "T" else val)
                    for key, val in variant.items()
                }
                if isinstance(store.get("sqlite"), dict):
                    store["sqlite"] = {
                        "path": str(candidate_target)
                    }
                path = home / "candidate-memory.yaml"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(yaml_text(version, store), encoding="utf-8")
                try:
                    with patched_env(home=home):
                        cfg = load_config(str(path), env=dict(os.environ))
                except Exception as exc:  # noqa: BLE001
                    notes.append("v%d/%s:%s" % (version, list(store)[1], type(exc).__name__))
                    continue
                resolved = resolved_store_path(cfg)
                notes.append("v%d/%s->%s" % (version, list(store)[1], resolved))
                if resolved is not None and Path(resolved) == Path(candidate_target):
                    return path, Path(resolved), "accepted v%d/%s" % (version, list(store)[1])
                if fallback is None:
                    fallback = (path, resolved, "loaded but store path not honoured")
    if fallback is not None:
        return fallback[0], fallback[1], fallback[2] + " | " + "; ".join(notes[:5])
    return None, None, "; ".join(notes[:8])


# ------------------------------------------------------------------ checks
def check_c1():
    """Fresh standalone layout: memctl must not abort on a missing memory.yaml."""
    home = fresh("c1_home")
    env = scenario_env(home)
    rc, out = run_cli(cmd_args(), env, home)
    dbs = db_files(home)
    markers = defect_markers(out)
    ok = (not markers) and bool(dbs)
    rel = [str(p.relative_to(home)) for p in dbs]
    return ok, "rc=%s db=%s markers=%s out=%s" % (rc, rel, markers, out.strip()[:110])


def check_c2():
    """Standalone default derivation is layout relative, not an absolute path."""
    rels = []
    for name in ("c2_home_a", "c2_home_b"):
        home = fresh(name)
        env = scenario_env(home)
        rc, out = run_cli(cmd_args(), env, home)
        dbs = db_files(home)
        if not dbs:
            return False, "no database created under %s rc=%s out=%s" % (name, rc, out.strip()[:100])
        rels.append(str(dbs[0].relative_to(home)))
    return rels[0] == rels[1], "relative store paths across two fresh HOMEs: %s" % rels


def check_c3():
    """SDK level: load_config() with no path must derive defaults, not raise."""
    from openminion.modules.memory.config import load_config

    home = fresh("c3_home")
    try:
        with patched_env(home=home):
            cfg = load_config(env=dict(os.environ))
    except Exception as exc:  # noqa: BLE001
        return False, "load_config() raised %s: %s" % (type(exc).__name__, str(exc)[:140])
    store = getattr(cfg, "store", None)
    backend = getattr(store, "backend", None)
    sqlite_path = getattr(store, "sqlite_path", None)
    ok = backend is not None and "sqlite" in str(backend).lower()
    if sqlite_path is not None and not str(sqlite_path).startswith(str(home)):
        ok = False
    return ok, "backend=%s sqlite_path=%s" % (backend, sqlite_path)


def check_c4():
    """Default-integrated layout (OPENMINION_HOME set): derive default store."""
    home = fresh("c4_home")
    om_home = home / ".openminion"
    om_home.mkdir(parents=True, exist_ok=True)
    env = scenario_env(home, om_home=om_home)
    rc, out = run_cli(cmd_args(), env, home)
    dbs = db_files(home)
    under = [p for p in dbs if om_home == p.parent or om_home in p.parents]
    markers = defect_markers(out)
    ok = (not markers) and bool(under)
    return ok, "rc=%s db=%s under_openminion_home=%s markers=%s" % (
        rc,
        [str(p.relative_to(home)) for p in dbs],
        [str(p.relative_to(home)) for p in under],
        markers,
    )


def check_c5():
    """Data-root-only layout: the store follows OPENMINION_DATA_ROOT, not HOME."""
    home = fresh("c5_home")
    data = fresh("c5_data")
    env = scenario_env(home, data_root=data)
    rc, out = run_cli(cmd_args(), env, home)
    home_dbs = db_files(home)
    data_dbs = db_files(data)
    markers = defect_markers(out)
    ok = (not markers) and bool(data_dbs) and not home_dbs
    return ok, "rc=%s data_root_dbs=%s home_dbs=%s markers=%s" % (
        rc,
        [str(p.relative_to(data)) for p in data_dbs],
        [str(p.relative_to(home)) for p in home_dbs],
        markers,
    )


def check_c6():
    """Explicit argument naming a missing config must still raise FileNotFoundError."""
    from openminion.modules.memory.config import load_config

    home = fresh("c6_home")
    missing = home / "absent-memory.yaml"
    try:
        with patched_env(home=home):
            load_config(str(missing), env=dict(os.environ))
    except FileNotFoundError as exc:
        return True, "FileNotFoundError as required: %s" % str(exc)[:120]
    except Exception as exc:  # noqa: BLE001
        return False, "wrong exception %s: %s" % (type(exc).__name__, str(exc)[:120])
    return False, "no exception raised for an explicitly named missing config"


def check_c7():
    """MEMCTL_CONFIG pointing at a missing file must fail without creating a db."""
    home = fresh("c7_home")
    missing = home / "absent-memory.yaml"
    env = scenario_env(home, extra={MEMCTL_ENV: str(missing)})
    rc, out = run_cli(cmd_args(), env, home)
    dbs = db_files(home)
    markers = defect_markers(out)
    ok = rc != 0 and not dbs
    return ok, "rc=%s db_created=%s markers=%s out=%s" % (rc, [str(p) for p in dbs], markers, out.strip()[:100])


def check_c8():
    """A malformed config file must fail without creating a database."""
    home = fresh("c8_home")
    bad = home / "memory.yaml"
    bad.write_text("version: [unclosed\nmemctl: {store:\n  backend: 'sqlite'\n", encoding="utf-8")
    env = scenario_env(home, extra={MEMCTL_ENV: str(bad)})
    rc, out = run_cli(cmd_args(), env, home)
    dbs = db_files(home)
    ok = rc != 0 and not dbs
    return ok, "rc=%s db_created=%s out=%s" % (rc, [str(p) for p in dbs], out.strip()[:120])


def check_c9():
    """A config with dangling defaults (no memctl section) must fail, creating no db."""
    home = fresh("c9_home")
    bad = home / "memory.yaml"
    bad.write_text("version: 1\n", encoding="utf-8")
    env = scenario_env(home, extra={MEMCTL_ENV: str(bad)})
    rc, out = run_cli(cmd_args(), env, home)
    dbs = db_files(home)
    ok = rc != 0 and not dbs
    return ok, "rc=%s db_created=%s out=%s" % (rc, [str(p) for p in dbs], out.strip()[:120])


def check_c10():
    """A config whose store path dangles must fail without creating a database."""
    home = fresh("c10_home")
    om_home = home / ".openminion"
    om_home.mkdir(parents=True, exist_ok=True)
    target = om_home / "dangling" / "memory.db"
    cfg_path, resolved, note = build_config(home, target)
    if cfg_path is None:
        return False, "no acceptable config could be built: %s" % note
    env = scenario_env(home, extra={MEMCTL_ENV: str(cfg_path)})
    rc, out = run_cli(cmd_args(), env, home)
    dbs = db_files(home)
    ok = rc != 0 and not dbs
    return ok, "rc=%s db_created=%s resolved=%s note=%s" % (rc, [str(p) for p in dbs], resolved, note)


def check_c11():
    """A present config retains precedence: its store is used, not the default."""
    home = fresh("c11_home")
    om_home = home / ".openminion"
    om_home.mkdir(parents=True, exist_ok=True)
    target = om_home / "custom-memory.db"
    cfg_path, resolved, note = build_config(home, target)
    if cfg_path is None:
        return False, "no acceptable config could be built: %s" % note
    env = scenario_env(home, extra={MEMCTL_ENV: str(cfg_path)})
    rc, out = run_cli(cmd_args(), env, home)
    dbs = db_files(home)
    markers = defect_markers(out)
    used = resolved is not None and resolved in dbs
    only_config = len(dbs) == 1 and used
    ok = (not markers) and only_config
    return ok, "rc=%s db=%s resolved=%s markers=%s note=%s" % (
        rc,
        [str(p.relative_to(home)) for p in dbs],
        resolved,
        markers,
        note,
    )


def check_c12():
    """A db override retains precedence over a present config."""
    if not HAS_DB_FLAG:
        raise EnvMissing("memctl --help exposes no --db option in this release")
    home = fresh("c12_home")
    om_home = home / ".openminion"
    om_home.mkdir(parents=True, exist_ok=True)
    target = om_home / "custom-memory.db"
    cfg_path, resolved, note = build_config(home, target)
    if cfg_path is None:
        return False, "no acceptable config could be built: %s" % note
    override = om_home / "override-memory.db"
    env = scenario_env(home, extra={MEMCTL_ENV: str(cfg_path)})
    rc, out, used_args = run_cli_with_db(cmd_args(), override, env, home)
    dbs = db_files(home)
    markers = defect_markers(out)
    ok = (
        (not markers)
        and override in dbs
        and (resolved is None or resolved not in dbs)
        and len(dbs) == 1
    )
    return ok, "rc=%s args=%s db=%s config_store=%s markers=%s" % (
        rc,
        used_args,
        [str(p.relative_to(home)) for p in dbs],
        resolved,
        markers,
    )


def check_c13():
    """Record package version, selected roots/backend and cleanup outcome."""
    version = importlib_metadata.version("openminion")
    from openminion.modules.memory.config import load_config

    home = fresh("c13_home")
    om_home = home / ".openminion"
    om_home.mkdir(parents=True, exist_ok=True)
    data = fresh("c13_data")
    try:
        with patched_env(home=home, om_home=om_home, data_root=data):
            cfg = load_config(env=dict(os.environ))
        store = getattr(cfg, "store", None)
        backend = getattr(store, "backend", None)
        sqlite_path = getattr(store, "sqlite_path", None)
    except Exception as exc:  # noqa: BLE001
        backend, sqlite_path = None, None
    scratch = fresh("c13_scratch")
    marker = scratch / "scratch.db"
    marker.write_text("x", encoding="utf-8")
    shutil.rmtree(scratch, ignore_errors=True)
    cleanup_ok = not scratch.exists()
    now = snapshot(RUNNER_HOME)
    stray = sorted(p for p in now - BASELINE if p not in [str(x) for x in snapshot(ROOT)])
    stray_db = [p for p in stray if Path(p).suffix.lower() in DB_SUFFIXES]
    ok = bool(version) and cleanup_ok and not stray_db
    return ok, "version=%s backend=%s sqlite_path=%s home=%s data_root=%s cleanup=%s stray_db=%s" % (
        version,
        backend,
        sqlite_path,
        home,
        data,
        cleanup_ok,
        stray_db,
    )


BASELINE = snapshot(RUNNER_HOME)


def discover():
    global CMD, HAS_DB_FLAG
    probe_home = fresh("probe_home")
    env = scenario_env(probe_home)
    rc, out = run_cli(["--help"], env, probe_home)
    HAS_DB_FLAG = "--db" in out
    for candidate in ("stats", "list", "count", "status", "info", "records", "search"):
        rc, out = run_cli([candidate, "--help"], env, probe_home)
        if rc == 0:
            CMD = candidate
            break
    else:
        CMD = "search"
    print("INFO cmd=%s has_db_flag=%s" % (CMD, HAS_DB_FLAG), flush=True)


def main():
    discover()
    run_check(
        "c1",
        "In a fresh standalone layout memctl derives its default memory configuration and store instead of aborting with FileNotFoundError for memory.yaml.",
        check_c1,
        bug_specific=True,
    )
    run_check(
        "c2",
        "The standalone default store path is derived from the layout (same relative path in two different fresh HOMEs), not hard-coded.",
        check_c2,
        bug_specific=True,
    )
    run_check(
        "c3",
        "The memory config API load_config() with no explicit path and no MEMCTL_CONFIG derives a default sqlite store in a fresh layout.",
        check_c3,
        bug_specific=True,
    )
    run_check(
        "c4",
        "With OPENMINION_HOME set, memctl derives the default store under that root instead of demanding memory.yaml.",
        check_c4,
    )
    run_check(
        "c5",
        "With only OPENMINION_DATA_ROOT set, memctl derives the default store under the data root and creates nothing under HOME.",
        check_c5,
    )
    run_check(
        "c6",
        "An explicitly named config file that does not exist still raises FileNotFoundError instead of silently using defaults.",
        check_c6,
    )
    run_check(
        "c7",
        "A MEMCTL_CONFIG path that does not exist still fails and creates no database.",
        check_c7,
    )
    run_check(
        "c8",
        "A malformed config file still fails and creates no database.",
        check_c8,
    )
    run_check(
        "c9",
        "A config with dangling defaults (missing memctl section) still fails and creates no database.",
        check_c9,
    )
    run_check(
        "c10",
        "A config whose store path dangles still fails and creates no database.",
        check_c10,
    )
    run_check(
        "c11",
        "A present config retains precedence: its store is used and the default store is not created.",
        check_c11,
    )
    run_check(
        "c12",
        "A db override retains precedence over a present config: only the overridden database is created.",
        check_c12,
    )
    run_check(
        "c13",
        "The release records its package version, the selected roots and sqlite backend, and leaves no stray database outside the scenario roots.",
        check_c13,
    )
    shutil.rmtree(ROOT, ignore_errors=True)
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
