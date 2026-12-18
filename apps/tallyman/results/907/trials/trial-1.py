"""Release-acceptance probe for openminion issue #907 (fix PR #908).

Checks the published release for:
  * identification of the installed openminion artifact/version,
  * factory rejection of the "pyodide" sandbox spec,
  * absence of PyodideSandboxAdapter from both public sandbox packages,
  * preserved trust/isolation/remote markers on the explicit module path,
  * the explicit warning docstring of the retained adapter,
  * unchanged neighbouring (e2b/modal) provider selection,
  * preservation of the canonical sandbox contracts owner,
  * presence of the #907 regression tests inside the shipped artifact.

The untrusted adapter source is never executed.
"""
import importlib
import importlib.metadata as md
import json
import pathlib
import re

SERVICES_PKG = "openminion.services.runtime.sandboxes"
MODULES_PKG = "openminion.modules.runtime.sandboxes"
EXPLICIT_MODULE = "openminion.modules.runtime.sandboxes.pyodide"


def emit(cid, claim, ok, observed, bug_specific, scope):
    payload = {
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": str(observed)[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }
    print("CHECK " + json.dumps(payload, ensure_ascii=False), flush=True)


def run(cid, claim, fn, bug_specific=False):
    scope = "here"
    try:
        res = fn()
    except Exception as exc:  # noqa: BLE001 - probe must never abort
        ok, observed = False, f"{type(exc).__name__}: {exc}"
    else:
        if len(res) == 3:
            ok, observed, scope = res
        else:
            ok, observed = res
    emit(cid, claim, ok, observed, bug_specific, scope)


def check_c1():
    dist = md.distribution("openminion")
    version = dist.version
    module = importlib.import_module("openminion")
    mod_file = getattr(module, "__file__", "") or ""
    try:
        di = str(getattr(dist, "_path", "") or "")
    except Exception:  # noqa: BLE001
        di = ""
    di_name = pathlib.Path(di).name if di else "<unknown>"
    pkg_version = getattr(module, "__version__", None)
    ok = bool(version) and "openminion" in mod_file.lower()
    return ok, f"dist={di_name} version={version} pkg_version={pkg_version} file={mod_file}"


def check_c2():
    factory = importlib.import_module(SERVICES_PKG + ".factory")
    detail = {}
    ok = True
    for spec in ("pyodide", "Pyodide", "  PYODIDE  "):
        try:
            obj = factory.build_sandbox_adapter(spec)
        except ValueError as exc:
            msg = str(exc)
            detail[spec] = "ValueError: " + msg[:60]
            if "unknown sandbox" not in msg.lower():
                ok = False
        except Exception as exc:  # noqa: BLE001
            ok = False
            detail[spec] = f"{type(exc).__name__}: {exc}"[:60]
        else:
            ok = False
            detail[spec] = "RETURNED " + type(obj).__name__
    return ok, json.dumps(detail)[:300]


def check_c3():
    factory = importlib.import_module(SERVICES_PKG + ".factory")
    registry = getattr(factory, "_REGISTRY", None)
    if isinstance(registry, dict):
        keys = sorted(registry)
    else:
        import inspect

        src = inspect.getsource(factory)
        keys = sorted(set(re.findall(r'["\']([a-z0-9_]+)["\']\s*:', src)))
    ok = "pyodide" not in keys and set(keys) <= {"e2b", "modal"}
    return ok, f"registry_keys={keys}"


def _export_state(pkg):
    mod = importlib.import_module(pkg)
    has_attr = hasattr(mod, "PyodideSandboxAdapter")
    in_all = "PyodideSandboxAdapter" in list(getattr(mod, "__all__", []) or [])
    try:
        exec(f"from {pkg} import PyodideSandboxAdapter", {})  # noqa: S102
        direct = "imported"
    except ImportError:
        direct = "ImportError"
    except Exception as exc:  # noqa: BLE001
        direct = type(exc).__name__
    ns = {}
    try:
        exec(f"from {pkg} import *", ns)  # noqa: S102
    except Exception:  # noqa: BLE001
        ns = {}
    star = "PyodideSandboxAdapter" in ns
    return has_attr, in_all, direct, star


def check_c4():
    has_attr, in_all, direct, star = _export_state(SERVICES_PKG)
    ok = (not has_attr) and (not in_all) and direct == "ImportError" and (not star)
    return ok, f"attr={has_attr} in_all={in_all} direct_import={direct} star_exports={star}"


def check_c5():
    has_attr, in_all, direct, star = _export_state(MODULES_PKG)
    ok = (not has_attr) and (not in_all) and direct == "ImportError" and (not star)
    return ok, f"attr={has_attr} in_all={in_all} direct_import={direct} star_exports={star}"


def check_c6():
    mod = importlib.import_module(EXPLICIT_MODULE)
    cls = getattr(mod, "PyodideSandboxAdapter", None)
    if cls is None:
        return False, "explicit module has no PyodideSandboxAdapter class"
    markers = {}
    ok = True
    for attr, expected in (
        ("name", "pyodide"),
        ("trust", "untrusted"),
        ("isolation", "none"),
        ("remote", False),
    ):
        value = getattr(cls, attr, "<missing>")
        markers[attr] = value
        if value != expected:
            ok = False
    try:
        inst = cls()
        inst_markers = {a: getattr(inst, a, "<missing>") for a in ("trust", "isolation", "remote")}
    except Exception as exc:  # noqa: BLE001
        inst_markers = {"error": f"{type(exc).__name__}: {exc}"}
    if "error" not in inst_markers:
        if not (
            inst_markers["trust"] == "untrusted"
            and inst_markers["isolation"] == "none"
            and inst_markers["remote"] is False
        ):
            ok = False
    return ok, f"class_markers={markers} instance_markers={inst_markers}"


def check_c7():
    mod = importlib.import_module(EXPLICIT_MODULE)
    cls = mod.PyodideSandboxAdapter
    doc = ((cls.__doc__ or "") + " " + (mod.__doc__ or "")).strip()
    low = doc.lower()
    allow_all = "--allow-all" in doc
    not_sandbox = ("not a sandbox" in low) or ("not an isolation boundary" in low)
    untrusted = "untrusted" in low
    trust_warning = ("trust boundary" in low) or ("trusted source" in low)
    ok = bool(doc) and allow_all and not_sandbox and untrusted and trust_warning
    return ok, (
        f"doc_len={len(doc)} allow_all={allow_all} not_sandbox={not_sandbox} "
        f"untrusted={untrusted} trust_warning={trust_warning}"
    )


def check_c8():
    factory = importlib.import_module(SERVICES_PKG + ".factory")
    svc = importlib.import_module(SERVICES_PKG)
    mods = importlib.import_module(MODULES_PKG)
    e2b = factory.build_sandbox_adapter("e2b")
    modal = factory.build_sandbox_adapter("modal")
    ok = (
        isinstance(e2b, svc.E2BSandboxAdapter)
        and isinstance(modal, svc.ModalSandboxAdapter)
        and hasattr(svc, "E2BSandboxAdapter")
        and hasattr(svc, "ModalSandboxAdapter")
        and hasattr(mods, "E2BSandboxAdapter")
        and hasattr(mods, "ModalSandboxAdapter")
    )
    return ok, f"e2b->{type(e2b).__name__} modal->{type(modal).__name__} exports_present=True"


def check_c9():
    svc = importlib.import_module(SERVICES_PKG)
    mods = importlib.import_module(MODULES_PKG)
    a = getattr(svc, "SandboxExecResult", None)
    b = getattr(mods, "SandboxExecResult", None)
    if a is None:
        return False, "services package does not export SandboxExecResult"
    canonical_module = getattr(a, "__module__", "") or ""
    same = b is not None and a is b
    ok = same or canonical_module.startswith("openminion.modules.runtime.sandboxes")
    return ok, f"same_object={same} class_module={canonical_module}"


def check_c10():
    module = importlib.import_module("openminion")
    root = pathlib.Path(module.__file__).parent
    hits = []
    for path in root.rglob("test_*.py"):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            continue
        if "pyodide" in text.lower():
            hits.append(str(path.relative_to(root)))
    if hits:
        return True, f"shipped test files mentioning pyodide: {hits[:3]}", "here"
    return (
        False,
        "published distribution ships no test suite; the #907 regression tests "
        "(factory rejection, removed exports, untrusted markers) are not inspectable "
        "in the released artifact",
        "env-missing",
    )


run("c1", "The installed openminion release can be identified by version and artifact path.", check_c1)
run(
    "c2",
    "The sandbox factory rejects the 'pyodide' spec as an unknown sandbox instead of returning an adapter.",
    check_c2,
    bug_specific=True,
)
run(
    "c3",
    "The sandbox factory registry lists only the real isolation providers (e2b, modal) and no longer contains 'pyodide'.",
    check_c3,
    bug_specific=True,
)
run(
    "c4",
    "The openminion.services.runtime.sandboxes package no longer exports PyodideSandboxAdapter through its public sandbox API.",
    check_c4,
    bug_specific=True,
)
run(
    "c5",
    "The openminion.modules.runtime.sandboxes package no longer exports PyodideSandboxAdapter through its public sandbox API.",
    check_c5,
    bug_specific=True,
)
run(
    "c6",
    "The adapter retained at its explicit module path carries trust='untrusted', isolation='none' and remote=False markers.",
    check_c6,
    bug_specific=True,
)
run(
    "c7",
    "The explicit PyodideSandboxAdapter carries a warning docstring saying it runs Deno with --allow-all, is not a sandbox/isolation boundary, and is only for trusted source.",
    check_c7,
    bug_specific=True,
)
run(
    "c8",
    "Neighbouring sandbox provider selection is unchanged: 'e2b' and 'modal' still build their respective adapters.",
    check_c8,
)
run(
    "c9",
    "The canonical sandbox contracts owner is preserved: the services compatibility package still re-exports the canonical SandboxExecResult.",
    check_c9,
)
run(
    "c10",
    "The published artifact contains regression tests covering the factory rejection, the removed exports and the untrusted markers.",
    check_c10,
)
print("DONE", flush=True)
