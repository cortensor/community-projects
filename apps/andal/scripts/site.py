"""Build the project site into _site/ (GitHub Pages and Vercel serve the same folder).

    python scripts/site.py

Every number on the page is read from the committed evidence/*/summary.json; the
reports are the committed REPORT.html files, copied as they are.
"""

import html
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from andal.card import build  # noqa: E402
OUT = ROOT / "_site"
REPO = "https://github.com/PugarHuda/andal"
VIDEO = "TPPqlTSFbqY"
MORE = [  # reports whose headline is not a raw-vs-andal count
    ("portal-v2", "Portal failover chain while all three models returned router_capacity_full"),
]
RUNS = [  # evidence dir, summary key, what is counted, title
    ("portal-oss-20b-t900", "portal/oss-20b", "delivered", "Cortensor Portal, gpt-oss-20b, during a partial service disruption"),
    ("portal-gemma4", "portal/gemma4", "delivered", "Cortensor Portal, Gemma 4, two nights of saturation"),
    ("claude-haiku-control-n3", "claude-haiku", "pass", "Control arm: Claude Haiku 5.5, 3 runs per task"),
    ("openrouter-gpt-oss-20b-n3", "gpt-oss-20b", "pass", "OpenRouter gpt-oss-20b, 3 runs per task (stopped by provider 402s)"),
    ("pilot-gpt-oss-20b", "gpt-oss-20b", "pass", "OpenRouter gpt-oss-20b pilot"),
]


def frac(r: dict, metric: str) -> str:
    k, n = (r["delivered_200"], r["llm_calls"]) if metric == "delivered" else (r["passed"], r["runs"])
    lo, hi = r["delivered_ci95" if metric == "delivered" else "pass_ci95"]
    return f"<b>{k}/{n}</b> <small>[{lo:.0%}–{hi:.0%}]</small>"


def main() -> None:
    shutil.rmtree(OUT, ignore_errors=True)
    (OUT / "evidence").mkdir(parents=True)
    shutil.copy(ROOT / "docs" / "summary.svg", OUT)
    shutil.copy(ROOT / "docs" / "logo.png", OUT)
    rows = []
    for d, key, metric, title in RUNS:
        s = json.loads((ROOT / "evidence" / d / "summary.json").read_text(encoding="utf-8"))
        (OUT / "evidence" / d).mkdir()
        shutil.copy(ROOT / "evidence" / d / "REPORT.html", OUT / "evidence" / d / "index.html")
        what = "calls delivered as HTTP 200" if metric == "delivered" else "tasks passed"
        rows.append(f'<tr><td><a href="evidence/{d}/">{html.escape(title)}</a></td><td>{what}</td>'
                    f'<td>{frac(s[key + "|raw"], metric)}</td><td>{frac(s[key + "|andal"], metric)}</td></tr>')
    more = []
    for d, title in MORE:
        (OUT / "evidence" / d).mkdir()
        shutil.copy(ROOT / "evidence" / d / "REPORT.html", OUT / "evidence" / d / "index.html")
        more.append(f'<li><a href="evidence/{d}/">{html.escape(title)}</a></li>')
    ledgers = sorted(ROOT.glob("evidence/portal-*/ledger.jsonl")) + sorted(ROOT.glob("evidence/trust-gate*/ledger.jsonl"))
    board = []
    for alias, c in sorted(build(ledgers).items(), key=lambda kv: -(kv[1]["andal_ok"] / max(kv[1]["andal_calls"], 1))):
        raw = f'{c["raw_ok"]}/{c["raw_calls"]} <small>{c["raw_ci"]}</small>' if c["raw_calls"] else "-"
        board.append(f'<tr><td>{html.escape(alias)}</td><td>{raw}</td><td>{c["andal_ok"]}/{c["andal_calls"]} <small>{c["andal_ci"]}</small></td>'
                     f'<td>{c["raw_p50_s"] if c["raw_p50_s"] is not None else "-"}</td><td>{c["andal_attempts_mean"]}</td>'
                     f'<td>{html.escape(", ".join(f"{k} {v}" for k, v in c["raw_errors"].items()) or "-")}</td></tr>')
    page = TEMPLATE.replace("{{MORE}}", "\n".join(more)).replace("{{BOARD}}", "\n".join(board))
    page = page.replace("{{ROWS}}", "\n".join(rows)).replace("{{REPO}}", REPO).replace("{{VIDEO}}", VIDEO)
    (OUT / "index.html").write_text(page, encoding="utf-8")
    (OUT / "robots.txt").write_text("User-agent: *\nAllow: /\n", encoding="utf-8")
    print(OUT)


TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Andal: reliable OpenMinion agents on open models</title>
<meta name="description" content="A drop-in reliability gateway, trust gate and conformance bench for OpenMinion agents on Cortensor's open models.">
<link rel="icon" href="logo.png">
<style>
  :root { --bg:#0a0f1d; --panel:#111a2e; --line:#22304f; --text:#e9eef8; --muted:#9aa5bf; --green:#3ddc97; --blue:#6aa8ff; }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:var(--text); font:17px/1.6 "Segoe UI", system-ui, -apple-system, sans-serif; }
  main { max-width: 1040px; margin: 0 auto; padding: 48px 24px 80px; }
  header { display:flex; gap:22px; align-items:center; }
  header img { width:84px; height:84px; border-radius:18px; }
  h1 { font-size: 44px; margin:0; line-height:1.1; }
  .lede { color:var(--muted); font-size:20px; margin:6px 0 0; }
  h2 { font-size: 26px; margin: 56px 0 14px; }
  a { color: var(--blue); }
  .cta { display:flex; flex-wrap:wrap; gap:12px; margin-top:28px; }
  .cta a { text-decoration:none; padding:10px 18px; border-radius:10px; border:1px solid var(--line); background:var(--panel); color:var(--text); font-weight:600; }
  .cta a.primary { background: var(--green); color:#04140c; border-color: var(--green); }
  .video { position:relative; padding-top:56.25%; margin-top:36px; border-radius:16px; overflow:hidden; border:1px solid var(--line); }
  .video iframe { position:absolute; inset:0; width:100%; height:100%; border:0; }
  .figure { background:#fff; border-radius:14px; padding:8px; }
  .figure img { width:100%; display:block; }
  table { width:100%; border-collapse: collapse; font-size:16px; }
  .scroll { overflow-x:auto; }  /* wide tables scroll on phones instead of zooming the page out */
  th, td { text-align:left; padding:12px 10px; border-bottom:1px solid var(--line); vertical-align: top; }
  th { color: var(--muted); font-weight:600; }
  td small { color: var(--muted); }
  .grid { display:grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap:16px; }
  .card { background:var(--panel); border:1px solid var(--line); border-radius:14px; padding:18px 20px; }
  .card h3 { margin:0 0 6px; font-size:18px; }
  .card p { margin:0; color:var(--muted); font-size:15.5px; }
  pre { background:#05080f; border:1px solid var(--line); border-radius:12px; padding:16px 18px; overflow-x:auto; font: 15px/1.55 "Cascadia Mono", Consolas, monospace; }
  footer { margin-top:64px; color:var(--muted); font-size:14px; }
</style>
</head>
<body>
<main>
  <header>
    <img src="logo.png" alt="Andal logo">
    <div>
      <h1>Andal</h1>
      <p class="lede">Indonesian for <i>reliable</i>. A reliability layer for OpenMinion agents on open models, built for Cortensor Hackathon #5.</p>
    </div>
  </header>

  <div class="cta">
    <a class="primary" href="{{REPO}}">Code on GitHub</a>
    <a href="{{REPO}}/blob/master/JUDGES.md">Judges' guide: every claim, one check</a>
    <a href="{{REPO}}/blob/master/WHAT_WE_LEARNED.md">33 findings</a>
    <a href="https://youtu.be/{{VIDEO}}">Video (3 min)</a>
  </div>

  <div class="video"><iframe src="https://www.youtube-nocookie.com/embed/{{VIDEO}}" title="Andal demo video" allow="encrypted-media; picture-in-picture" allowfullscreen loading="lazy"></iframe></div>

  <h2>The problem</h2>
  <p>One OpenMinion turn is 7–10 model calls: a freshness classifier, a task update, the action, a closure judge. Each must come back in an exact tool-call shape. Small open models miss that shape often enough that whole turns fail, and the user sees a canned reply such as <i>"Please restate the current task."</i></p>

  <h2>What Andal does</h2>
  <div class="grid">
    <div class="card"><h3>Gateway</h3><p>A drop-in OpenAI-compatible proxy. It repairs answers it can decode, re-asks with the error when it cannot, fails over across Portal models, hedges slow calls, and labels every repair as lossless, lenient or transport. <code>strict: true</code> turns lenient repairs off.</p></div>
    <div class="card"><h3>Evidence you can replay</h3><p>Every call goes into a hash-chained ledger. Recorded Portal answers replay byte for byte through today's code, offline. <code>andal explain</code> names the cause of each failed turn.</p></div>
    <div class="card"><h3>Trust gate</h3><p>Before a dangerous tool runs, independent validators vote: Cortensor's redundant inference, applied to agent permissions. Deterministic checks run first, because a mistake two models share wins any vote.</p></div>
    <div class="card"><h3>Bench, lint, doctor</h3><p>A conformance bench with Wilson intervals and pass^k, a linter for OpenMinion contract traps, and a doctor that turns a ledger into a tuned per-model profile.</p></div>
  </div>

  <h2>Results</h2>
  <div class="figure"><img src="summary.svg" alt="Raw versus Andal with 95% Wilson intervals for Portal, the Claude Haiku control arm and OpenRouter"></div>
  <div class="scroll"><table>
    <thead><tr><th>Run (click for the full report)</th><th>Counted</th><th>Raw</th><th>With Andal</th></tr></thead>
    <tbody>
{{ROWS}}
    </tbody>
  </table></div>
  <p>More reports:</p>
  <ul>
{{MORE}}
  </ul>
  <p><small>Brackets are 95% Wilson intervals. Where raw and Andal intervals overlap, that run alone does not show a difference; the reports say so. Task-level pass on Portal is still unproven: Portal was saturated while we measured.</small></p>

  <h2>Cortensor Portal reliability, per model</h2>
  <div class="scroll"><table>
    <thead><tr><th>Model</th><th>Raw: HTTP 200, one attempt</th><th>With Andal</th><th>Raw p50 (s)</th><th>Attempts per call</th><th>Raw failures</th></tr></thead>
    <tbody>
{{BOARD}}
    </tbody>
  </table></div>
  <p><small>Every call in the committed Portal and trust-gate ledgers, recomputed by <code>andal card</code>. Raw and Andal are different calls of the same workloads, not paired samples. Measured 2026-12-17 to 12-19, mostly while Portal was saturated: this is a record of those nights, not a standing ranking.</small></p>

  <h2>Check it yourself, offline, without keys</h2>
<pre>git clone {{REPO}} && cd andal
uvx --python 3.12 --from {{REPO}}/releases/download/v0.2.4/andal-0.2.4-py3-none-any.whl andal demo   # one command, attested wheel
# or a dev install:
uv venv --python 3.12 && uv pip install -e ".[dev]"
andal demo                     # recomputes every live number above
bash scripts/judge_check.sh    # every check in JUDGES.md, as a PASS/FAIL table</pre>

  <footer>MIT licensed · openminion 0.1.27 · Built for <a href="https://dorahacks.io/hackathon/2418/detail">Cortensor Hackathon #5</a>. This page is generated from the repository by <code>scripts/site.py</code>.</footer>
</main>
</body>
</html>
"""

if __name__ == "__main__":
    main()
