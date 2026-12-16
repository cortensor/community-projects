"""Render the static release board: site/index.html + site/data.json + per-issue evidence files."""
from __future__ import annotations

import json
import shutil
from collections import Counter
from importlib import resources
from pathlib import Path

from . import store
from .report import comment_markdown


def collect_rows() -> list[dict]:
    rows = []
    for v in store.all_verdicts():
        case = store.read_case(v.issue)
        if case is None:
            continue
        d = store.results_dir(v.issue)
        diag = json.loads((d / "diagnostics.json").read_text(encoding="utf-8")) if (d / "diagnostics.json").exists() else {}
        replay = store.read_model(d / "replay.json", type(v))
        review = json.loads((d / "review.json").read_text(encoding="utf-8")) if (d / "review.json").exists() else None
        if review and review.get("probe_sha256") != v.probe_sha256:
            review = None  # the review was about an earlier probe
        thread = store.read_thread(v.issue)
        labels = thread.labels if thread else []
        rows.append({
            "issue": v.issue,
            "title": case.title,
            "url": case.url,
            "verdict": v.verdict,
            "reasons": v.reasons,
            "labels": labels,
            "review": review,
            "cortensor": "cortensor" in (case.title + " " + " ".join(labels)).lower(),
            "r_prev": case.r_prev,
            "r_fix": case.r_fix,
            "fix_prs": [m.number for m in case.merged_prs],
            "checks": [
                {"id": c.id, "claim": c.claim, "bug_specific": c.bug_specific, "scope": c.scope,
                 "prev": (v.prev.check(c.id).passed if v.prev and v.prev.check(c.id) else None),
                 "fix": c.passed, "observed_fix": c.observed[:200],
                 "observed_prev": (v.prev.check(c.id).observed[:200] if v.prev and v.prev.check(c.id) else "")}
                for c in (v.fix.checks if v.fix else [])
            ],
            "linux": (None if not v.linux_fix else
                      {"pass": sum(c.passed for c in v.linux_fix.checks), "total": len(v.linux_fix.checks)}),
            "wheel_sha256": v.fix.wheel_sha256 if v.fix else None,
            "record": [v.fix.record_ok, v.fix.record_files] if v.fix else None,
            "seconds": [v.prev.seconds if v.prev else None, v.fix.seconds if v.fix else None],
            "probe_sha256": v.probe_sha256,
            "has_probe": (d / "probe.py").exists(),
            "replay": replay.verdict if replay else None,
            "author": {k: diag.get("author", {}).get(k) for k in ("requested_model", "wall_seconds")} if diag else None,
            "attempts": len(diag.get("author", {}).get("attempts", [])) if diag else 0,
            "trials": len(diag.get("trials", [])) if diag else 0,
            "decided_at": v.decided_at,
        })
    return rows


def render(out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    rows = collect_rows()
    sweep = store.results_root() / "sweep.json"
    data = {
        "generated_from": "results/",
        "rows": rows,
        "counts": dict(Counter(r["verdict"] for r in rows)),
        "sweep": json.loads(sweep.read_text(encoding="utf-8")) if sweep.exists() else None,
        "eval": json.loads((store.results_root() / "eval.json").read_text(encoding="utf-8"))
        if (store.results_root() / "eval.json").exists() else None,
    }
    (out / "data.json").write_text(json.dumps(data, indent=1), encoding="utf-8", newline="\n")
    ev = out / "r"
    for r in rows:
        n = r["issue"]
        dst = ev / str(n)
        dst.mkdir(parents=True, exist_ok=True)
        src = store.results_dir(n)
        if (src / "probe.py").exists():
            shutil.copyfile(src / "probe.py", dst / "probe.py")
        v, case = store.read_verdict(n), store.read_case(n)
        (dst / "report.md").write_text(comment_markdown(v, case), encoding="utf-8", newline="\n")
    template = resources.files("tallyman").joinpath("site_template.html").read_text(encoding="utf-8")
    inline = json.dumps(data).replace("</", "<\\/")
    (out / "index.html").write_text(template.replace("__TALLYMAN_DATA__", inline), encoding="utf-8", newline="\n")
    return out / "index.html"
