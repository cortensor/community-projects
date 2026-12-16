#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #1133.

Covers the maintainer acceptance note for the merged fix (PR #1156):
  * the original defect: the Cortensor doctor session probe reports "ok" for a
    config that never set a Cortensor session (root cause: session_id default 1)
  * the note's claim that the fix changes no runtime behavior / session default
  * the note's claim that the doctor's session check stays configuration-only
  * published guide content: session-id ordering + default-1 explanation, and the
    explicit statement that the check establishes no existence/ownership/reachability
  * that the published documentation revision for the #1133 correction is recordable
"""
import json
import os
import re
import subprocess
import sys

# The issue premise is an unconfigured install: no Cortensor env vars at all.
for _k in [k for k in list(os.environ) if k.upper().startswith("CORTENSOR")]:
    os.environ.pop(_k, None)


def emit(cid, claim, passed, observed, bug_specific=False, scope="here"):
    obs = " ".join(str(observed).split())
    if len(obs) > 300:
        obs = obs[:297] + "..."
    payload = {
        "id": cid,
        "claim": claim,
        "pass": bool(passed),
        "observed": obs,
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }
    print("CHECK " + json.dumps(payload, ensure_ascii=False), flush=True)


def run_check(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        passed, observed = fn()
    except Exception as exc:  # noqa: BLE001
        emit(cid, claim, False, "EXCEPTION %s: %s" % (type(exc).__name__, exc), bug_specific, scope)
        return
    emit(cid, claim, passed, observed, bug_specific, scope)


# ---------------------------------------------------------------- defect check
def check_defect_probe_status():
    """Original defect: unconfigured config must not report the session check as ok."""
    from openminion.base.config import OpenMinionConfig
    from openminion.services.health.probes import probe_provider_session

    cfg = OpenMinionConfig()
    result = probe_provider_session(cfg, "cortensor")
    if result is None:
        return False, "probe_provider_session returned None for provider 'cortensor'"
    status = str(getattr(result, "status", "")).lower()
    message = str(getattr(result, "message", ""))
    if status == "ok":
        return False, (
            "status=ok message=%r -> unconfigured config reported a configured "
            "Cortensor session (original defect present)" % message
        )
    return True, "status=%s message=%r -> unconfigured config correctly reported" % (status, message)


def check_default_unchanged():
    """Note: the fix changes no session default -> session_id still ships as 1."""
    from openminion.base.config.providers import CortensorProviderConfig

    instance_default = getattr(CortensorProviderConfig(), "session_id", None)
    field_default = CortensorProviderConfig.__dataclass_fields__["session_id"].default
    parser_default = "not introspectable"
    parser_ok = True
    try:
        from openminion.base.config.parser import providers as parser_providers

        for name in dir(parser_providers):
            obj = getattr(parser_providers, name)
            if isinstance(obj, dict):
                for key, value in obj.items():
                    if key != "session_id":
                        continue
                    if isinstance(value, (tuple, list)) and len(value) > 1:
                        parser_default = value[-1]
                    elif isinstance(value, int):
                        parser_default = value
                    else:
                        parser_default = repr(value)
    except Exception as exc:  # noqa: BLE001
        parser_default = "not introspectable (%s)" % type(exc).__name__
        parser_ok = False
    same = (instance_default == 1 and field_default == 1)
    return same, (
        "dataclass default=%r field default=%r parser default=%r -> session default "
        "unchanged at 1 (no runtime/session-default change)" % (instance_default, field_default, parser_default)
    )


def check_resolution_order():
    """Runtime session-id resolution must match the documented ordering explanation."""
    from openminion.base.config import OpenMinionConfig
    from openminion.services.health.probes import probe_provider_session

    base = probe_provider_session(OpenMinionConfig(), "cortensor")
    base_message = str(getattr(base, "message", ""))
    default_matches_doc = bool(re.search(r"\(\s*1\s*\)", base_message))

    cfg = OpenMinionConfig()
    cort = cfg.providers.cortensor
    original = {
        "session_id": getattr(cort, "session_id", None),
        "session_ids": list(getattr(cort, "session_ids", []) or []),
        "dedicated_session_ids": list(getattr(cort, "dedicated_session_ids", []) or []),
        "ephemeral_session_ids": list(getattr(cort, "ephemeral_session_ids", []) or []),
    }
    try:
        cort.session_id = 7
        cort.session_ids = [8, 9]
        try:
            cort.dedicated_session_ids = [10]
        except Exception:  # noqa: BLE001
            pass
        try:
            cort.ephemeral_session_ids = [11]
        except Exception:  # noqa: BLE001
            pass
        explicit = probe_provider_session(cfg, "cortensor")
        message = str(getattr(explicit, "message", ""))
        match = re.search(r"\(([^)]*)\)", message)
        ids = [item.strip() for item in match.group(1).split(",")] if match else []
    finally:
        try:
            cort.session_id = original["session_id"]
            cort.session_ids = original["session_ids"]
            cort.dedicated_session_ids = original["dedicated_session_ids"]
            cort.ephemeral_session_ids = original["ephemeral_session_ids"]
        except Exception:  # noqa: BLE001
            pass

    order_ok = ids[:3] == ["7", "8", "9"]
    passed = default_matches_doc and order_ok
    return passed, (
        "unconfigured probe=%r default1_matches_doc=%s; explicit ids resolved=%s "
        "expected_order=['7','8','9','10','11'] order_ok=%s" % (base_message, default_matches_doc, ids, order_ok)
    )


def check_doctor_configuration_only():
    """The doctor session check must stay configuration-only (no existence/ownership/reachability)."""
    cmd = [sys.executable, "-m", "openminion", "doctor"]
    try:
        helped = subprocess.run(cmd + ["--help"], capture_output=True, text=True, timeout=90)
        help_text = (helped.stdout or "") + (helped.stderr or "")
        if "--json" in help_text:
            cmd = cmd + ["--json"]
    except Exception:  # noqa: BLE001
        pass
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return False, "doctor CLI timed out after 120s (no offline output captured)"
    out = (proc.stdout or "") + "\n" + (proc.stderr or "")
    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
    relevant = [
        ln for ln in lines
        if "cortensor" in ln.lower()
        or ("session" in ln.lower() and ("provider" in ln.lower() or "configured" in ln.lower()))
    ]
    if not relevant:
        return False, "doctor CLI produced no Cortensor/session line (rc=%s, output=%r)" % (proc.returncode, out[:200])
    forbidden = ("exist", "owner", "reach")
    offending = [ln for ln in relevant if any(word in ln.lower() for word in forbidden)]
    configured = [ln for ln in relevant if "configured" in ln.lower()]
    if offending:
        return False, "doctor claims more than configuration: %r" % (offending[0][:200],)
    if not configured:
        return False, "doctor session line does not report configured ids: %r" % (relevant[0][:200],)
    return True, "doctor session line is configuration-only: %r" % (configured[0][:200],)


# ------------------------------------------------- published artifact scanning
def scan_artifacts():
    import importlib.metadata as md
    import pathlib
    import site

    roots = []
    seen = set()

    def add(path):
        try:
            p = pathlib.Path(path)
        except Exception:  # noqa: BLE001
            return
        if not p.exists():
            return
        try:
            key = str(p.resolve())
        except Exception:  # noqa: BLE001
            key = str(p)
        if key in seen:
            return
        seen.add(key)
        roots.append(p)

    try:
        add(pathlib.Path(md.distribution("openminion").locate_file("openminion")).parent)
    except Exception:  # noqa: BLE001
        pass
    for getter in (site.getsitepackages, site.getusersitepackages):
        try:
            for entry in getter():
                add(entry)
        except Exception:  # noqa: BLE001
            pass
    try:
        add(pathlib.Path(sys.prefix))
    except Exception:  # noqa: BLE001
        pass

    docs = []
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in {"__pycache__", ".git", "node_modules", ".tox"}]
            for name in filenames:
                if name.lower().endswith((".md", ".rst", ".txt")):
                    docs.append(pathlib.Path(dirpath) / name)

    guide_texts = []
    changelog_texts = []
    for path in docs:
        try:
            if path.stat().st_size > 4_000_000:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            continue
        low = text.lower()
        base = path.name.lower()
        if base == "getting-started.md" or ("session_ids" in low and "dedicated_session_ids" in low):
            guide_texts.append((str(path), text))
        if base == "changelog.md" or "#1133" in text:
            changelog_texts.append((str(path), text))
    return guide_texts, changelog_texts


def dist_meta():
    import importlib.metadata as md

    info = {}
    try:
        dist = md.distribution("openminion")
        info["version"] = dist.version
    except Exception as exc:  # noqa: BLE001
        info["version"] = "unknown (%s)" % type(exc).__name__
    try:
        dist = md.distribution("openminion")
        for entry in (dist.files or []):
            if str(entry).endswith("direct_url.json"):
                payload = json.loads(dist.locate_file(entry).read_text(encoding="utf-8", errors="replace"))
                info["commit"] = (payload.get("vcs_info") or {}).get("commit")
                info["url"] = payload.get("url")
    except Exception:  # noqa: BLE001
        pass
    return info


def check_published_guide_ordering():
    """Published guide must explain session-id resolution ordering and the default of 1."""
    guides, _ = scan_artifacts()
    if not guides:
        return False, (
            "no published guide text found in the installed openminion artifact "
            "(docs/getting-started.md is not shipped in the wheel); needs the published "
            "guide revision/URL, which is unavailable offline"
        ), "env-missing"
    path, text = max(guides, key=lambda item: len(item[1]))
    low = text.lower()
    has_default_1 = bool(re.search(r"defaults? to [`'\"]?1\b", low))
    has_ordering = all(token in low for token in ("session_id", "session_ids", "dedicated_session_ids", "ephemeral_session_ids"))
    passed = has_default_1 and has_ordering
    return passed, (
        "guide=%s default1_explained=%s ordering_names_present=%s" % (path, has_default_1, has_ordering)
    ), "here"


def check_published_guide_no_existence():
    """Published guide must say the check establishes no existence/ownership/reachability."""
    guides, _ = scan_artifacts()
    if not guides:
        return False, (
            "no published guide text found in the installed openminion artifact; the "
            "existence/ownership/reachability disclaimer needs the published guide "
            "revision/URL, unavailable offline"
        ), "env-missing"
    path, text = max(guides, key=lambda item: len(item[1]))
    low = text.lower()
    found = [word for word in ("existence", "ownership", "reachability") if word in low]
    passed = len(found) == 3
    return passed, (
        "guide=%s disclaimer_words_present=%s (needs existence, ownership, reachability)" % (path, found)
    ), "here"


def check_published_revision():
    """The published documentation revision carrying the #1133 correction must be recordable."""
    _, changelogs = scan_artifacts()
    info = dist_meta()
    refs = [(path, text) for path, text in changelogs if "#1133" in text]
    if refs:
        path, text = refs[0]
        snippet = ""
        for line in text.splitlines():
            if "#1133" in line:
                snippet = line.strip()
                break
        return True, (
            "changelog=%s entry=%r installed_version=%s commit=%s" % (path, snippet[:120], info.get("version"), info.get("commit"))
        ), "here"
    return False, (
        "no CHANGELOG.md with a #1133 entry is shipped in the installed artifact; "
        "installed_version=%s direct_url_commit=%s - the published revision/URL must be "
        "recorded from the published guide (offline unavailable)" % (info.get("version"), info.get("commit"))
    ), "env-missing"


# --------------------------------------------------------------------- driver
run_check(
    "c1",
    "On a config that never set a Cortensor session, the doctor session probe must not report the session check as ok.",
    check_defect_probe_status,
    bug_specific=True,
    scope="here",
)

run_check(
    "c2",
    "The published fix changes no session default: providers.cortensor.session_id still ships with default 1.",
    check_default_unchanged,
    scope="here",
)

run_check(
    "c3",
    "Runtime session-id resolution matches the documented explanation: session_id (default 1) first, then session_ids, dedicated_session_ids and ephemeral_session_ids.",
    check_resolution_order,
    scope="here",
)

run_check(
    "c4",
    "The doctor's Cortensor session check stays configuration-only: it reports configured ids without claiming session existence, ownership or reachability.",
    check_doctor_configuration_only,
    scope="here",
)


def _guide_ordering():
    passed, observed, scope = check_published_guide_ordering()
    return passed, observed, scope


def _guide_no_existence():
    passed, observed, scope = check_published_guide_no_existence()
    return passed, observed, scope


def _revision():
    passed, observed, scope = check_published_revision()
    return passed, observed, scope


for cid, claim, fn, scope_override in (
    (
        "c5",
        "The published guide explains Cortensor session-id resolution ordering and states that providers.cortensor.session_id defaults to 1.",
        _guide_ordering,
        None,
    ),
    (
        "c6",
        "The published guide explicitly states the doctor session check does not establish session existence, ownership or reachability.",
        _guide_no_existence,
        None,
    ),
    (
        "c7",
        "The published documentation revision carrying the #1133 correction is identifiable and recordable in the released artifact.",
        _revision,
        None,
    ),
):
    try:
        passed, observed, scope = fn()
    except Exception as exc:  # noqa: BLE001
        emit(cid, claim, False, "EXCEPTION %s: %s" % (type(exc).__name__, exc), False, "here")
        continue
    emit(cid, claim, passed, observed, False, scope)

print("DONE")
