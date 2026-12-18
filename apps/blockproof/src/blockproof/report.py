"""Static evidence report rendering. No external assets."""
from __future__ import annotations

import html


def render_report(payload: dict, provider_label: str) -> str:
    s = payload["score"]
    rows = []
    for r in payload["results"]:
        status = "PASS" if r["passed"] else "FAIL"
        cls = "pass" if r["passed"] else "fail"
        rows.append(
            f'<tr><td>{html.escape(r["task_id"])}</td><td>{html.escape(r["block"])}</td>'
            f'<td class="{cls}">{status}</td><td>{html.escape(r["detail"])}</td>'
            f'<td>{html.escape(str(r["elapsed_ms"]))} ms</td></tr>'
        )
    probes = payload.get("sdk_probes", [])
    probe_rows = "".join(
        f'<tr><td>{html.escape(pr["probe_id"])}</td><td>{html.escape(pr["block"])}</td>'
        f'<td class="{"pass" if pr["passed"] else "fail"}">{"PASS" if pr["passed"] else "FAIL"}</td>'
        f'<td>{html.escape(pr["detail"])}</td><td>{html.escape(str(pr["elapsed_ms"]))} ms</td></tr>'
        for pr in probes
    )
    probe_section = ""
    if probes:
        ps = payload.get("probe_score", {})
        probe_section = (
            f'<h2>Deterministic SDK probes {ps.get("passed", 0)}/{ps.get("total", 0)}</h2>'
            '<p class="sub">Public-surface checks with no model call. They prove the '
            'surface works, not that a model used it well.</p>'
            '<div class="table-wrap"><table><thead><tr><th>Probe</th><th>Block</th>'
            '<th>Result</th><th>Evidence</th><th>Time</th></tr></thead>'
            f'<tbody>{probe_rows}</tbody></table></div>'
        )
    blocks = "".join(
        f'<li><span>{html.escape(name)}</span><strong>{v["passed"]}/{v["total"]}</strong></li>'
        for name, v in sorted(s["by_block"].items())
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>BlockProof evidence report</title>
<style>
:root{{--bg:#f7f7f4;--surface:#fff;--text:#171a1d;--muted:#5c646b;--line:#dfe3e0;--accent:#0f766e;--fail:#b42318}}
@media (prefers-color-scheme:dark){{:root{{--bg:#101315;--surface:#171b1e;--text:#eef1f2;--muted:#a7b0b5;--line:#2b3236;--accent:#2dd4bf;--fail:#ff8a7a}}}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--text);font:16px/1.55 system-ui,sans-serif}}
main{{max-width:960px;margin:0 auto;padding:40px 20px 64px}}
h1{{font-size:clamp(28px,5vw,44px);line-height:1.08;margin:0 0 8px;letter-spacing:-.02em}}
.sub{{color:var(--muted);margin:0 0 28px}}
.score{{display:flex;gap:20px;align-items:baseline;background:var(--surface);border:1px solid var(--line);border-radius:16px;padding:22px;margin-bottom:20px;flex-wrap:wrap}}
.score b{{font-size:52px;line-height:1;color:var(--accent)}}
ul{{list-style:none;padding:0;margin:0;display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}}
li{{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:12px;display:flex;justify-content:space-between}}
.table-wrap{{overflow-x:auto;background:var(--surface);border:1px solid var(--line);border-radius:16px;margin-top:20px}}
table{{border-collapse:collapse;width:100%;min-width:640px}}th,td{{text-align:left;padding:12px 14px;border-bottom:1px solid var(--line);vertical-align:top}}
th{{color:var(--muted);font-size:13px;text-transform:uppercase;letter-spacing:.06em}}
.pass{{color:var(--accent);font-weight:700}}.fail{{color:var(--fail);font-weight:700}}
code{{word-break:break-all}}footer{{color:var(--muted);margin-top:20px;font-size:14px}}
</style></head><body><main>
<h1>BlockProof evidence report</h1>
<p class="sub">Deterministic checks over a real OpenMinion run. Provider: {html.escape(provider_label)}. The model never grades itself.</p>
<section class="score"><b>{s["passed"]}/{s["total"]}</b><span>{s["percent"]}% of building-block tasks passed</span></section>
<ul>{blocks}</ul>
<div class="table-wrap"><table><thead><tr><th>Task</th><th>Block</th><th>Result</th><th>Evidence</th><th>Time</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div>
{probe_section}
<footer>Evidence SHA-256: <code>{html.escape(payload["evidence_sha256"])}</code></footer>
</main></body></html>
"""
