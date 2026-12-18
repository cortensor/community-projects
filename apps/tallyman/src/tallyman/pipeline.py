"""verify / replay for one issue: collect → (author) → run on both releases → decide → write evidence."""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Callable

from . import github, releases, sandbox, store
from .models import IssueCase, Thread, Verdict
from .verdict import decide

Log = Callable[[str], None]


def _noop(msg: str) -> None:
    pass


def collect(n: int, *, refresh: bool = True, log: Log = _noop) -> tuple[Thread, IssueCase]:
    d = store.results_dir(n)
    thread = None if refresh else store.read_thread(n)
    case = None if refresh else store.read_case(n)
    if thread is None or case is None:
        try:
            log(f"#{n}: reading the issue thread and linked pull requests")
            thread = github.fetch_thread(n)
            case = releases.build_case(thread)
        except github.GitHubError:
            thread, case = store.read_thread(n), store.read_case(n)
            if thread is None or case is None:
                raise
            log(f"#{n}: GitHub unavailable, using the cached thread and case")
        store.write_json(d / "thread.json", thread)
        store.write_json(d / "case.json", case)
    return thread, case


def wsl_available() -> bool:
    return os.name == "nt" and bool(shutil.which("wsl")) and os.environ.get("TALLYMAN_LINUX", "1") != "0"


def execute(case: IssueCase, script: str, *, log: Log = _noop, linux: bool = False) -> Verdict:
    """Run the stored/submitted probe from scratch on both releases and decide."""
    assert case.r_fix
    log(f"#{case.number}: running the probe on published {case.r_prev} and {case.r_fix}")
    prev, fix = sandbox.run_pair(case.r_prev, case.r_fix, script)
    v = decide(case, prev, fix, probe_sha256=store.sha256_text(script))
    if linux and wsl_available() and v.verdict in ("ACCEPTED", "REJECTED"):
        from . import linux as linux_leg
        log(f"#{case.number}: repeating on {case.r_fix} under Linux (WSL)")
        v.linux_fix = linux_leg.run_probe(case.r_fix, script)
    return v


def save(case: IssueCase, v: Verdict, script: str | None, extra: dict | None = None) -> Path:
    d = store.results_dir(case.number)
    if script:
        (d / "probe.py").write_text(script, encoding="utf-8", newline="\n")
    store.write_json(d / "verdict.json", v)
    if extra:
        store.write_json(d / "diagnostics.json", extra)
    return d


def against_dev_case(case: IssueCase) -> IssueCase:
    """Negative control for a merged-but-unreleased fix: latest published wheel vs the `dev` branch."""
    latest = releases.published_versions()[-1]
    return case.model_copy(update={"r_prev": latest, "r_fix": "dev", "not_shipped_reason": None})


def verify(n: int, *, model: str | None = None, reuse_probe: bool = True, parent=None, linux: bool = False,
           against_dev: bool = False, log: Log = _noop) -> Verdict:
    thread, case = collect(n, log=log)
    if against_dev and not case.shipped and case.merged_prs:
        case = against_dev_case(case)
        store.write_json(store.results_dir(n) / "case.json", case)
        log(f"#{n}: fix not released; checking published {case.r_prev} against dev")
    if not case.shipped:
        v = decide(case, None, None)
        save(case, v, None)
        log(f"#{n}: {v.verdict} — {v.reasons[0]}")
        return v
    outside = releases.files_outside_wheel(case)
    if outside:
        v = decide(case, None, None)
        listed = ", ".join(outside[:6]) + (f" and {len(outside) - 6} more" if len(outside) > 6 else "")
        v.verdict, v.reasons = "NOT_VERIFIABLE_HERE", [
            f"the fix changes no file that ships in the wheel ({listed}); release tag v{case.r_fix} contains it, "
            "so the published docs or tests at that tag are where to check it"]
        save(case, v, None)
        log(f"#{n}: {v.verdict} — {v.reasons[0]} (no model call)")
        return v
    script = store.read_probe(n) if reuse_probe else None
    diag: dict = {}
    if script:
        log(f"#{n}: reusing the stored probe (no model call)")
    else:
        from .agent import author_probe
        log(f"#{n}: authoring a probe for {case.r_prev} → {case.r_fix}")
        res = author_probe(case, thread, model=model, parent=parent, log=log)
        script = res.script
        diag = {"author": res.diagnostics, "error": res.error, "summary": res.summary, "reply": res.reply,
                "approvals": res.approvals,
                "trials": [{"table": t["table"]} for t in res.trials]}
        d = store.results_dir(n)
        for i, t in enumerate(res.trials, 1):
            (d / "trials").mkdir(exist_ok=True)
            (d / "trials" / f"trial-{i}.py").write_text(t["script"], encoding="utf-8", newline="\n")
        if not script:
            v = decide(case, None, None)
            v.verdict, v.reasons = "PROBE_ERROR", [f"the agent produced no probe ({res.error or 'no submission'})"]
            save(case, v, None, diag)
            log(f"#{n}: PROBE_ERROR — {v.reasons[0]}")
            return v
    v = execute(case, script, log=log, linux=linux)
    save(case, v, script, diag or None)
    log(f"#{n}: {v.verdict} — {v.reasons[0] if v.reasons else ''}")
    return v


def replay(n: int, *, log: Log = _noop, linux: bool = False) -> Verdict:
    """Re-execute the stored probe on freshly provisioned releases. Needs no model and no credentials."""
    _, case = collect(n, refresh=False, log=log)
    script = store.read_probe(n)
    if not case.shipped or not script:
        raise SystemExit(f"#{n}: nothing to replay (shipped={case.shipped}, probe={'yes' if script else 'no'})")
    v = execute(case, script, log=log, linux=linux)
    old = store.read_verdict(n)
    d = store.results_dir(n)
    store.write_json(d / "replay.json", v)
    if old and old.verdict != v.verdict:
        log(f"#{n}: replay verdict {v.verdict} differs from the recorded {old.verdict}")
    log(f"#{n}: replay {v.verdict}")
    return v
