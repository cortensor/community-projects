"""Regression watch: every stored probe runs again on each new release, without a model.

A check that passed on the release that shipped the fix and fails on a later release is a regression.
`watch` polls PyPI; when a release appears it verifies issues whose fix it ships and re-runs every stored probe.
"""
from __future__ import annotations

import json
import time
from typing import Callable

from . import releases, sandbox, store
from .models import ProbeRun
from .verdict import identifies_release_only

Log = Callable[[str], None]


def regressions_between(fix: ProbeRun, later: ProbeRun) -> list[str]:
    later_by = {c.id: c for c in later.checks}
    out = []
    for c in fix.checks:
        # The defect checks are the ones that say whether the bug is back; a check pinned to the release it was
        # written for (its version or a file digest) changes on every later release and says nothing about the bug.
        if c.passed and c.bug_specific and c.scope != "env-missing":
            now = later_by.get(c.id)
            if identifies_release_only(c, now, (fix.version, later.version)):
                continue
            if now is None or not now.passed:
                out.append(f"{c.id}: {c.claim} — {now.observed[:160] if now else 'not reported'}")
    if later.crashed and not fix.crashed:
        out.append("probe no longer runs: " + (later.checks[0].observed[:200] if later.checks else ""))
    return out


def regress(version: str, *, log: Log, issues: list[int] | None = None, stored: bool = False) -> dict:
    rows = []
    for v in store.all_verdicts():
        if issues and v.issue not in issues:
            continue
        script = store.read_probe(v.issue)
        if v.verdict != "ACCEPTED" or not script or not v.fix or not v.r_fix:
            continue
        if releases.vkey(version) <= releases.vkey(v.r_fix):
            continue
        recorded = store.results_dir(v.issue) / f"regress-{version}.json"
        if stored and recorded.exists():
            run = ProbeRun.model_validate_json(recorded.read_text(encoding="utf-8"))
        else:
            log(f"#{v.issue}: re-running the stored probe on {version} (fix shipped in {v.r_fix})")
            run = sandbox.run_probe(version, script)
        found = regressions_between(v.fix, run)
        store.write_json(store.results_dir(v.issue) / f"regress-{version}.json", run)
        rows.append({"issue": v.issue, "r_fix": v.r_fix, "regressed": bool(found), "details": found})
        log(f"#{v.issue}: {'REGRESSED' if found else 'still fixed'} on {version}")
    summary = {"version": version, "checked": len(rows), "regressed": sum(r["regressed"] for r in rows), "rows": rows}
    store.write_json(store.results_root() / f"regress-{version}.json", summary)
    return summary


def watch(*, every_seconds: int, model: str | None, log: Log, once: bool = False) -> None:
    from .sweep import run_sweep
    state_path = store.results_root() / "watch-state.json"
    seen = json.loads(state_path.read_text(encoding="utf-8"))["latest"] if state_path.exists() else None
    while True:
        releases.pypi_metadata.cache_clear()
        releases.published_versions.cache_clear()
        latest = releases.published_versions()[-1]
        if latest != seen:
            log(f"new release {latest} (last seen {seen})")
            if seen is not None:
                run_sweep(label="status:awaiting-release", limit=0, model=model, linux=False, only=None, log=log)
                regress(latest, log=log)
            seen = latest
            store.write_json(state_path, {"latest": latest, "checked_at": time.strftime("%Y-%m-%dT%H:%M:%S")})
        else:
            log(f"no new release (latest {latest})")
        if once:
            return
        time.sleep(every_seconds)
