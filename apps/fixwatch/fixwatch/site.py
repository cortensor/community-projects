"""site/index.html: one self-contained static page of the golden results (`fixwatch site`)."""
from __future__ import annotations

import json
import os
import re
from collections import Counter
from html import escape
from pathlib import Path

from .report import ROOT, SHIPPED, SYMBOL, load_current, load_wheels, not_yet
from .verdict import unverified, vkey

UPSTREAM = "https://github.com/OpenMinion/openminion"
OUT = ROOT / "site" / "index.html"


def _load(name: str) -> dict:
    p = ROOT / "data" / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def ci_run() -> tuple[str, str | None]:
    """(owner/repo, CI run URL) from the README's results line."""
    # shortcut: the run id lives only in README.md; read it from results/ once the matrix job records it there
    readme = ROOT / "README.md"
    m = re.search(r"https://github\.com/([\w.-]+/[\w.-]+)/actions/runs/\d+",
                  readme.read_text(encoding="utf-8") if readme.exists() else "")
    if m:
        return m.group(1), m.group(0)
    return os.environ.get("GITHUB_REPOSITORY", "Dakshhhhh-ops/fixwatch"), None


def last_line(run: dict | None) -> str:
    lines = [x for x in ((run or {}).get("stdout_tail") or "").splitlines() if x.strip()]
    return lines[-1][:300] if lines else ""


def cell(r: dict, v: str) -> str:
    if v in r.get("install_error", {}):
        return "inst"
    return "n/a" if not_yet(r, v) else SYMBOL.get(r["outcome"].get(v, ""), "")


def collect(issues: dict[int, dict], skips: dict[int, dict], source: str = "golden") -> dict:
    """Everything the page shows, from the same files `fixwatch report` reads."""
    accepted, thread, wheels = _load("accepted_fixes.json"), _load("thread_evidence.json"), load_wheels()
    newest = max(json.loads((ROOT / "releases.json").read_text()), key=vkey)
    stored = load_current(source)[0]
    recs = [r for r in stored  # open issues, complete rows only, as in acceptance()
            if r["issue"] in issues and {newest, "dev"} <= r["outcome"].keys()]
    versions = sorted({v for r in recs for v in r["outcome"]}, key=vkey)
    repo, run_url = ci_run()
    rows = []
    for r in recs:
        n, v = r["issue"], r["verdict"]
        first = v.get("first_fixed_in")
        bug = sorted((x for x, o in r["outcome"].items() if o == "BUG" and x != "dev"), key=vkey)
        ev = thread.get(str(n)) or {}
        w = wheels.get(first or "") or {}
        rows.append({
            "n": n, "title": issues[n].get("title", ""), "verdict": v["verdict"], "first": first,
            "cells": [cell(r, x) for x in versions],
            "fix": accepted.get(str(n), []),
            "wheel": w.get("filename"), "sha256": w.get("sha256"),
            "control": (bug[0] if len(bug) == 1 else f"{bug[0]} to {bug[-1]}") if bug else None,
            "verified": ev.get("published_verification"), "held": ev.get("held"),
            "check": r.get("check") or f"checks/{n}.py",
            "fixed_out": last_line((r["runs"].get(first) or [None])[0]) if first else "",
            "bug_out": last_line((r["runs"].get(bug[-1]) or [None])[-1]) if bug else "",
            "bug_v": bug[-1] if bug else None,
        })
    ran = {r["n"] for r in rows}
    shipped = [r for r in rows if r["verdict"] in SHIPPED]
    released = [v for v in versions if v != "dev"]
    hist = Counter(r["first"] for r in shipped)
    span = [v for v in released if hist and vkey(v) >= vkey(min(hist, key=vkey))]
    return {
        "repo": repo, "run_url": run_url, "upstream": UPSTREAM, "versions": versions, "newest": newest,
        "dev_commit": next((r.get("dev_commit") for r in stored if r.get("dev_commit")), None),
        "updated": max((r.get("updated") or "" for r in stored), default="")[:10],
        "counts": {"labelled": len(issues), "checkable": len(rows), "shipped": len(shipped),
                   "unverified": sum(unverified(thread.get(str(r["n"])) or {}) for r in shipped)},
        "hist": [[v, hist.get(v, 0)] for v in span],
        "skips": [{"n": n, **s} for n, s in sorted(skips.items()) if n not in ran],
        "rows": rows,
    }


def _thread_kind(r: dict) -> str:
    return " ".join(k for k, on in (("verified", r["verified"]), ("held", r["held"])) if on) or "none"


def _matrix(d: dict) -> str:
    head = "".join(f'<th scope="col"><span>{escape(v)}</span></th>' for v in d["versions"])
    body = []
    for r in d["rows"]:
        tds = []
        for v, c in zip(d["versions"], r["cells"]):
            cls = {"BUG": "bug", "ok": "ok", "err": "err", "n/a": "na", "~": "flaky", "inst": "err"}.get(c, "blank")
            first = v == r["first"]
            label = f"{v}: {c or 'not tested'}" + (", first fixed" if first else "")
            tds.append(f'<td class="{cls}{" first" if first else ""}" title="{escape(label)}">'
                       f'<span aria-hidden="true">{escape(c)}</span><span class="sr">{escape(label)}</span></td>')
        search = escape(f"{r['n']} {r['title']}".lower())
        body.append(f'<tr data-thread="{_thread_kind(r)}" data-first="{escape(r["first"] or "")}" data-search="{search}">'
                    f'<th scope="row"><button type="button" class="issue" data-n="{r["n"]}" aria-haspopup="dialog">'
                    f'<b>#{r["n"]}</b> <span>{escape(r["title"])}</span></button></th>{"".join(tds)}</tr>')
    return (f'<table id="matrix"><caption class="sr">Check result per issue and release. '
            f'Activate an issue for details.</caption><thead><tr><th scope="col" class="corner">Issue</th>{head}</tr>'
            f'</thead><tbody>{"".join(body)}</tbody></table>')


def _hist(d: dict) -> str:
    top = max((c for _, c in d["hist"]), default=1) or 1
    items = "".join(
        f'<li><button type="button" class="bar" data-first="{escape(v)}" aria-label="{escape(v)}: {c} issues, show in matrix">'
        f'<span class="bv">{escape(v)}</span><span class="track"><span style="width:{c / top * 100:.1f}%"></span></span>'
        f'<span class="bc">{c}</span></button></li>' for v, c in d["hist"])
    return f'<ol class="hist">{items}</ol>'


def _skips(d: dict) -> str:
    rows = "".join(f'<tr><th scope="row"><a href="{UPSTREAM}/issues/{s["n"]}">#{s["n"]}</a></th>'
                   f'<td><code>{escape(s["status"])}</code></td><td>{escape(s["reason"])}</td></tr>' for s in d["skips"])
    return f'<table class="skips"><thead><tr><th scope="col">Issue</th><th scope="col">Reason type</th><th scope="col">Why</th></tr></thead><tbody>{rows}</tbody></table>'


def render(d: dict) -> str:
    c = d["counts"]
    run = (f'<a href="{escape(d["run_url"])}">CI run {escape(d["run_url"].rsplit("/", 1)[-1])}</a>' if d["run_url"]
           else "a local run")
    dev = f' and <code>dev</code> {escape(d["dev_commit"][:7])}' if d["dev_commit"] else ""
    firsts = "".join(f'<option value="{escape(v)}">{escape(v)}</option>' for v, n in d["hist"] if n)
    data = json.dumps(d, ensure_ascii=False).replace("<", "\\u003c")  # no <!-- or </script> can reach the HTML parser
    subs = {
        "RUN": run, "DEV": dev, "NEWEST": escape(d["newest"]), "UPDATED": escape(d["updated"]),
        "LABELLED": str(c["labelled"]), "CHECKABLE": str(c["checkable"]), "SHIPPED": str(c["shipped"]),
        "UNVERIFIED": str(c["unverified"]), "NSKIPS": str(len(d["skips"])), "REPO": escape(d["repo"]),
        "MATRIX": _matrix(d), "HIST": _hist(d), "SKIPS": _skips(d), "FIRSTS": firsts, "DATA": data,
    }
    return re.sub(r"\{\{(\w+)\}\}", lambda m: subs[m.group(1)], TEMPLATE)


def write(source: str = "golden", out: Path = OUT) -> Path:
    from .cli import GOLDEN_SKIPS, load_issues, load_refusals
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(collect(load_issues(), load_refusals(GOLDEN_SKIPS), source)), encoding="utf-8", newline="\n")
    return out


TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>Fixwatch: awaiting-release issues checked on every OpenMinion wheel</title>
<style>
:root{--bg:#fafaf8;--panel:#fff;--text:#1c1e21;--muted:#565c63;--line:#dcdcd5;--accent:#1f55a6;
--bug-bg:#f7dcd5;--bug:#7d1c0e;--ok-bg:#d9eedd;--ok:#14532d;--err-bg:#e6e6e3;--err:#383a3d;--first:#1c1e21;
font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;line-height:1.5;color:var(--text);background:var(--bg)}
@media (prefers-color-scheme:dark){:root{--bg:#141619;--panel:#1c1f23;--text:#e7e7e4;--muted:#a3a9b0;--line:#33373d;
--accent:#93b6ff;--bug-bg:#4b2119;--bug:#ffd3c9;--ok-bg:#173623;--ok:#c2ebcc;--err-bg:#2f3237;--err:#d5d7da;--first:#e7e7e4}}
*{box-sizing:border-box}
body{margin:0}
.wrap{max-width:1180px;margin:0 auto;padding:1.25rem}
a{color:var(--accent)}
a:focus-visible,button:focus-visible,select:focus-visible,input:focus-visible,[tabindex]:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
code{font-family:ui-monospace,"Cascadia Mono",Consolas,monospace;font-size:.9em}
h1{font-size:1.6rem;margin:.5rem 0 .25rem;letter-spacing:-.01em}
h2{font-size:1.2rem;margin:2.25rem 0 .5rem}
.lede{color:var(--muted);margin:0 0 1rem;max-width:62ch}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:.75rem;margin:1rem 0;padding:0}
.stats div{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:.75rem 1rem}
.stats dt{color:var(--muted);font-size:.85rem}
.stats dd{margin:0;font-size:1.9rem;font-weight:650;font-variant-numeric:tabular-nums}
.meta{color:var(--muted);font-size:.9rem}
.filters{display:flex;flex-wrap:wrap;gap:.75rem 1.25rem;align-items:end;margin:.75rem 0}
.filters fieldset{min-width:0;border:0;margin:0;padding:0;display:flex;flex-wrap:wrap;gap:.35rem}
.filters legend,.filters label{font-size:.85rem;color:var(--muted);padding:0;margin-bottom:.25rem}
.seg input{position:absolute;opacity:0}
.seg label{display:inline-block;border:1px solid var(--line);background:var(--panel);color:var(--text);border-radius:999px;
padding:.3rem .8rem;margin:0;font-size:.9rem;cursor:pointer}
.seg input:checked+label{background:var(--text);color:var(--bg);border-color:var(--text)}
.seg input:focus-visible+label{outline:2px solid var(--accent);outline-offset:2px}
select,input[type=search]{font:inherit;font-size:.95rem;color:var(--text);background:var(--panel);border:1px solid var(--line);
border-radius:6px;padding:.3rem .5rem;min-height:2.1rem}
.field{display:flex;flex-direction:column}
.legend{display:flex;flex-wrap:wrap;gap:.5rem 1rem;font-size:.85rem;color:var(--muted);margin:.25rem 0 .5rem;padding:0;list-style:none}
.legend span{display:inline-block;min-width:2.4em;text-align:center;border-radius:3px;margin-right:.3rem;font-size:.75rem;padding:0 .2rem}
.scroll{overflow:auto;max-height:75vh;border:1px solid var(--line);border-radius:8px;background:var(--panel)}
#matrix{border-collapse:separate;border-spacing:0;font-size:.78rem;font-variant-numeric:tabular-nums}
#matrix thead th{position:sticky;top:0;z-index:2;background:var(--panel);border-bottom:1px solid var(--line);
font-weight:600;color:var(--muted);padding:.45rem .15rem;white-space:nowrap}
#matrix th.corner{left:0;z-index:3;text-align:left;padding-left:.6rem}
#matrix tbody th{position:sticky;left:0;z-index:1;background:var(--panel);text-align:left;font-weight:400;padding:0;border-bottom:1px solid var(--line)}
#matrix tbody th,#matrix th.corner{width:17rem;min-width:17rem;max-width:17rem;border-right:1px solid var(--line)}
.issue{all:unset;box-sizing:border-box;display:block;width:100%;padding:.3rem .6rem;cursor:pointer;
white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:.85rem}
.issue:hover span{text-decoration:underline}
.issue:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
.issue b{font-weight:600;font-variant-numeric:tabular-nums}
#matrix td{min-width:2.7rem;height:2rem;text-align:center;border-bottom:1px solid var(--line);border-left:1px solid var(--bg)}
td.bug{background:var(--bug-bg);color:var(--bug);font-weight:600}
td.ok{background:var(--ok-bg);color:var(--ok)}
td.err,td.flaky{background:var(--err-bg);color:var(--err)}
td.na,td.blank{color:var(--muted)}
td.first{box-shadow:inset 0 0 0 2px var(--first);font-weight:700}
tr[hidden]{display:none}
#count{font-size:.9rem;color:var(--muted);margin:.25rem 0 .5rem}
.empty{padding:1rem;color:var(--muted)}
.hist{list-style:none;padding:0;margin:0;max-width:640px}
.bar{all:unset;box-sizing:border-box;display:grid;grid-template-columns:4.5rem 1fr 2rem;gap:.6rem;align-items:center;width:100%;
padding:.2rem .3rem;border-radius:4px;cursor:pointer;font-variant-numeric:tabular-nums}
.bar:hover{background:var(--panel)}
.bar:focus-visible{outline:2px solid var(--accent)}
.bv{font-size:.85rem;color:var(--muted)}
.track{height:.9rem;background:var(--err-bg);border-radius:2px;overflow:hidden}
.track span{display:block;height:100%;background:var(--accent)}
.bc{text-align:right;font-weight:600}
.skips{border-collapse:collapse;width:100%;font-size:.9rem}.skips td:last-child{overflow-wrap:anywhere}.skips th,.skips td:nth-child(2){white-space:nowrap}
.skips th,.skips td{text-align:left;vertical-align:top;padding:.45rem .5rem;border-bottom:1px solid var(--line)}
.skips thead th{color:var(--muted);font-weight:600}
dialog{border:1px solid var(--line);border-radius:10px;background:var(--panel);color:var(--text);padding:0;
width:min(720px,calc(100vw - 1.5rem));max-height:calc(100vh - 2rem)}
dialog::backdrop{background:rgba(0,0,0,.45)}
.dhead{display:flex;gap:1rem;justify-content:space-between;align-items:start;padding:1rem 1.25rem .5rem;position:sticky;top:0;background:var(--panel)}
.dhead h2{margin:0;font-size:1.1rem}
.close{font:inherit;background:none;border:1px solid var(--line);color:var(--text);border-radius:6px;padding:.25rem .6rem;cursor:pointer}
.dbody{padding:0 1.25rem 1.25rem}
.dbody dl{display:grid;grid-template-columns:11rem 1fr;gap:.5rem 1rem;margin:0}
.dbody dt{color:var(--muted);font-size:.9rem}
.dbody dd{margin:0;overflow-wrap:anywhere}
.out{display:block;white-space:pre-wrap;background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:.4rem .5rem;font-size:.8rem}
footer{border-top:1px solid var(--line);margin-top:3rem;color:var(--muted);font-size:.9rem}
pre{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:.75rem 1rem;overflow:auto;color:var(--text)}
@media (max-width:720px){.wrap{padding:1rem}.stats{grid-template-columns:repeat(2,minmax(0,1fr))}.stats dd{font-size:1.5rem}
#matrix tbody th,#matrix th.corner{width:9.5rem;min-width:9.5rem;max-width:9.5rem}
.dbody dl{grid-template-columns:1fr;gap:.1rem}.dbody dd{margin-bottom:.5rem}}
@media (prefers-reduced-motion:no-preference){dialog[open]{animation:in .15s ease-out}@keyframes in{from{opacity:0;transform:translateY(6px)}}}
</style>
</head>
<body>
<div class="wrap">
<header>
<h1>Fixwatch</h1>
<p class="lede">Open <code>status:awaiting-release</code> issues in <a href="https://github.com/OpenMinion/openminion">OpenMinion/openminion</a>, each with a check script run on every released wheel since the issue was reported.</p>
<dl class="stats">
<div><dt>Issues labelled awaiting-release</dt><dd>{{LABELLED}}</dd></div>
<div><dt>Checkable from an installed wheel</dt><dd>{{CHECKABLE}}</dd></div>
<div><dt>Fix shipped in a released wheel</dt><dd>{{SHIPPED}}</dd></div>
<div><dt>No published-package verification in the thread yet</dt><dd>{{UNVERIFIED}}</dd></div>
</dl>
<p class="meta">From {{RUN}}: openminion up to {{NEWEST}}{{DEV}}, 3 runs per cell. Results updated {{UPDATED}}. A check tests the accepted fix's code path, not the maintainer's full acceptance checklist.</p>
<p class="meta">The <code>fixwatch ask</code> agent, built on the OpenMinion SDK, has run on Cortensor's own network through the Cortensor Portal, and plain code accepted its answer: <a href="https://github.com/{{REPO}}/tree/main/portal">the run and what broke on the way</a>.</p>
</header>
<main>
<section aria-labelledby="h-matrix">
<h2 id="h-matrix">Version matrix</h2>
<ul class="legend">
<li><span style="background:var(--bug-bg);color:var(--bug)">BUG</span>bug every run</li>
<li><span style="background:var(--ok-bg);color:var(--ok)">ok</span>fixed every run</li>
<li><span style="background:var(--err-bg);color:var(--err)">err</span>check could not run</li>
<li><span>n/a</span>code not in this release yet</li>
<li><span style="box-shadow:inset 0 0 0 2px var(--first)">&nbsp;</span>first fixed release</li>
</ul>
<form class="filters" role="search" aria-label="Filter issues" onsubmit="return false">
<fieldset class="seg"><legend>Thread</legend>
<input type="radio" name="thread" id="t-all" value="" checked><label for="t-all">All</label>
<input type="radio" name="thread" id="t-none" value="none"><label for="t-none">No verification in thread yet</label>
<input type="radio" name="thread" id="t-held" value="held"><label for="t-held">Held</label>
<input type="radio" name="thread" id="t-ver" value="verified"><label for="t-ver">Already verified</label>
</fieldset>
<div class="field"><label for="first">First fixed in</label><select id="first"><option value="">Any release</option>{{FIRSTS}}</select></div>
<div class="field"><label for="q">Search</label><input type="search" id="q" placeholder="Number or title words" autocomplete="off"></div>
</form>
<p id="count" aria-live="polite"></p>
<div class="scroll" tabindex="0" role="region" aria-label="Version matrix, scrolls in both directions">{{MATRIX}}<p class="empty" id="empty" hidden>No issues match these filters.</p></div>
</section>
<section aria-labelledby="h-hist">
<h2 id="h-hist">First fixed in</h2>
<p class="meta">Release in which each shipped fix first shows. Select a bar to filter the matrix.</p>
{{HIST}}
</section>
<section aria-labelledby="h-skips">
<h2 id="h-skips">Not checkable from a wheel ({{NSKIPS}})</h2>
<p class="meta">Each has a typed reason, from <code>data/golden_skips.json</code>.</p>
{{SKIPS}}
</section>
</main>
<footer>
<h2>Reproduce</h2>
<p>Every number above is computed from <code>results/golden/</code> and <code>data/</code> in <a href="https://github.com/{{REPO}}">{{REPO}}</a>. To run the checks yourself (Python 3.11+ and <a href="https://docs.astral.sh/uv/">uv</a>):</p>
<pre><code>git clone https://github.com/{{REPO}} &amp;&amp; cd fixwatch
uv sync
uv run fixwatch matrix --source golden --repeats 3
uv run fixwatch report --source golden
uv run fixwatch site   # writes site/index.html</code></pre>
<p>Stored cells are reused. To re-run one issue, delete <code>results/golden/N.json</code> and run <code>uv run fixwatch matrix --source golden --issue N</code>.</p>
</footer>
</div>
<dialog id="detail" aria-labelledby="d-title">
<div class="dhead"><h2 id="d-title"></h2><button type="button" class="close" id="d-close">Close</button></div>
<div class="dbody" id="d-body"></div>
</dialog>
<script type="application/json" id="data">{{DATA}}</script>
<script>
(function(){
var D=JSON.parse(document.getElementById('data').textContent);
var byN={};D.rows.forEach(function(r){byN[r.n]=r});
var rows=[].slice.call(document.querySelectorAll('#matrix tbody tr'));
var q=document.getElementById('q'),first=document.getElementById('first'),count=document.getElementById('count');
function thread(){var c=document.querySelector('input[name=thread]:checked');return c?c.value:''}
function apply(){
  var t=thread(),f=first.value,s=q.value.trim().toLowerCase(),shown=0;
  rows.forEach(function(tr){
    var ok=(!t||tr.dataset.thread.split(' ').indexOf(t)>=0)&&(!f||tr.dataset.first===f)&&(!s||tr.dataset.search.indexOf(s)>=0);
    tr.hidden=!ok;if(ok)shown++;
  });
  count.textContent='Showing '+shown+' of '+rows.length+' issues';
  document.getElementById('empty').hidden=shown>0;
}
document.querySelectorAll('input[name=thread]').forEach(function(i){i.addEventListener('change',apply)});
first.addEventListener('change',apply);q.addEventListener('input',apply);
document.querySelectorAll('.bar').forEach(function(b){b.addEventListener('click',function(){
  first.value=b.dataset.first;apply();document.getElementById('h-matrix').scrollIntoView();first.focus();
})});
function el(tag,attrs){var e=document.createElement(tag);for(var k in attrs||{})e.setAttribute(k,attrs[k]);
  for(var i=2;i<arguments.length;i++){var c=arguments[i];if(c==null||c===false)continue;
    e.appendChild(typeof c==='string'||typeof c==='number'?document.createTextNode(String(c)):c)}return e}
function link(href,text){return el('a',{href:href},text)}
function join(items,sep){var f=document.createDocumentFragment();items.forEach(function(x,i){if(i)f.appendChild(document.createTextNode(sep));f.appendChild(x)});return f}
var dlg=document.getElementById('detail'),body=document.getElementById('d-body'),opener=null;
function open(n){
  var r=byN[n],gh='https://github.com/'+D.repo+'/blob/main/';
  var title=document.getElementById('d-title');title.textContent='';
  title.appendChild(link(D.upstream+'/issues/'+r.n,'#'+r.n+' '+r.title));
  var dl=el('dl');
  function row(k,v){dl.appendChild(el('dt',null,k));dl.appendChild(el('dd',null,v))}
  row('Verdict',r.verdict+(r.first?', first fixed in '+r.first:''));
  row('Accepted fix',r.fix.length?join(r.fix.map(function(p){return link(D.upstream+'/pull/'+p,'#'+p)}),' + '):'not recorded');
  row('First wheel',r.wheel?el('span',null,r.wheel,el('br'),el('code',null,'sha256 '+r.sha256)):(r.first||'none'));
  row('BUG on (control)',r.control||'none');
  var v=r.verified,h=r.held,th=[];
  if(v)th.push(el('span',null,'Verified on '+(v.versions||[]).join(', ')+(v.by?' by '+v.by:'')+' (',link(v.url,'comment'),')'));
  if(h)th.push(el('span',null,'Held: '+h.reason,h.url?el('span',null,' (',link(h.url,'comment'),')'):null));
  row('Thread',th.length?join(th,'; '):'No published-package verification yet, not held');
  row('Check',el('span',null,link(gh+r.check,r.check),' and ',link(gh+'results/golden/'+r.n+'.json','results/golden/'+r.n+'.json')));
  if(r.fixed_out)row('First FIXED run ('+r.first+')',el('code',{class:'out'},r.fixed_out));
  if(r.bug_out)row('Last BUG run ('+r.bug_v+')',el('code',{class:'out'},r.bug_out));
  body.textContent='';body.appendChild(dl);
  if(dlg.showModal){dlg.showModal()}else{dlg.setAttribute('open','')}
  document.getElementById('d-close').focus();
}
document.getElementById('matrix').addEventListener('click',function(e){
  var b=e.target.closest('.issue');if(b){opener=b;open(+b.dataset.n)}
});
document.getElementById('d-close').addEventListener('click',function(){dlg.close()});
dlg.addEventListener('click',function(e){if(e.target===dlg)dlg.close()});
dlg.addEventListener('close',function(){if(opener)opener.focus()});
apply();
})();
</script>
</body>
</html>
"""
