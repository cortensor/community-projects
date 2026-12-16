#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #1133 (fix PR #1156, documentation-only).

Acceptance items from the maintainer's note:
  A1 the next published guide explains Cortensor configured-session resolution:
     the session-id ordering and the default of 1;
  A2 that guide explicitly says the doctor session check does not establish
     session existence, ownership or reachability;
  A3 the fix changed no runtime behavior / session defaults / warning policy;
  A4 published documentation acceptance: record the published revision/URL;
  A5 a live Cortensor session check (existence/ownership/reachability).

Only the installed published release is inspected; no model calls are needed.
"""
import glob
import json
import os
import re
import subprocess
import sys
import sysconfig


def emit(cid, claim, passed, observed, bug_specific, scope):
    print("CHECK " + json.dumps({
        "id": cid,
        "claim": claim,
        "pass": bool(passed),
        "observed": str(observed).replace("\n", " ").replace("\r", " ")[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }), flush=True)


def check(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        passed, observed, used = fn()
    except Exception as exc:
        emit(cid, claim, False, "exception: %s: %s" % (type(exc).__name__, exc), bug_specific, scope)
        return
    emit(cid, claim, passed, observed, bug_specific, used or scope)


# ---------------------------------------------------------------- inventory
def pkg_dir():
    import openminion
    return os.path.dirname(os.path.abspath(openminion.__file__))


def site_dirs():
    out = set()
    for key in ("purelib", "platlib"):
        try:
            out.add(sysconfig.get_paths()[key])
        except Exception:
            pass
    try:
        out.add(os.path.dirname(pkg_dir()))
    except Exception:
        pass
    out.update(p for p in sys.path if p)
    return [p for p in out if p and os.path.isdir(p)]


def dist_info_dirs():
    out = []
    for lib in site_dirs():
        for pat in ("openminion-*.dist-info", "openminion*.egg-info"):
            for d in glob.glob(os.path.join(lib, pat)):
                if os.path.isdir(d):
                    out.append(d)
    return sorted(set(out))


def record_files():
    """Every file path the distribution declares in RECORD/PKG-INFO."""
    paths = []
    for di in dist_info_dirs():
        for rec in ("RECORD", "installed-files.txt", "SOURCES.txt"):
            f = os.path.join(di, rec)
            if not os.path.isfile(f):
                continue
            try:
                with open(f, "r", encoding="utf-8", errors="ignore") as fh:
                    for line in fh:
                        p = line.split(",")[0].strip()
                        if p:
                            paths.append(p)
            except Exception:
                continue
    return paths


def shipped_text_files():
    """All textual files shipped by the installed release."""
    texts = []
    seen = set()

    def add(p, tag):
        try:
            rp = os.path.realpath(p)
        except Exception:
            return
        if rp in seen or not os.path.isfile(p):
            return
        try:
            if os.path.getsize(p) > 3_000_000:
                return
        except Exception:
            return
        seen.add(rp)
        try:
            with open(p, "r", encoding="utf-8", errors="ignore") as fh:
                texts.append((tag, p, fh.read()))
        except Exception:
            pass

    # package tree: every shipped file (py included, the guide may be embedded)
    try:
        for root, _dirs, files in os.walk(pkg_dir()):
            for f in files:
                add(os.path.join(root, f), "pkg")
    except Exception:
        pass
    # dist-info metadata
    for di in dist_info_dirs():
        for f in glob.glob(os.path.join(di, "*")):
            add(f, "dist-info")
    # files declared by RECORD that exist
    for rel in record_files():
        for lib in site_dirs():
            cand = os.path.join(lib, rel)
            if os.path.isfile(cand):
                add(cand, "record")
                break
    # docs shipped next to the venv / cwd
    for root in (sys.prefix, os.getcwd()):
        if not root or not os.path.isdir(root):
            continue
        for p in glob.glob(os.path.join(root, "*.md")) + glob.glob(os.path.join(root, "docs", "*.md")):
            add(p, "root")
    return texts


try:
    TEXTS = shipped_text_files()
except Exception:
    TEXTS = []

MD_COUNT = sum(1 for _tag, p, _t in TEXTS if p.lower().endswith(".md"))
REC = record_files()


def inventory():
    md_rec = [r for r in REC if r.lower().endswith((".md", ".rst"))]
    docs_rec = [r for r in REC if "docs" in r.replace("\\", "/").lower().split("/")]
    return ("shipped text files=%d (.md=%d) | RECORD entries=%d (.md/.rst=%d, docs/*=%d) | "
            "dist-info=%s" % (len(TEXTS), MD_COUNT, len(REC), len(md_rec), len(docs_rec),
                              ", ".join(os.path.basename(d) for d in dist_info_dirs()) or "none"))


def guide_texts():
    """Shipped text that talks about a Cortensor session id."""
    out = []
    for tag, p, t in TEXTS:
        if re.search(r"session_id", t) and re.search(r"cortensor", t, re.I):
            out.append((tag, p, t))
    return out


ORDER_NAMES = ("session_ids", "dedicated_session_ids", "ephemeral_session_ids")
CAVEAT_RE = re.compile(
    r"(?:does\s+not|doesn't|do\s+not|cannot|can't|never|is\s+not)\s+"
    r"(?:establish|prove|confirm|verify|guarantee|validate|demonstrate|ensure|mean)", re.I)
OWNERSHIP_RE = re.compile(r"existence|ownership|reachability|owner", re.I)


def c1():
    """A1: shipped guide explains the session-id ordering and the default of 1."""
    cands = guide_texts()
    if not cands:
        return False, ("no shipped guide text about the cortensor session id | %s | the published "
                       "guide must be read from the published guide URL, which this offline "
                       "environment cannot fetch" % inventory()), "env-missing"
    best = None
    for tag, p, t in cands:
        names = [n for n in ORDER_NAMES if n in t]
        win = None
        for m in re.finditer(r"session_id", t):
            w = t[max(0, m.start() - 300): m.end() + 300]
            if re.search(r"default", w, re.I) and re.search(r"(?<![\w.])1(?![\w.])", w):
                win = w
                break
        score = (len(names), 1 if win else 0, len(t))
        if best is None or score > best[0]:
            best = (score, p, names, win)
    _s, p, names, win = best
    ok = bool(win) and len(names) >= 2
    obs = ("%s | default-of-1 explained=%s | ordering names=%s | %s"
           % (os.path.basename(p), bool(win), ",".join(names) or "none",
              " ".join(win.split())[:140] if win else
              "no shipped sentence states providers.cortensor.session_id defaults to 1"))
    return ok, obs, "here"


def c2():
    """A2: shipped guide says the check does not establish existence/ownership/reachability."""
    cands = guide_texts()
    if not cands:
        return False, ("no shipped guide text about the cortensor session id | %s | the published "
                       "guide must be read from the published guide URL, which this offline "
                       "environment cannot fetch" % inventory()), "env-missing"
    for tag, p, t in cands:
        m = CAVEAT_RE.search(t)
        if m and OWNERSHIP_RE.search(t):
            w = " ".join(t[max(0, m.start() - 100): m.end() + 260].split())
            return True, ("%s | caveat found | %s" % (os.path.basename(p), w)), "here"
    return False, ("guide text present (%s) but it never states that the doctor session check does "
                   "not establish existence, ownership or reachability | %s"
                   % (", ".join(sorted(os.path.basename(p) for _t, p, _x in cands)[:3]),
                      inventory())), "here"


def c3():
    """A3: no runtime behavior change - default session_id is still 1, probe still ok '(1)'."""
    from openminion.base.config import OpenMinionConfig
    from openminion.services.health.probes import probe_provider_session
    r = probe_provider_session(OpenMinionConfig(), "cortensor")
    raw = getattr(r, "status", None)
    status = str(getattr(raw, "value", raw)).lower()
    msg = str(getattr(r, "message", ""))
    rid = str(getattr(r, "id", ""))
    default = "unreadable"
    try:
        from openminion.base.config.providers import CortensorProviderConfig
        default = repr(CortensorProviderConfig().session_id)
    except Exception as exc:
        default = "err:%s" % type(exc).__name__
    ok = (status == "ok") and (default == "1") and re.search(r"(?<![\w.])1(?![\w.])", msg) is not None
    return ok, ("id=%s status=%s message=%r dataclass default session_id=%s"
                % (rid, status, msg[:90], default)), "here"


def c4():
    """A4: published documentation acceptance - release notes for the published release."""
    for tag, p, t in TEXTS:
        if re.search(r"1133", t) and re.search(r"session", t, re.I):
            m = re.search(r"[^\n]*1133[^\n]*", t)
            return True, ("%s | %s" % (os.path.basename(p), " ".join(m.group(0).split())[:200])), "here"
    return False, ("this release ships no artifact (CHANGELOG/METADATA/docs) mentioning #1133 | %s | "
                   "the published release notes URL must be recorded by the maintainer" % inventory()), "env-missing"


def c5():
    """A5: live Cortensor session existence/ownership/reachability check."""
    return False, ("live Cortensor check impossible here: no Cortensor endpoint/credentials and no "
                   "network beyond 127.0.0.1; the maintainer note requires a separate live check - "
                   "source delivery is neither published acceptance nor a live check"), "env-missing"


def c6():
    """The public 'openminion doctor' CLI surface named in the report."""
    try:
        h = subprocess.run([sys.executable, "-m", "openminion", "--help"],
                           capture_output=True, text=True, timeout=40)
    except subprocess.TimeoutExpired:
        return False, "openminion --help timed out", "here"
    except Exception as exc:
        return False, "openminion --help failed: %s: %s" % (type(exc).__name__, exc), "here"
    help_txt = (h.stdout or "") + (h.stderr or "")
    if "doctor" not in help_txt.lower():
        return False, ("no 'doctor' command in openminion --help | commands: %s"
                       % " ".join(help_txt.split())[:180]), "here"
    try:
        d = subprocess.run([sys.executable, "-m", "openminion", "doctor"],
                           capture_output=True, text=True, timeout=60)
        out, rc = (d.stdout or "") + (d.stderr or ""), d.returncode
    except subprocess.TimeoutExpired:
        return False, ("openminion doctor timed out after 60s in this offline environment | "
                       "help lists the doctor command"), "here"
    except Exception as exc:
        return False, "openminion doctor failed: %s: %s" % (type(exc).__name__, exc), "here"
    lines = [ln.strip() for ln in out.splitlines()
             if "cortensor" in ln.lower() or "session" in ln.lower()]
    ok = rc in (0, 1) and bool(lines)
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
    check("c4", "The published release notes for this release record the #1133 documentation "
                 "correction of the Cortensor session check.",
          c4, bug_specific=False)
    check("c5", "A live Cortensor session existence/ownership/reachability check is performed "
                 "and passes against the real Cortensor service.",
          c5, bug_specific=False, scope="env-missing")
    check("c6", "The public 'openminion doctor' CLI surface reports the Cortensor session check.",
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
