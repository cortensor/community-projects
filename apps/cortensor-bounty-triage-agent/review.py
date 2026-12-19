"""Build a self-contained review page only after every capture passes replay."""
import json
from html import escape
from pathlib import Path

from replay import replay

ROOT = Path(__file__).resolve().parent / "examples"
CASES = {
    1218: ("Assigned issue", "Coordinate with the assignee before starting a fix."),
    1236: ("Unassigned issue", "Reproduce the reported behavior and confirm scope before coding."),
    327: ("Closed issue", "Read the resolution before opening related work."),
}


def render_review():
    cards = []
    for number, (label, action) in CASES.items():
        data = json.loads((ROOT / f"issue-{number}.json").read_text(encoding="utf-8"))
        report = replay(data)
        if report.repo != "openminion/openminion" or report.issue_number != number:
            raise ValueError("Capture identity differs from its file name")
        issue, run = data["issue"], data["runtime"]
        owners = ", ".join("@" + name for name in issue["assignees"]) or "Unassigned"
        turns = "".join(
            f'<li>{escape(str(t["run_state"]))} · <code>{escape(str(t["run_id"]))}</code></li>'
            for t in run["turns"]
        )
        title = escape(issue["title"])
        cards.append(f"""
<article class="{report.verdict}" id="issue-{number}">
  <div class="row"><a href="https://github.com/openminion/openminion/issues/{number}" target="_blank"
    rel="noopener noreferrer">#{number} ↗</a><b>{report.verdict}</b></div>
  <h2>{label}</h2><p class="title">{title}</p>
  <dl>
    <dt>State</dt><dd>{escape(issue['state'])}</dd>
    <dt>Assignment</dt><dd>{escape(owners)}</dd>
    <dt>Comments / signals</dt><dd>{issue['comments']} / {issue['attempt_claim_count']}</dd>
    <dt>Competition</dt><dd>{report.competition_level}</dd>
    <dt>Attempts / elapsed</dt><dd>{run['attempts']} / {run['elapsed_seconds']} s</dd>
  </dl>
  <h3>Model summary</h3><p>{escape(report.summary)}</p>
  <section><h3>Suggested next step</h3>{action}</section>
  <details><summary>Inspect recorded evidence</summary>
    <h3>Captured</h3>{escape(run['fetched_at'])}
    <h3>Configured model</h3>{escape(run['model'])}
    <h3>SDK turns in order</h3><ol>{turns}</ol>
    <h3>Final assistant reply</h3><pre>{escape(data['raw_llm_reply'])}</pre>
    <h3>Rule comparison</h3><pre>{escape(json.dumps(data['verification'], indent=2))}</pre>
  </details>
</article>""")
    return PAGE.replace("<!--cases-->", "".join(cards))


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>OpenMinion issue review · Cortensor Bounty &amp; PR Triage</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#0b1220;color:#ecf3fe;font:16px/1.55 system-ui,sans-serif}
main{max-width:1300px;padding:36px 4%;margin:auto}
.row,header,footer{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:12px}
header,footer{color:#bbcadf;font-size:14px}
header{padding-bottom:20px;border-bottom:1px solid #344256}
strong,a,summary{color:#92d8ff}
a,summary{font-weight:650;text-underline-offset:4px}
h1{font-size:clamp(30px,4vw,48px);line-height:1.1;letter-spacing:-.035em;margin:34px 0 14px}
p{margin:0;color:#ccdaed}
.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:18px;margin:28px 0;align-items:start}
article{--tone:#ffcc70;padding:22px;border:1px solid #314057;border-top:3px solid var(--tone);border-radius:14px;background:#121e30;overflow-wrap:anywhere}
.GO{--tone:#6ee7bd}.SKIP{--tone:#ff9da8}
b{color:var(--tone);font:700 15px ui-monospace,monospace}
h2{font-size:23px;letter-spacing:-.02em;margin:18px 0 6px}
.title{font-size:14px;min-height:6.2em}
dl{display:grid;grid-template-columns:auto 1fr;gap:7px 8px;border-block:1px solid #344256;padding:16px 0;font-size:14px}
dt{color:#abbdd4}dd{margin:0;text-align:right;font-weight:600}
h3{font-size:12px;letter-spacing:.08em;text-transform:uppercase;margin:18px 0 6px;color:#aebed6}
section{border-left:2px solid var(--tone);padding-left:12px;margin:23px 0}
section h3{color:var(--tone)}
details{border-top:1px solid #344256;padding-top:14px;font-size:14px}
summary{cursor:pointer}pre,code{white-space:pre-wrap;font-size:13px;overflow-wrap:anywhere}
pre{background:#091220;padding:12px;border-radius:8px}ol{padding-left:20px}
@media(max-width:970px){.grid{grid-template-columns:1fr}.title{min-height:0}}
</style></head><body><main>
<header><strong>Cortensor Bounty &amp; PR Triage</strong><span>Recorded runs · 17 Dec 2026 · OpenMinion 0.1.27</span></header>
<h1>Which issue is worth investigating?</h1>
<p>One quiet issue already has an owner. Compare it with an unassigned report and a closed bug.</p>
<p>These snapshots passed local validation when this page was built. Opening it makes no model calls.</p>
<div class="grid"><!--cases--></div>
<footer><span>GO means investigate. Confirm ownership, scope and bounty terms before contributing.</span>
<a href="https://github.com/QZIRAN/cortensor-bounty-triage-agent#setup--run">Reproduce with Python ↗</a></footer>
</main></body></html>
"""


if __name__ == "__main__":
    (ROOT / "review.html").write_text(render_review(), encoding="utf-8")
