"""Decide a verdict from the same probe run on the release before the fix and on the fixing release."""
from __future__ import annotations

from datetime import datetime, timezone

from .models import IssueCase, ProbeRun, Verdict

import re

RUNNABLE = ("here", "provider-scripted")
_TEMP = re.compile(r"tallyman-probe-[A-Za-z0-9_]+|\btmp[a-z0-9_]{6,}")
_CRASH = re.compile(r"(Error|Exception|Traceback|not found|No such file|cannot import|has no attribute)", re.I)


_OWN_SANDBOX_MISSING = re.compile(r"(not found|No such file|does not exist)[^\n]*tallyman-probe-|tallyman-probe-[^\n]*(not found|No such file|does not exist)", re.I)


def probe_setup_error(check) -> bool:
    """The probe referenced a file in its own empty sandbox that it never created."""
    return bool(_OWN_SANDBOX_MISSING.search(check.observed or ""))


def same_crash(before, after) -> bool:
    """The check could not run on either release: the same exception text before and after the fix."""
    if before is None or after is None:
        return False
    a, b = _TEMP.sub("<tmp>", before.observed or ""), _TEMP.sub("<tmp>", after.observed or "")
    return bool(a) and a == b and bool(_CRASH.search(a))


_DIGEST = re.compile(r"\b[0-9a-f]{7,64}\b")


def _sans_release(text: str, versions) -> str:
    t = text or ""
    for ver in sorted({v for v in versions if v}, key=len, reverse=True):
        t = re.sub(r"(?<![\d.])v?" + re.escape(ver) + r"(?!\d)", "<release>", t)
    return _DIGEST.sub("<digest>", t)


def identifies_release_only(before, after, versions) -> bool:
    """The two observations differ only by the release version or a file digest: the check says which release is
    installed, it does not observe the defect."""
    if before is None or after is None:
        return False
    a, b = _sans_release(before.observed, versions), _sans_release(after.observed, versions)
    return bool(a) and a == b


def _ids(run: ProbeRun | None) -> dict:
    return {c.id: c for c in run.checks} if run else {}


def decide(case: IssueCase, prev: ProbeRun | None, fix: ProbeRun | None, probe_sha256: str | None = None) -> Verdict:
    v = Verdict(issue=case.number, verdict="PROBE_ERROR", r_prev=case.r_prev, r_fix=case.r_fix, prev=prev, fix=fix,
                probe_sha256=probe_sha256, decided_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    if not case.shipped:
        v.verdict, v.reasons = "NOT_SHIPPED", [case.not_shipped_reason or "fix is not in a published release"]
        return v
    if fix is None or fix.crashed:
        v.reasons = ["the probe produced no checks on the fixing release"
                     + (f": {fix.checks[0].observed[:200]}" if fix and fix.checks else "")]
        return v

    fix_checks = [c for c in fix.checks if c.id not in ("timeout",)]
    runnable = [c for c in fix_checks if c.scope in RUNNABLE]
    env_missing = [c for c in fix_checks if c.scope == "env-missing"]
    prev_by_id = _ids(prev)
    failing = [c for c in runnable if not c.passed]
    # A failure counts against the fix when the defect is still there (a defect check fails on R_FIX), or when the
    # fixing release broke something the release before it did (passed on R_PREV, fails on R_FIX). A non-defect
    # check that fails on both releases says nothing about this fix; it is usually the probe's own mistake.
    against_fix, unconfirmed = [], []
    for c in failing:
        before = prev_by_id.get(c.id)
        if same_crash(before, c) or probe_setup_error(c):
            unconfirmed.append(c)  # an identical crash on both releases is the probe failing to run the check
        elif c.bug_specific or (before is not None and before.passed):
            against_fix.append(c)
        else:
            unconfirmed.append(c)
    timeout = fix.check("timeout")
    if against_fix:
        v.verdict = "REJECTED"
        v.reasons = [f"{c.id} fails on published {case.r_fix}: {c.claim} — observed: {c.observed[:200]}"
                     for c in against_fix]
        if timeout:
            v.reasons.append(timeout.observed)
        return v
    if timeout:
        v.reasons = [f"probe timed out on {case.r_fix} before finishing: {timeout.observed}"]
        return v
    note = ([f"unconfirmed: {', '.join(c.id for c in unconfirmed)} fail on both releases without discriminating "
             "(not defect checks, or the same crash before and after; not evidence about this fix)"]
            if unconfirmed else [])
    discriminating, release_only = [], []
    for c in runnable:
        if not c.bug_specific or not c.passed:
            continue
        before = prev_by_id.get(c.id)
        # A check that could not even run on the older release (crash, missing API, timeout) counts as failing there.
        failed_before = before is None or not before.passed
        if failed_before and identifies_release_only(before, c, (case.r_prev, case.r_fix)):
            release_only.append(c)
        elif failed_before:
            discriminating.append(c)
    if release_only:
        note.append(f"{', '.join(c.id for c in release_only)} only identify the release: their observations differ "
                    "by version or digest alone, so they are not evidence about the defect")

    if prev is None:
        v.verdict = "ACCEPTED" if runnable else "NOT_VERIFIABLE_HERE"
        v.reasons = ["no earlier published release exists, so there is no negative control"]
        return v
    if not discriminating:
        if not runnable and env_missing:
            v.verdict = "NOT_VERIFIABLE_HERE"
            v.reasons = [f"{c.id} needs an environment not available here: {c.claim}" for c in env_missing]
        else:
            v.verdict = "VACUOUS"
            v.reasons = [f"no bug-specific check fails on {case.r_prev}; the probe does not detect the original defect"]
        v.reasons += note
        return v

    v.verdict = "ACCEPTED"
    v.reasons = [f"{c.id} fails on {case.r_prev} and passes on {case.r_fix}: {c.claim}" for c in discriminating]
    if env_missing:
        v.reasons.append("partial: " + "; ".join(f"{c.id} not verifiable here ({c.claim})" for c in env_missing))
    v.reasons += note
    return v
