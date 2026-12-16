"""Export the dashboard and current results as a static site (deployed to Vercel).

The static site serves the same pages and the same /api/* GET paths as
`gauntlet serve`, through rewrites in vercel.json. Live runs and triage need
provider keys and long-running processes, so the static build shows them as
read-only and points to the local command.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from . import report, store
from .targets import ROOT
from .redact import redact

WEB = Path(__file__).parent / "web"
SITE = ROOT / "site"
STATIC_FLAG = "<script>window.GAUNTLET_STATIC = true;</script>"


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(redact(json.dumps(data, default=str)))


def publish(out: Path = SITE) -> dict[str, int]:
    if out.exists():
        shutil.rmtree(out)
    (out / "static").mkdir(parents=True)
    for name in ("styles.css", "app.js", "landing.css", "landing.js"):
        shutil.copy(WEB / name, out / "static" / name)
    for page, target in (("landing.html", "index.html"), ("app.html", "app.html")):
        html = (WEB / page).read_text()
        html = html.replace("</head>", f"  {STATIC_FLAG}\n</head>", 1)
        (out / target).write_text(html)

    summary = report.summary()
    summary["static"] = True
    summary["runs"] = [r for r in summary.get("runs", []) if r["status"] == "done"]
    _write_json(out / "data" / "summary.json", summary)
    # only finished runs: a killed or in-progress run is not a result
    done = [r for r in store.list_runs(100) if r["status"] == "done"]
    _write_json(out / "data" / "runs.json", done)
    runs = 0
    for run in done:
        detail = store.get_run(run["id"])
        if detail:
            _write_json(out / "data" / "runs" / f"{run['id']}.json", detail)
            runs += 1
    (out / "data" / "report.md").write_text(report.building_blocks_markdown())
    from . import known_issues
    _write_json(out / "data" / "issues.json", known_issues.slim_issues())
    drafts = 0
    for finding in store.list_findings():
        (out / "data" / "drafts").mkdir(parents=True, exist_ok=True)
        (out / "data" / "drafts" / f"{finding['id']}.md").write_text(redact(finding["report_md"] or ""))
        drafts += 1
    return {"runs": runs, "findings": drafts}
