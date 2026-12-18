#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #766.

Contract under test (PR #771, first published in 0.1.23):
  * storage.path == "" in agents.json behaves like an omitted path and
    resolves to <data_root>/state/openminion.db (no sqlite3.OperationalError),
  * omitted path, whitespace-only / spaced filenames, explicit relative,
    absolute and Path values, and the relative/default containment refusal
    keep their previous behaviour; the absolute-path policy is unchanged.

R_PREV 0.1.22 must fail the bug-specific checks; R_FIX 0.1.23 must pass all.
"""

from __future__ import annotations

import contextlib
import json
import os
import platform
import shutil
import tempfile
from pathlib import Path

TMP_ROOT = Path(tempfile.mkdtemp(prefix="om766_probe_"))
HOME_DIR = TMP_ROOT / "home"
HOME_DIR.mkdir(parents=True, exist_ok=True)
os.environ["HOME"] = str(HOME_DIR)
os.environ["USERPROFILE"] = str(HOME_DIR)
os.environ["OPENMINION_HOME"] = str(HOME_DIR)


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


@contextlib.contextmanager
def env_override(**values):
    previous = {key: os.environ.get(key) for key in values}
    for key, value in values.items():
        os.environ[key] = str(value)
    try:
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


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


def runtime_db_attrs(runtime):
    found = []
    for attr in ("storage", "_storage", "runtime_storage", "context", "_context", "record_store"):
        obj = getattr(runtime, attr, None)
        if obj is None:
            continue
        for sub in ("db_path", "database_path", "sqlite_path", "path", "db"):
            value = getattr(obj, sub, None)
            if isinstance(value, (str, Path)) and str(value):
                found.append(f"{attr}.{sub}={value}")
    return found


# --------------------------------------------------------------------- c1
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
    if dists:
        direct = dists[0] / "direct_url.json"
        source = (
            "direct:" + direct.read_text(encoding="utf-8", errors="replace")[:80]
            if direct.exists()
            else "index-wheel(no direct_url.json)"
        )
    else:
        source = "no dist-info found"
    ok = bool(version) and in_site and not is_checkout
    observed = (
        f"version={version} py={platform.python_version()} os={platform.system()}-{platform.machine()} "
        f"pkg={loc} site_pkgs={in_site} git_checkout={is_checkout} install_source={source}"
    )
    return ok, observed


# --------------------------------------------------------------------- c2
def c2():
    from openminion.modules.storage.runtime.sqlite import resolve_database_path

    data_root = data_dir("c2")
    env = env_for(data_root)
    expected = (data_root / "state" / "openminion.db").resolve()
    empty = resolve_database_path("", env=env)
    omitted = resolve_database_path(None, env=env)
    ok = Path(empty).resolve() == expected and Path(omitted).resolve() == expected
    observed = f"resolve('')->{empty}; resolve(None)->{omitted}; expected={expected}"
    return ok, observed


# --------------------------------------------------------------------- c3
def c3():
    from openminion.modules.storage.runtime.context import build_runtime_storage

    data_root = data_dir("c3")
    expected = data_root / "state" / "openminion.db"
    context = build_runtime_storage("", env=env_for(data_root))
    closed = close_quietly(context)
    ok = expected.is_file()
    observed = (
        f"build_runtime_storage('') succeeded; closed_via={closed}; "
        f"db_file_exists={expected.is_file()} at {expected}"
    )
    return ok, observed


# --------------------------------------------------------------------- c4
def c4():
    from openminion import APIRuntime
    from openminion.base.config import OpenMinionConfig, save_config

    data_root = data_dir("c4")
    cfg_dir = TMP_ROOT / "c4"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    cfg_path = cfg_dir / "agents.json"
    written = Path(save_config(OpenMinionConfig(), config_path=str(cfg_path)))
    doc = json.loads(written.read_text(encoding="utf-8"))
    doc.setdefault("storage", {})
    doc["storage"]["path"] = ""
    written.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    stored = json.loads(written.read_text(encoding="utf-8"))["storage"]["path"]
    if stored != "":
        raise AssertionError(f"agents.json storage.path not patched: {stored!r}")
    expected = data_root / "state" / "openminion.db"
    with env_override(OPENMINION_DATA_ROOT=str(data_root), OPENMINION_HOME=str(HOME_DIR)):
        runtime = APIRuntime.from_config_path(str(written), data_root=str(data_root))
        closed = close_quietly(runtime)
        attrs = runtime_db_attrs(runtime)
    ok = expected.is_file() or any(str(expected) in item for item in attrs)
    observed = (
        f"agents.json storage.path='' -> APIRuntime bootstrapped; closed_via={closed}; "
        f"db_file_exists={expected.is_file()}; expected={expected}; attrs={attrs[:2]}"
    )
    return ok, observed


# --------------------------------------------------------------------- c5
def c5():
    from openminion.modules.storage.runtime.sqlite import resolve_database_path

    data_root = data_dir("c5")
    expected = (data_root / "state" / "openminion.db").resolve()
    omitted = resolve_database_path(None, env=env_for(data_root))
    ok = Path(omitted).resolve() == expected
    observed = f"resolve(None)->{omitted}; expected={expected}"
    return ok, observed


# --------------------------------------------------------------------- c6
def c6():
    from openminion.modules.storage.runtime.sqlite import resolve_database_path

    data_root = data_dir("c6")
    ws = resolve_database_path(" ", env=env_for(data_root))
    ok = Path(ws).name == " " and Path(ws).parent.resolve() == data_root.resolve()
    observed = f"resolve(' ')->{ws} (name={Path(ws).name!r}, parent={Path(ws).parent})"
    return ok, observed


# --------------------------------------------------------------------- c7
def c7():
    from openminion.modules.storage.runtime.sqlite import resolve_database_path

    data_root = data_dir("c7")
    spaced = resolve_database_path(" spaced.db ", env=env_for(data_root))
    ok = Path(spaced).name == " spaced.db " and Path(spaced).parent.resolve() == data_root.resolve()
    observed = f"resolve(' spaced.db ')->{spaced} (name={Path(spaced).name!r})"
    return ok, observed


# --------------------------------------------------------------------- c8
def c8():
    from openminion.modules.storage.runtime.sqlite import resolve_database_path

    data_root = data_dir("c8")
    rel = resolve_database_path("rel.db", env=env_for(data_root))
    expected = (data_root / "rel.db").resolve()
    ok = Path(rel).resolve() == expected
    observed = f"resolve('rel.db')->{rel}; expected={expected}"
    return ok, observed


# --------------------------------------------------------------------- c9
def c9():
    from openminion.modules.storage.runtime.sqlite import resolve_database_path

    data_root = data_dir("c9")
    env = env_for(data_root)
    as_str = resolve_database_path("rel2.db", env=env)
    as_path = resolve_database_path(Path("rel2.db"), env=env)
    expected = (data_root / "rel2.db").resolve()
    ok = Path(as_str).resolve() == expected and Path(as_path).resolve() == expected
    observed = f"resolve(Path('rel2.db'))->{as_path}; resolve('rel2.db')->{as_str}; expected={expected}"
    return ok, observed


# -------------------------------------------------------------------- c10
def c10():
    from openminion.modules.storage.runtime.sqlite import resolve_database_path

    data_root = data_dir("c10")
    absolute = Path(data_root.anchor) / "om766_explicit_absolute.db"
    resolved = resolve_database_path(absolute, env=env_for(data_root))
    ok = (
        Path(resolved).is_absolute()
        and Path(resolved) == absolute.resolve()
        and not Path(resolved).is_relative_to(data_root)
    )
    observed = f"resolve(abs {absolute})->{resolved}; outside_data_root={not Path(resolved).is_relative_to(data_root)}"
    return ok, observed


# -------------------------------------------------------------------- c11
def c11():
    from openminion.modules.storage.runtime.sqlite import resolve_database_path

    data_root = data_dir("c11")
    try:
        escaped = resolve_database_path("../escape.db", env=env_for(data_root))
    except Exception as exc:
        return True, f"relative escape refused: {type(exc).__name__}: {str(exc)[:160]}"
    return False, f"relative escape NOT refused: resolved to {escaped}"


# -------------------------------------------------------------------- c12
def c12():
    return (
        False,
        "not exercised: no PostgreSQL server/client in this isolated venv; only the "
        "sqlite record backend of the published wheel is verified here",
    )


# -------------------------------------------------------------------- c13
def c13():
    return (
        False,
        "not exercised: no real provider credentials or outbound network here; only a "
        "local scripted 127.0.0.1 endpoint is used",
    )


# -------------------------------------------------------------------- c14
def c14():
    from scripted_provider import ScriptedProvider, configure_openminion
    from openminion import APIRuntime

    data_root = data_dir("c14")
    with ScriptedProvider(reply="pong") as sp:
        cfg_path = Path(configure_openminion(sp.base_url))
        doc = json.loads(cfg_path.read_text(encoding="utf-8"))
        doc.setdefault("storage", {})
        doc["storage"]["path"] = ""
        cfg_path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
        expected = data_root / "state" / "openminion.db"
        with env_override(OPENMINION_DATA_ROOT=str(data_root), OPENMINION_HOME=str(HOME_DIR)):
            runtime = APIRuntime.from_config_path(str(cfg_path), data_root=str(data_root))
            closed = close_quietly(runtime)
            attrs = runtime_db_attrs(runtime)
        ok = expected.is_file() or any(str(expected) in item for item in attrs)
        observed = (
            f"provider-config agents.json storage.path='' -> APIRuntime bootstrapped; "
            f"closed_via={closed}; db_file_exists={expected.is_file()}; expected={expected}"
        )
        return ok, observed


run(
    "c1",
    "The installed openminion release records its version, installation source, Python/OS and imported package location.",
    c1,
)
run(
    "c2",
    "resolve_database_path(\"\") treats the empty string like omission and resolves to <data_root>/state/openminion.db.",
    c2,
    bug_specific=True,
)
run(
    "c3",
    "build_runtime_storage(\"\") bootstraps the SQLite store at <data_root>/state/openminion.db instead of raising sqlite3.OperationalError.",
    c3,
    bug_specific=True,
)
run(
    "c4",
    "An agents.json with storage.path=\"\" bootstraps and closes APIRuntime.from_config_path with the SQLite file at <data_root>/state/openminion.db.",
    c4,
    bug_specific=True,
)
run("c5", "An omitted storage path still resolves to <data_root>/state/openminion.db.", c5)
run(
    "c6",
    "A whitespace-only storage path stays a literal filename under <data_root> and is not treated as omission.",
    c6,
)
run(
    "c7",
    "A storage filename with surrounding spaces is preserved literally under <data_root>.",
    c7,
)
run("c8", "An explicit relative storage path still resolves under <data_root>.", c8)
run("c9", "An explicit Path storage value resolves like the equivalent string value under <data_root>.", c9)
run(
    "c10",
    "The existing absolute-path policy is preserved: an absolute storage path is returned as-is, outside <data_root>.",
    c10,
)
run(
    "c11",
    "The existing containment refusal is intact: a relative storage path escaping <data_root> is still refused.",
    c11,
)
run(
    "c12",
    "PostgreSQL storage backend behaviour is verified for the published package.",
    c12,
    scope="env-missing",
)
run(
    "c13",
    "A live provider turn is verified for the published package.",
    c13,
    scope="env-missing",
)
run(
    "c14",
    "With a scripted provider endpoint configured, an agents.json with storage.path=\"\" still bootstraps APIRuntime with its SQLite file at <data_root>/state/openminion.db.",
    c14,
    scope="provider-scripted",
)

shutil.rmtree(TMP_ROOT, ignore_errors=True)
emit(
    "c15",
    "The probe cleaned up its own temporary working directory.",
    not TMP_ROOT.exists(),
    f"removed={TMP_ROOT} still_exists={TMP_ROOT.exists()}",
)
print("DONE")
