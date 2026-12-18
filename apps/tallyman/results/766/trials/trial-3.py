#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #766 (PR #771, first released in 0.1.23).

Contract under test (from the maintainer's acceptance note):
  * storage.path == "" in agents.json behaves like an omitted path and resolves to
    <data_root>/state/openminion.db (no sqlite3.OperationalError),
  * omitted path, whitespace-only and spaced filenames, explicit relative/absolute/Path
    values and the relative/default containment refusal keep their previous behaviour,
  * the existing absolute-path policy is preserved.

R_PREV 0.1.22 must fail the bug-specific checks; R_FIX 0.1.23 must satisfy them.
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

TMP_ROOT = Path(tempfile.mkdtemp(prefix="om766_probe_"))
HOME_DIR = TMP_ROOT / "home"
HOME_DIR.mkdir(parents=True, exist_ok=True)
os.environ["HOME"] = str(HOME_DIR)
os.environ["USERPROFILE"] = str(HOME_DIR)
os.environ["OPENMINION_HOME"] = str(HOME_DIR)

PROVIDER_CFG = None
RUNTIME_DB = None


def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    print(
        "CHECK "
        + json.dumps(
            {
                "id": cid,
                "claim": claim,
                "pass": bool(ok),
                "observed": str(observed)[:300],
                "bug_specific": bool(bug_specific),
                "scope": scope,
            }
        ),
        flush=True,
    )


def run(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        ok, observed = fn()
    except Exception as exc:  # noqa: BLE001 - every check is isolated
        ok, observed = False, f"{type(exc).__name__}: {exc}"
    emit(cid, claim, ok, observed, bug_specific, scope)


def data_dir(name):
    path = TMP_ROOT / name / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def env_for(data_root):
    return {"OPENMINION_HOME": str(HOME_DIR), "OPENMINION_DATA_ROOT": str(data_root)}


def close_quietly(obj):
    for name in ("close", "shutdown", "stop", "aclose"):
        fn = getattr(obj, name, None)
        if callable(fn):
            try:
                fn()
            except Exception:
                pass
            return name
    return "no-close-method"


def runtime_data_root():
    ambient = os.environ.get("OPENMINION_DATA_ROOT")
    if ambient:
        return Path(ambient)
    fallback = TMP_ROOT / "runtime" / "data"
    fallback.mkdir(parents=True, exist_ok=True)
    os.environ["OPENMINION_DATA_ROOT"] = str(fallback)
    return fallback


# ---------------------------------------------------------------- c1 provenance
def c1():
    import openminion

    loc = Path(openminion.__file__).resolve()
    version = getattr(openminion, "__version__", None)
    if not version:
        try:
            from importlib.metadata import version as _v

            version = _v("openminion")
        except Exception:
            version = "unknown"
    parts = {p.lower() for p in loc.parts}
    in_site = "site-packages" in parts or "dist-packages" in parts
    is_checkout = any((p / ".git").exists() for p in list(loc.parents)[:5])
    dists = sorted(loc.parent.glob("openminion-*.dist-info"))
    source = "no dist-info found"
    if dists:
        direct = dists[0] / "direct_url.json"
        source = (
            "direct_url.json:" + direct.read_text(encoding="utf-8", errors="replace")[:60]
            if direct.exists()
            else "index-wheel (no direct_url.json)"
        )
    ok = bool(version) and in_site and not is_checkout
    observed = (
        f"version={version} py={platform.python_version()} os={platform.system()}-{platform.machine()} "
        f"pkg={loc} site_pkgs={in_site} git_checkout={is_checkout} install_source={source}"
    )
    return ok, observed


# ------------------------------------------------- c2 resolver: "" == omitted
def c2():
    from openminion.modules.storage.runtime.sqlite import resolve_database_path

    root = data_dir("c2")
    env = env_for(root)
    expected = (root / "state" / "openminion.db").resolve()
    empty = resolve_database_path("", env=env)
    omitted = resolve_database_path(None, env=env)
    ok = Path(empty).resolve() == expected and Path(omitted).resolve() == expected
    observed = f"resolve('')->{empty}; resolve(None)->{omitted}; expected={expected}"
    return ok, observed


# ----------------------------------------------- c3 storage bootstrap with ""
def c3():
    from openminion.modules.storage.runtime.context import build_runtime_storage

    root = data_dir("c3")
    storage = build_runtime_storage("", env=env_for(root))
    closed = close_quietly(storage)
    expected = root / "state" / "openminion.db"
    ok = expected.is_file()
    observed = (
        f"build_runtime_storage('') ok; closed_via={closed}; db_exists={expected.is_file()} at {expected}"
    )
    return ok, observed


# --------------------------- c4 agents.json with storage.path="" -> APIRuntime
def c4():
    global RUNTIME_DB
    from openminion.api import APIRuntime  # noqa: F401 - public import surface

    src = Path(PROVIDER_CFG)
    raw = src.read_text(encoding="utf-8")
    project = TMP_ROOT / "project"
    project.mkdir(parents=True, exist_ok=True)
    agents_json = project / "agents.json"
    data = json.loads(raw)
    storage = data.get("storage")
    if isinstance(storage, dict):
        storage["path"] = ""
        keys = sorted(storage)
    else:
        data["storage"] = {"path": ""}
        keys = ["path"]
    agents_json.write_text(json.dumps(data, indent=2), encoding="utf-8")

    root = runtime_data_root()
    expected = root / "state" / "openminion.db"
    runtime = APIRuntime.from_config_path(str(agents_json))
    closed = close_quietly(runtime)
    RUNTIME_DB = expected

    header_ok = False
    tables = []
    if expected.is_file():
        with open(expected, "rb") as fh:
            header_ok = fh.read(16) == b"SQLite format 3\x00"
        with sqlite3.connect(f"file:{expected}?mode=ro", uri=True) as conn:
            tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    ok = expected.is_file() and header_ok
    observed = (
        f"agents.json(storage.path='') -> APIRuntime bootstrapped; closed_via={closed}; "
        f"db_exists={expected.is_file()}; sqlite_header={header_ok}; tables={len(tables)}; at {expected}"
    )
    return ok, observed


# ------------------------------------------------ c5 omitted path unchanged
def c5():
    from openminion.modules.storage.runtime.sqlite import resolve_database_path

    root = data_dir("c5")
    expected = (root / "state" / "openminion.db").resolve()
    omitted = resolve_database_path(None, env=env_for(root))
    ok = Path(omitted).resolve() == expected
    observed = f"resolve(None)->{omitted}; expected={expected}"
    return ok, observed


# --------------------------- c6 whitespace-only stays a filename (not omitted)
def c6():
    from openminion.modules.storage.runtime.sqlite import resolve_database_path

    root = data_dir("c6")
    default = (root / "state" / "openminion.db").resolve()
    ws = resolve_database_path(" ", env=env_for(root))
    p = Path(ws)
    as_omission = p.resolve() == default
    ok = not as_omission
    observed = (
        f"resolve(' ')->{ws} (name={p.name!r}); treated_as_omission={as_omission}; default={default}"
    )
    return ok, observed


# ------------------------------------------- c7 spaced filename stays intact
def c7():
    from openminion.modules.storage.runtime.sqlite import resolve_database_path

    root = data_dir("c7")
    default = (root / "state" / "openminion.db").resolve()
    spaced = resolve_database_path(" spaced.db ", env=env_for(root))
    p = Path(spaced)
    under_root = p.parent == root or root in p.parents
    ok = (
        p.resolve() != default
        and p.resolve() != root
        and p.name.strip() == "spaced.db"
        and under_root
    )
    observed = f"resolve(' spaced.db ')->{spaced} (name={p.name!r}); under_data_root={under_root}"
    return ok, observed


# --------------------------------------------- c8 explicit relative path
def c8():
    from openminion.modules.storage.runtime.sqlite import resolve_database_path

    root = data_dir("c8")
    expected = (root / "rel.db").resolve()
    rel = resolve_database_path("rel.db", env=env_for(root))
    ok = Path(rel).resolve() == expected
    observed = f"resolve('rel.db')->{rel}; expected={expected}"
    return ok, observed


# ------------------------------------------------- c9 explicit Path value
def c9():
    from openminion.modules.storage.runtime.sqlite import resolve_database_path

    root = data_dir("c9")
    env = env_for(root)
    expected = (root / "rel2.db").resolve()
    as_path = resolve_database_path(Path("rel2.db"), env=env)
    as_str = resolve_database_path("rel2.db", env=env)
    ok = Path(as_path).resolve() == expected and Path(as_str).resolve() == expected
    observed = (
        f"resolve(Path('rel2.db'))->{as_path}; resolve('rel2.db')->{as_str}; expected={expected}"
    )
    return ok, observed


# ---------------------------- c10 absolute-path policy preserved (absolute kept)
def c10():
    from openminion.modules.storage.runtime.sqlite import resolve_database_path

    root = data_dir("c10")
    abs_path = (TMP_ROOT / "c10" / "explicit_absolute.db").resolve()
    resolved = resolve_database_path(str(abs_path), env=env_for(root))
    inside = Path(resolved) == root or root in Path(resolved).parents
    ok = Path(resolved) == abs_path
    observed = (
        f"resolve(abs {abs_path})->{resolved}; preserved={Path(resolved) == abs_path}; "
        f"inside_data_root={inside}"
    )
    return ok, observed


# --------------------------- c11 relative escape / default containment refusal
def c11():
    from openminion.modules.storage.runtime.sqlite import resolve_database_path

    root = data_dir("c11")
    try:
        resolved = resolve_database_path("../escape.db", env=env_for(root))
    except Exception as exc:  # noqa: BLE001 - refusal is the expected outcome
        ok = "data_root" in str(exc).lower()
        observed = f"relative escape refused: {type(exc).__name__}: {exc}"
        return ok, observed
    return False, f"relative escape NOT refused, resolved to {resolved}"


# --------------------------------------------------- c12 PostgreSQL (not here)
def c12():
    try:
        import psycopg  # noqa: F401

        client = "psycopg3 importable"
    except Exception:
        client = "no psycopg client"
    return False, (
        f"not exercised: no PostgreSQL server in this isolated venv ({client}); "
        "only the sqlite record backend of the published wheel is verified here"
    )


# ------------------------------------------------ c13 live provider (not here)
def c13():
    return False, (
        "not exercised: no live provider credentials or outbound network here; "
        "only the local scripted 127.0.0.1 endpoint is used"
    )


# ------------------------------------------- c14 recorded command / result
def c14():
    code = (
        "import openminion, importlib.metadata as m;"
        "print(getattr(openminion, '__version__', m.version('openminion')));"
        "print(openminion.__file__)"
    )
    cmd = [sys.executable, "-c", code]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    out = (proc.stdout or proc.stderr).strip().replace("\n", " | ")
    ok = proc.returncode == 0 and "openminion" in out
    observed = f"$ python -c 'import openminion; ...': rc={proc.returncode}; out={out}"
    return ok, observed


# ----------------------------------------------------- c15 cleanup record
def c15():
    removed = TMP_ROOT
    shutil.rmtree(removed, ignore_errors=True)
    runtime_gone = None
    if RUNTIME_DB is not None:
        for suffix in ("", "-wal", "-shm"):
            candidate = Path(str(RUNTIME_DB) + suffix)
            if candidate.exists():
                try:
                    candidate.unlink()
                except OSError:
                    pass
        runtime_gone = not Path(RUNTIME_DB).exists()
    ok = not removed.exists()
    observed = (
        f"removed={removed} still_exists={removed.exists()}; runtime_db_removed={runtime_gone}"
    )
    return ok, observed


def main():
    global PROVIDER_CFG
    from scripted_provider import ScriptedProvider, configure_openminion

    with ScriptedProvider(reply="pong") as sp:
        PROVIDER_CFG = Path(configure_openminion(sp.base_url))
        run(
            "c1",
            "The published release under test is recorded with version, install source, Python/OS and imported package location.",
            c1,
        )
        run(
            "c2",
            "resolve_database_path('') resolves to <data_root>/state/openminion.db, identical to resolve_database_path(None).",
            c2,
            bug_specific=True,
        )
        run(
            "c3",
            "build_runtime_storage('') bootstraps the sqlite store without sqlite3.OperationalError and creates <data_root>/state/openminion.db.",
            c3,
            bug_specific=True,
        )
        run(
            "c4",
            "An agents.json with storage.path=\"\" loads through APIRuntime.from_config_path, closes cleanly and its SQLite file is <data_root>/state/openminion.db.",
            c4,
            bug_specific=True,
            scope="provider-scripted",
        )
        run(
            "c5",
            "An omitted storage path still resolves to <data_root>/state/openminion.db.",
            c5,
        )
        run(
            "c6",
            "A whitespace-only storage path is not treated as an omitted path (it stays distinct from the default database file).",
            c6,
        )
        run(
            "c7",
            "A spaced filename is preserved as its own file under data_root instead of collapsing to the data root or the default database file.",
            c7,
        )
        run(
            "c8",
            "An explicit relative storage path still resolves under data_root as <data_root>/rel.db.",
            c8,
        )
        run(
            "c9",
            "An explicit pathlib.Path storage value resolves identically to its string form.",
            c9,
        )
        run(
            "c10",
            "The existing absolute-path policy is preserved: an explicit absolute path is kept verbatim outside data_root.",
            c10,
        )
        run(
            "c11",
            "The existing containment refusal is intact: a relative storage path escaping data_root is rejected with a data_root error.",
            c11,
        )
        run(
            "c12",
            "PostgreSQL-backed storage behaviour is distinguished from the sqlite evidence available in this environment.",
            c12,
            scope="env-missing",
        )
        run(
            "c13",
            "Live-provider behaviour is distinguished from the local scripted endpoint available in this environment.",
            c13,
            scope="env-missing",
        )
        run(
            "c14",
            "The actual command and result proving the imported package comes from the installed release are recorded.",
            c14,
        )
    run(
        "c15",
        "The probe's temporary artefacts are removed and the cleanup is recorded.",
        c15,
    )
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
