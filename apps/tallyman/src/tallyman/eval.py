"""Backtest against decisions the maintainer already made.

positive: issues the maintainer closed after an independent run of a published wheel. Tallyman should reach
          ACCEPTED on the release the maintainer verified.
negative: issues whose fix is merged into `dev` but not in any published release. The probe must FAIL on the
          latest published wheel (the defect is still shipped) and PASS on `dev`. A "merged means fixed"
          status check calls every one of these fixed.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from typing import Callable

from . import github, releases, store
from .models import IssueCase
from .pipeline import collect, execute, save

Log = Callable[[str], None]
ACCEPTANCE_CLOSE = re.compile(
    r"published-package acceptance|installed-package verification|installed published package|"
    r"official PyPI `?openminion==|exact released package", re.I)


def positive_set(limit: int = 0) -> list[int]:
    out = []
    for i in github._pages(f"/repos/{github.REPO}/issues?state=closed", limit=500):
        if "pull_request" in i or i.get("state_reason") != "completed":
            continue
        comments = github._pages(f"/repos/{github.REPO}/issues/{i['number']}/comments")
        maint = [c for c in comments if (c.get("user") or {}).get("login") in github.MAINTAINERS]
        if maint and ACCEPTANCE_CLOSE.search(maint[-1].get("body") or ""):
            out.append(i["number"])
            if limit and len(out) >= limit:
                break
    return sorted(out)


def negative_set(label: str = "status:awaiting-release") -> list[int]:
    out = []
    for n in github.issues_with_label(label):
        _, case = collect(n)
        if not case.shipped and case.merged_prs:
            out.append(n)
    return sorted(out)


def _author_and_run(case: IssueCase, thread, model: str | None, log: Log):
    from .agent import author_probe
    res = author_probe(case, thread, model=model)
    if not res.script:
        return None, res
    return execute(case, res.script, log=log), res


def run_positive(issues: list[int], *, model: str | None, log: Log) -> list[dict]:
    from .pipeline import verify
    out = []
    for n in issues:
        try:
            v = verify(n, model=model, log=log)
            out.append({"issue": n, "outcome": v.verdict, "r_prev": v.r_prev, "r_fix": v.r_fix})
        except Exception as exc:
            out.append({"issue": n, "outcome": "PROBE_ERROR", "error": f"{type(exc).__name__}: {exc}"[:300]})
    return out


def run_negative(issues: list[int], *, model: str | None, log: Log) -> list[dict]:
    latest = releases.published_versions()[-1]
    out = []
    for n in issues:
        thread, case = collect(n, log=log)
        if case.shipped:
            continue
        pseudo = case.model_copy(update={"r_prev": latest, "r_fix": "dev", "not_shipped_reason": None})
        log(f"#{n}: negative control — published {latest} vs dev")
        v, res = _author_and_run(pseudo, thread, model, log)
        if v is None:
            out.append({"issue": n, "outcome": "PROBE_ERROR"})
            continue
        save(pseudo, v, res.script, {"author": res.diagnostics, "trials": [{"table": t["table"]} for t in res.trials]})
        # ACCEPTED on (latest, dev) = the defect reproduces on the published wheel and is gone on dev
        out.append({"issue": n, "outcome": v.verdict, "defect_on_published": v.verdict == "ACCEPTED"})
        log(f"#{n}: {v.verdict}")
    return out


def summarize(pos: list[dict], neg: list[dict]) -> dict:
    pc, nc = Counter(x["outcome"] for x in pos), Counter(x["outcome"] for x in neg)
    summary = {
        "positive": {"n": len(pos), "agree_accepted": pc.get("ACCEPTED", 0), "outcomes": dict(pc), "rows": pos},
        "negative": {"n": len(neg), "defect_still_on_published": sum(1 for x in neg if x.get("defect_on_published")),
                     "outcomes": dict(nc), "rows": neg},
        "baseline_merged_means_fixed": {
            "positive_called_fixed": len(pos), "negative_called_fixed": len(neg),
            "note": "a status check that treats a merged PR as fixed calls every negative-set issue fixed",
        },
    }
    store.write_json(store.results_root() / "eval.json", summary)
    return summary


def summarize_recorded(positive: list[int], negative: list[int]) -> dict:
    """Backtest summary from verdicts already recorded under the current results root."""
    pos, neg = [], []
    for n in positive:
        v = store.read_verdict(n)
        pos.append({"issue": n, "outcome": v.verdict if v else "MISSING", "r_prev": v.r_prev if v else None,
                    "r_fix": v.r_fix if v else None})
    for n in negative:
        v = store.read_verdict(n)
        outcome = v.verdict if v else "MISSING"
        neg.append({"issue": n, "outcome": outcome, "defect_on_published": outcome == "ACCEPTED" and v.r_fix == "dev"})
    return summarize(pos, neg)
