"""Release-acceptance probe for openminion issue #907 (fix PR #908).

Verifies, against the published wheel:
  * the installed openminion artifact/version is identifiable,
  * the retained explicit-module adapter carries trust='untrusted',
    isolation='none', remote=False plus a warning docstring,
  * neighbouring provider selection (e2b/modal) is unchanged,
  * the canonical sandbox contracts owner is preserved,
  * the factory rejects the 'pyodide' spec and no longer registers it,
  * neither sandbox package exports PyodideSandboxAdapter,
  * whether the release ships the #907 regression tests.

The untrusted adapter's exec path is never invoked.
"""
import importlib
import importlib.metadata as md
import json
import pathlib
import re

SERVICES_PKG = "openminion.services.runtime.sandboxes"
MODULES_PKG = "openminion.modules.runtime.sandboxes"
EXPLICIT_MODULE = "openminion.modules.runtime.sandboxes.pyodide"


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
    payload = {
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": str(observed)[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }
    print("CHECK " + json.dumps(payload, ensure_ascii=False), flush=True)


def ch_markers():
    mod = importlib.import_module(EXPLICIT_MODULE)
    cls = getattr(mod, "PyodideSandboxAdapter", None)
    if cls is None:
        return False, "explicit module lacks PyodideSandboxAdapter"
    ok = True
    for attr, expected in (
        ("name", "pyodide"),
        ("trust", "untrusted"),
        ("isolation", "none"),
        ("remote", False),
    ):
        if getattr(cls, attr, "<missing>") != expected:
            ok = False
    cls_vals = {a: getattr(cls, a, "<missing>") for a in ("name", "trust", "isolation", "remote")}
    inst = cls()
    inst_vals = {a: getattr(inst, a, "<missing>") for a in ("trust", "isolation", "remote")}
    if not (
        inst_vals["trust"] == "untrusted"
        and inst_vals["isolation"] == "none"
        and inst_vals["remote"] is False
    ):
        ok = False
    return ok, f"class={cls_vals} instance={inst_vals}"


def ch_doc():
    mod = importlib.import_module(EXPLICIT_MODULE)
    doc = ((mod.PyodideSandboxAdapter.__doc__ or "") + " " + (mod.__doc__ or "")).strip()
    low = doc.lower()
    flags = {
        "doc_len": len(doc),
        "allow_all": "--allow-all" in doc,
        "not_sandbox": ("not a sandbox" in low) or ("not an isolation boundary" in low),
        "untrusted": "untrusted" in low,
        "trusted_source_only": ("trust boundary" in low) or ("trusted source" in low),
    }
    ok = bool(doc) and all(
        flags[k] for k in ("allow_all", "not_sandbox", "untrusted", "trusted_source_only")
    )
    return ok, json.dumps(flags)


def ch_neighbours():
    factory = importlib.import_module(SERVICES_PKG + ".factory")
    svc = importlib.import_module(SERVICES_PKG)
    mods = importlib.import_module(MODULES_PKG)
    e2b = factory.build_sandbox_adapter("e2b")
    modal = factory.build_sandbox_adapter("modal")
    exports = {
        "svc_e2b": hasattr(svc, "E2BSandboxAdapter"),
        "svc_modal": hasattr(svc, "ModalSandboxAdapter"),
        "mod_e2b": hasattr(mods, "E2BSandboxAdapter"),
        "mod_modal": hasattr(mods, "ModalSandboxAdapter"),
    }
    ok = (
        isinstance(e2b, svc.E2BSandboxAdapter)
        and isinstance(modal, svc.ModalSandboxAdapter)
        and all(exports.values())
    )
    return ok, f"e2b->{type(e2b).__name__} modal->{type(modal).__name__} exports={exports}"


def ch_contracts():
    svc = importlib.import_module(SERVICES_PKG)
    mods = importlib.import_module(MODULES_PKG)
    a = getattr(svc, "SandboxExecResult", None)
    b = getattr(mods, "SandboxExecResult", None)
    if a is None and b is None:
        return False, "SandboxExecResult not exported by either sandbox package"
    ref = a if a is not None else b
    module = getattr(ref, "__module__", "") or ""
    canonical = module.startswith("openminion.modules.runtime.sandboxes")
    same = a is not None and b is not None and a is b
    ok = canonical and (same or a is None or b is None)
    return ok, f"same_object={same} class_module={module}"


def ch_tests():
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
        return True, f"shipped tests mentioning pyodide: {hits[:2]}", "here"
    return (
        False,
        "published wheel ships no test_*.py, so the #907 regression tests "
        "(factory rejection, removed exports, untrusted markers) are not "
        "inspectable in the released artifact",
        "env-missing",
    )


def ch_artifact():
    dist = md.distribution("openminion")
    module = importlib.import_module("openminion")
    mod_file = getattr(module, "__file__", "") or ""
    di = str(getattr(dist, "_path", "") or "")
    di_name = pathlib.Path(di).name if di else "<unknown>"
    ok = bool(dist.version) and "openminion" in mod_file.lower()
    return ok, f"v={dist.version} dist={di_name}"


def ch_factory_rejects():
    factory = importlib.import_module(SERVICES_PKG + ".factory")
    ok = True
    detail = []
    for spec in ("pyodide", "Pyodide", "  PYODIDE  "):
        try:
            obj = factory.build_sandbox_adapter(spec)
        except ValueError as exc:
            msg = str(exc)
            if "unknown sandbox" not in msg.lower():
                ok = False
            detail.append(f"{spec.strip().lower()}:ValueError")
        except Exception as exc:  # noqa: BLE001
            ok = False
            detail.append(f"{spec.strip().lower()}:{type(exc).__name__}")
        else:
            ok = False
            detail.append(f"{spec.strip().lower()}:RETURNED {type(obj).__name__}")
    return ok, "; ".join(detail)


def ch_registry():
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


def ch_no_export_services():
    has_attr, in_all, direct, star = _export_state(SERVICES_PKG)
    ok = (not has_attr) and (not in_all) and direct == "ImportError" and (not star)
    return ok, f"attr={has_attr} in_all={in_all} direct_import={direct} star_export={star}"


def ch_no_export_modules():
    has_attr, in_all, direct, star = _export_state(MODULES_PKG)
    ok = (not has_attr) and (not in_all) and direct == "ImportError" and (not star)
    return ok, f"attr={has_attr} in_all={in_all} direct_import={direct} star_export={star}"


run(
    "c1",
    "The adapter retained at its explicit module path carries trust='untrusted', isolation='none' and remote=False markers.",
    ch_markers,
    bug_specific=True,
)
run(
    "c2",
    "The explicit PyodideSandboxAdapter carries a warning docstring saying it runs Deno with --allow-all, is not a sandbox/isolation boundary, and is only for trusted source.",
    ch_doc,
    bug_specific=True,
)
run(
    "c3",
    "Neighbouring sandbox provider selection is unchanged: 'e2b' and 'modal' still build their respective adapters and stay exported.",
    ch_neighbours,
)
run(
    "c4",
    "The canonical sandbox contracts owner is preserved: SandboxExecResult still comes from openminion.modules.runtime.sandboxes.",
    ch_contracts,
)
run(
    "c5",
    "The published artifact contains regression tests covering the factory rejection, the removed exports and the untrusted markers.",
    ch_tests,
)
run(
    "c6",
    "The installed openminion release can be identified by version and artifact path.",
    ch_artifact,
)
run(
    "c7",
    "The sandbox factory rejects the 'pyodide' spec as an unknown sandbox instead of returning an adapter.",
    ch_factory_rejects,
    bug_specific=True,
)
run(
    "c8",
    "The sandbox factory registry lists only the real isolation providers (e2b, modal) and no longer contains 'pyodide'.",
    ch_registry,
    bug_specific=True,
)
run(
    "c9",
    "The openminion.services.runtime.sandboxes package no longer exports PyodideSandboxAdapter through its public sandbox API.",
    ch_no_export_services,
    bug_specific=True,
)
run(
    "c10",
    "The openminion.modules.runtime.sandboxes package no longer exports PyodideSandboxAdapter through its public sandbox API.",
    ch_no_export_modules,
    bug_specific=True,
)
print("DONE", flush=True)
