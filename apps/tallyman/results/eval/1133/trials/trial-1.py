#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #1133 (fix PR #1156, documentation-only).

Acceptance items taken from the maintainer's note:
  A1 the next published guide explains Cortensor configured-session resolution:
     the session-id ordering and the default of 1;
  A2 that guide explicitly says the doctor session check does not establish
     session existence, ownership or reachability;
  A3 the fix changes no runtime behavior / session defaults / warning policy;
  A4 source delivery is NOT a live Cortensor session check (existence /
     ownership / reachability).

Runs in an isolated venv holding only the published openminion release; no
model calls are required.
"""
import glob
import json
import os
import re
import subprocess
import sys
import sysconfig


def emit(cid, claim, passed, observed, bug_specific, scope):
    rec = {
        "id": cid,
        "claim": claim,
        "pass": bool(passed),
        "observed": str(observed).replace("\n", " ").replace("\r", " ")[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }
    print("CHECK " + json.dumps(rec), flush=True)


def check(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        passed, observed, used_scope = fn()
    except Exception as exc:
        emit(cid, claim, False, "exception: %s: %s" % (type(exc).__name__, exc),
             bug_specific, scope)
        return
    emit(cid, claim, passed, observed, bug_specific, used_scope or scope)


def pkg_dir():
    import openminion
    return os.path.dirname(os.path.abspath(openminion.__file__))


def discover_files():
    """Every text artifact shipped by the installed release (package tree,
    dist-info METADATA, venv root docs)."""
    found, seen = [], set()

    def add(p):
        try:
            rp = os.path.realpath(p)
        except Exception:
            return
        if rp in seen:
            return
        seen.add(rp)
        found.append(p)

    try:
        pkgdir = pkg_dir()
    except Exception:
        pkgdir = ""
    if pkgdir:
        for ext in ("*.md", "*.rst", "*.txt", "*.html"):
            for p in glob.glob(os.path.join(pkgdir, "**", ext), recursive=True):
                add(p)

    libs = set()
    for key in ("purelib", "platlib"):
        try:
            libs.add(sysconfig.get_paths()[key])
        except Exception:
            pass
    if pkgdir:
        libs.add(os.path.dirname(pkgdir))
    for lib in libs:
        if not lib or not os.path.isdir(lib):
            continue
        for p in glob.glob(os.path.join(lib, "openminion*")):
            if not os.path.isdir(p):
                continue
            for ext in ("*.md", "*.rst", "*.txt", "METADATA", "PKG-INFO"):
                for f in glob.glob(os.path.join(p, "**", ext), recursive=True):
                    add(f)

    for root in (sys.prefix, os.getcwd()):
        if not root or not os.path.isdir(root):
            continue
        for p in (glob.glob(os.path.join(root, "*.md"))
                  + glob.glob(os.path.join(root, "docs", "*.md"))):
            add(p)
    return [p for p in found if os.path.isfile(p)]


def load_texts():
    texts = []
    for p in discover_files():
        try:
            with open(p, "r", encoding="utf-8", errors="ignore") as fh:
                texts.append((p, fh.read(800000)))
        except Exception:
            continue
    return texts


try:
    TEXTS = load_texts()
except Exception:
    TEXTS = []


def guide_candidates():
    """Shipped text that talks about the Cortensor session id."""
    out = []
    for p, t in TEXTS:
        if re.search(r"session_id", t) and re.search(r"cortensor", t, re.I):
            out.append((p, t))
    return out


def session_default_window(text):
    """Window around a session_id mention that explains the default of 1."""
    for m in re.finditer(r"session_id", text):
        w = text[max(0, m.start() - 250): m.end() + 250]
        if re.search(r"default", w, re.I) and re.search(r"(?<![\w.])1(?![\w.])", w):
            return w
    return None


CAVEAT_RE = re.compile(
    r"(?:does\s+not|doesn't|do\s+not|cannot|can't|never|is\s+not)\s+"
    r"(?:establish|prove|confirm|verify|guarantee|validate|demonstrate|ensure)", re.I)


def c1():
    """A1: published guide explains the session-id ordering and default 1."""
    cands = guide_candidates()
    if not cands:
        return False, ("no published guide text mentioning cortensor session_id is shipped by this "
                       "release (searched package tree, dist-info, venv root); confirming the "
                       "published guide needs its published URL"), "env-missing"
    best = None
    for p, t in cands:
        names = [n for n in ("session_ids", "dedicated_session_ids",
                             "ephemeral_session_ids") if n in t]
        win = session_default_window(t)
        score = (len(names), 1 if win else 0, len(t))
        if best is None or score > best[0]:
            best = (score, p, t, names, win)
    _, p, t, names, win = best
    ok = bool(win) and len(names) >= 2
    obs = ("%s | default-1 explained: %s | ordering names: %s" %
           (os.path.basename(p), bool(win), ",".join(names) or "none"))
    if win:
        obs += " | " + " ".join(win.split())[:150]
    else:
        obs += " | no sentence states that providers.cortensor.session_id defaults to 1"
    return ok, obs, "here"


def c2():
    """A2: guide says the check does not establish existence/ownership/reachability."""
    cands = guide_candidates()
    if not cands:
        return False, ("no published guide text mentioning cortensor session_id is shipped by this "
                       "release; verifying the published guide wording needs its published URL"), "env-missing"
    for p, t in cands:
        m = CAVEAT_RE.search(t)
        if m and re.search(r"(existence|ownership|reachability)", t, re.I):
            w = " ".join(t[max(0, m.start() - 90): m.end() + 230].split())
            return True, ("%s | caveat statement found | %s" % (os.path.basename(p), w)), "here"
    names = ", ".join(sorted(os.path.basename(p) for p, _ in cands)[:4])
    return False, ("guide text found (%s) but it never states that the doctor session check does "
                   "not establish existence, ownership or reachability" % names), "here"


def c3():
    """A3: runtime unchanged - default session_id still 1, probe still reports ok."""
    from openminion.base.config import OpenMinionConfig
    from openminion.services.health.probes import probe_provider_session
    r = probe_provider_session(OpenMinionConfig(), "cortensor")
    raw = getattr(r, "status", None)
    status = str(getattr(raw, "value", raw)).lower()
    msg = str(getattr(r, "message", ""))
    extra = ""
    try:
        from openminion.base.config.providers import CortensorProviderConfig
        extra = " | dataclass default session_id=%r" % (CortensorProviderConfig().session_id,)
    except Exception as exc:
        extra = " | dataclass default unreadable (%s)" % type(exc).__name__
    try:
        fields = {k: str(v)[:60] for k, v in vars(r).items()}
    except Exception:
        fields = {}
    ok = (status == "ok") and re.search(r"(?<![\w.])1(?![\w.])", msg) is not None
    return ok, ("status=%s | message=%r%s | result fields=%s"
                % (status, msg[:100], extra, fields)), "here"


def c4():
    """Release notes shipped with the release mention the #1133 documentation fix."""
    for p, t in TEXTS:
        if re.search(r"changelog", os.path.basename(p), re.I) and re.search(r"1133", t):
            m = re.search(r"[^\n]*1133[^\n]*", t)
            return True, ("%s | %s" % (os.path.basename(p), " ".join(m.group(0).split())[:200])), "here"
    for p, t in TEXTS:
        if re.search(r"1133", t) and re.search(r"session", t, re.I):
            m = re.search(r"[^\n]*1133[^\n]*", t)
            return True, ("%s | %s" % (os.path.basename(p), " ".join(m.group(0).split())[:200])), "here"
    return False, ("this release ships no CHANGELOG/release-notes artifact mentioning #1133; the "
                   "published release notes must be read from the published release"), "env-missing"


def c5():
    """A4: live Cortensor session existence/ownership/reachability is not verifiable here."""
    return False, ("live Cortensor session check impossible here: no Cortensor endpoint or credentials, "
                   "no network beyond 127.0.0.1; the note requires a separate live check and published "
                   "guide acceptance, source delivery alone is neither"), "env-missing"


def c6():
    """The public CLI surface the issue names still reports the unchanged session check."""
    attempts = [["doctor"], ["health", "doctor"]]
    out, rc, timed_out = "", None, False
    for argv in attempts:
        try:
            proc = subprocess.run([sys.executable, "-m", "openminion"] + argv,
                                  capture_output=True, text=True, timeout=35)
        except subprocess.TimeoutExpired:
            timed_out = True
            continue
        except Exception as exc:
            return False, "openminion %s failed: %s: %s" % (" ".join(argv), type(exc).__name__, exc), "here"
        out = (proc.stdout or "") + (proc.stderr or "")
        rc = proc.returncode
        low = out.lower()
        if any(k in low for k in ("unrecognized", "invalid choice", "no such command",
                                   "unknown command", "usage:")):
            continue
        break
    if timed_out and not out:
        return False, "openminion doctor produced no output (timeout) in this environment", "here"
    lines = [ln.strip() for ln in out.splitlines()
             if "cortensor" in ln.lower() or "session" in ln.lower()]
    ok = rc in (0, 1) and "cortensor" in out.lower()
    return ok, ("rc=%s | %s" % (rc, " ; ".join(lines[:4])[:250])), "here"


def main():
    check("c1", "The published release ships guide text explaining Cortensor session-id "
                 "resolution: the session_id ordering and its default of 1.",
          c1, bug_specific=True)
    check("c2", "The published guide explicitly states that the doctor session check does not "
                 "establish session existence, ownership or reachability.",
          c2, bug_specific=True)
    check("c3", "The fix changed no runtime behavior: the default Cortensor session_id is still 1 "
                 "and probe_provider_session on an unconfigured config still reports ok '(1)'.",
          c3, bug_specific=False)
    check("c4", "The release notes shipped with this release record the #1133 documentation "
                 "correction for the Cortensor session check.",
          c4, bug_specific=False)
    check("c5", "A live Cortensor session existence/ownership/reachability check is performed and "
                 "passes against the real Cortensor service.",
          c5, bug_specific=False, scope="env-missing")
    check("c6", "The public 'openminion doctor' CLI surface reports the Cortensor session check "
                 "without changing runtime behavior.",
          c6, bug_specific=False)


try:
    main()
except Exception as exc:
    print("CHECK " + json.dumps({"id": "c0", "claim": "probe harness completed",
                                 "pass": False,
                                 "observed": "fatal: %s: %s" % (type(exc).__name__, exc),
                                 "bug_specific": False, "scope": "here"}), flush=True)
finally:
    print("DONE", flush=True)
