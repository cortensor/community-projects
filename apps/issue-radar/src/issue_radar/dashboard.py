"""Single-file interactive HTML dashboard.

``render_dashboard(payload)`` returns one self-contained HTML document: inline
CSS, inline JavaScript, the data embedded as JSON, and no request to any CDN or
font host. It opens from a local file, from GitHub Pages, or from htmlpreview.

What a reader can do with it: filter decisions by text, category, severity,
approval status and "needs info"; open a decision to read its evidence
(rationale, suggested reply, confidence, duplicate) and the staged proposals it
produced; and follow each proposal through the human approval gate
(staged / applied / denied) with the approval-callback trail.
"""

from __future__ import annotations

import json
from typing import Any


def _escape_json_for_html(payload: dict[str, Any]) -> str:
    """JSON that cannot close the script element or open an HTML comment."""

    return (
        json.dumps(payload, ensure_ascii=False, sort_keys=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def dashboard_payload(
    *,
    repo: str,
    decisions: list[dict[str, Any]],
    proposals: list[dict[str, Any]] | None = None,
    approvals: list[dict[str, Any]] | None = None,
    run: dict[str, Any] | None = None,
    source: str = "",
    generated_at: str = "",
    reference: list[dict[str, Any]] | None = None,
    notes: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "title": "Issue Radar — triage dashboard",
        "repo": repo,
        "generated_at": generated_at,
        "source": source,
        "run": run or {},
        "decisions": decisions,
        "proposals": proposals or [],
        "approvals": approvals or [],
        "reference": reference or [],
        "notes": notes or [],
    }


def payload_from_store(
    store: Any,
    *,
    repo: str,
    source: str = "",
    reference: list[dict[str, Any]] | None = None,
    notes: list[str] | None = None,
) -> dict[str, Any]:
    """Build the dashboard payload from a Store (latest decisions, proposals, approvals)."""

    from .models import utc_now

    decisions = [
        {
            "repo": row.repo,
            "number": row.number,
            "issue_title": row.issue_title,
            "issue_updated_at": row.issue_updated_at,
            "decided_at": row.decided_at,
            "run_id": row.run_id,
            "source": row.source,
            "decision": row.decision.model_dump(),
        }
        for _, row in sorted(store.decisions_for(repo).items())
    ]
    last = store.last_run(repo, "triage")
    return dashboard_payload(
        repo=repo,
        decisions=decisions,
        proposals=[p.model_dump() for p in store.proposals_for(repo)],
        approvals=[a.model_dump() for a in store.approvals()],
        run=last.model_dump() if last is not None else None,
        source=source,
        generated_at=utc_now(),
        reference=reference,
        notes=notes,
    )


def render_dashboard(payload: dict[str, Any]) -> str:
    data = _escape_json_for_html(payload)
    title = str(payload.get("title") or "Issue Radar — triage dashboard")
    repo = str(payload.get("repo") or "")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_html(title)} — {_html(repo)}</title>
<style>
:root {{
  --bg: #f5f7fb; --panel: #ffffff; --ink: #172033; --muted: #5b6780;
  --line: #dfe5f0; --accent: #4c3fd1; --accent-soft: #ecebff;
  --p0: #b42318; --p0-bg: #fde7e5; --p1: #b54708; --p1-bg: #fef0c7;
  --p2: #175cd3; --p2-bg: #e6f0ff; --p3: #475467; --p3-bg: #eef1f6;
  --ok: #087443; --ok-bg: #dcfae6; --deny: #b42318; --deny-bg: #fde7e5;
  --staged: #6941c6; --staged-bg: #f1e9ff;
}}
@media (prefers-color-scheme: dark) {{
  :root {{
    --bg: #0e1320; --panel: #151c2c; --ink: #e8edf7; --muted: #98a4bd;
    --line: #273149; --accent: #a79bff; --accent-soft: #23224a;
    --p0-bg: #4a1714; --p1-bg: #452a08; --p2-bg: #14294f; --p3-bg: #222938;
    --ok-bg: #0d3b26; --deny-bg: #4a1714; --staged-bg: #2b1d55;
    --p0: #ffb4ab; --p1: #ffd68a; --p2: #a9c8ff; --p3: #c4ccdb;
    --ok: #8be3b4; --deny: #ffb4ab; --staged: #ccb9ff;
  }}
}}
* {{ box-sizing: border-box; }}
body {{ margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto,
  "Helvetica Neue", Arial, "Noto Sans", sans-serif; background: var(--bg); color: var(--ink);
  line-height: 1.45; }}
header {{ padding: 28px 32px 18px; border-bottom: 1px solid var(--line); background: var(--panel); }}
header h1 {{ margin: 0 0 4px; font-size: 24px; letter-spacing: -0.01em; }}
header .sub {{ color: var(--muted); font-size: 13px; }}
header .source {{ margin-top: 8px; font-size: 12.5px; color: var(--muted); max-width: 980px; }}
main {{ padding: 20px 32px 60px; max-width: 1280px; margin: 0 auto; }}
.stats {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin-bottom: 18px; }}
.card {{ background: var(--panel); border: 1px solid var(--line); border-radius: 12px; padding: 12px 14px; }}
.card .num {{ font-size: 26px; font-weight: 700; letter-spacing: -0.02em; }}
.card .label {{ font-size: 12px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.05em; }}
.toolbar {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; background: var(--panel);
  border: 1px solid var(--line); border-radius: 12px; padding: 12px 14px; margin-bottom: 18px; position: sticky; top: 0; z-index: 5; }}
.toolbar input[type=search] {{ flex: 1 1 240px; min-width: 180px; padding: 8px 10px; border: 1px solid var(--line);
  border-radius: 8px; background: var(--bg); color: var(--ink); font-size: 14px; }}
.toolbar select {{ padding: 8px 10px; border: 1px solid var(--line); border-radius: 8px; background: var(--bg); color: var(--ink); font-size: 13px; }}
.toolbar label.check {{ display: inline-flex; gap: 6px; align-items: center; font-size: 13px; color: var(--muted); }}
.toolbar button {{ padding: 8px 12px; border: 1px solid var(--line); border-radius: 8px; background: var(--accent-soft);
  color: var(--accent); font-weight: 600; cursor: pointer; }}
.toolbar .count {{ margin-left: auto; font-size: 13px; color: var(--muted); }}
h2 {{ font-size: 16px; margin: 26px 0 10px; letter-spacing: 0.01em; }}
h2 .hint {{ font-weight: 400; font-size: 12.5px; color: var(--muted); margin-left: 8px; }}
.decision {{ background: var(--panel); border: 1px solid var(--line); border-radius: 12px; margin-bottom: 10px; overflow: hidden; }}
.decision summary {{ list-style: none; cursor: pointer; padding: 12px 16px; display: flex; gap: 12px; align-items: center; flex-wrap: wrap; }}
.decision summary::-webkit-details-marker {{ display: none; }}
.decision summary .num {{ font-weight: 700; color: var(--accent); min-width: 56px; }}
.decision summary .title {{ flex: 1 1 320px; font-weight: 600; }}
.decision[open] summary {{ border-bottom: 1px solid var(--line); background: var(--accent-soft); }}
.badge {{ display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11.5px; font-weight: 700; letter-spacing: 0.02em; white-space: nowrap; }}
.sev-P0 {{ color: var(--p0); background: var(--p0-bg); }}
.sev-P1 {{ color: var(--p1); background: var(--p1-bg); }}
.sev-P2 {{ color: var(--p2); background: var(--p2-bg); }}
.sev-P3 {{ color: var(--p3); background: var(--p3-bg); }}
.cat {{ background: var(--accent-soft); color: var(--accent); }}
.area {{ background: var(--bg); color: var(--muted); border: 1px solid var(--line); }}
.status-staged {{ color: var(--staged); background: var(--staged-bg); }}
.status-applied {{ color: var(--ok); background: var(--ok-bg); }}
.status-denied {{ color: var(--deny); background: var(--deny-bg); }}
.decision .detail {{ padding: 14px 16px 16px; display: grid; grid-template-columns: 1.4fr 1fr; gap: 18px; }}
@media (max-width: 860px) {{ .decision .detail {{ grid-template-columns: 1fr; }} }}
.detail h4 {{ margin: 0 0 4px; font-size: 12px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.05em; }}
.detail p {{ margin: 0 0 10px; font-size: 14px; }}
.detail .reply {{ white-space: pre-wrap; background: var(--bg); border: 1px solid var(--line); border-radius: 8px; padding: 10px 12px; }}
table {{ width: 100%; border-collapse: collapse; background: var(--panel); border: 1px solid var(--line); border-radius: 12px; overflow: hidden; font-size: 13.5px; }}
th, td {{ text-align: left; padding: 9px 12px; border-bottom: 1px solid var(--line); vertical-align: top; }}
th {{ font-size: 11.5px; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); background: var(--bg); }}
tr:last-child td {{ border-bottom: none; }}
code {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12.5px; }}
.empty {{ color: var(--muted); font-size: 13.5px; padding: 14px; background: var(--panel); border: 1px dashed var(--line); border-radius: 12px; }}
.trail {{ list-style: none; padding: 0; margin: 0; }}
.trail li {{ background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 8px 12px; margin-bottom: 6px; font-size: 13px; }}
.trail .allow {{ color: var(--ok); font-weight: 700; }}
.trail .deny {{ color: var(--deny); font-weight: 700; }}
footer {{ color: var(--muted); font-size: 12px; padding: 0 32px 30px; max-width: 1280px; margin: 0 auto; }}
.hidden {{ display: none !important; }}
</style>
</head>
<body>
<header>
  <h1 id="heading">Issue Radar — triage dashboard</h1>
  <div class="sub" id="subline"></div>
  <div class="source" id="source"></div>
</header>
<main>
  <section class="stats" id="stats" aria-label="Summary"></section>

  <div class="toolbar" role="search">
    <input type="search" id="q" placeholder="Search issue number, title, rationale, reply…" aria-label="Search decisions">
    <select id="f-category" aria-label="Filter by category"><option value="">All categories</option></select>
    <select id="f-severity" aria-label="Filter by severity"><option value="">All severities</option></select>
    <select id="f-status" aria-label="Filter by approval status"><option value="">Any approval status</option>
      <option value="staged">staged</option><option value="applied">applied</option><option value="denied">denied</option>
      <option value="none">no proposals</option></select>
    <label class="check"><input type="checkbox" id="f-needs"> needs info</label>
    <label class="check"><input type="checkbox" id="f-p01"> P0/P1 only</label>
    <button type="button" id="reset">Reset</button>
    <span class="count" id="shown"></span>
  </div>

  <h2>Decisions <span class="hint">click a row for the evidence and the staged proposals it produced</span></h2>
  <section id="decisions"></section>

  <h2>Proposals — human approval gate (local writes) <span class="hint">staged by triage; applied only after an allow-once answer from the approval callback; "run" shows which run staged it</span></h2>
  <section id="proposals"></section>

  <h2>Approval trail <span class="hint">every question OpenMinion's ActionPolicy asked the approval_callback</span></h2>
  <section id="approvals"></section>

  <h2 id="reference-heading" class="hidden">Reference comparison <span class="hint">hand-written reference vs the agent's decision for the same issue text</span></h2>
  <section id="reference" class="hidden"></section>

  <h2 id="notes-heading" class="hidden">Notes</h2>
  <ul id="notes" class="trail"></ul>
</main>
<footer>
  Issue Radar · single-file report — no CDN, no network request; data is embedded in this file.
</footer>
<script id="dashboard-data" type="application/json">{data}</script>
<script>
(function () {{
  "use strict";
  var D = JSON.parse(document.getElementById("dashboard-data").textContent);
  function el(tag, cls, text) {{
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = String(text);
    return n;
  }}
  function badge(text, cls) {{ return el("span", "badge " + cls, text); }}
  var decisions = D.decisions || [];
  var proposals = D.proposals || [];
  var approvals = D.approvals || [];
  var reference = D.reference || [];

  document.getElementById("heading").textContent = D.title || "Issue Radar — triage dashboard";
  var sub = [];
  if (D.repo) sub.push(D.repo);
  if (D.generated_at) sub.push("generated " + D.generated_at);
  document.getElementById("subline").textContent = sub.join(" · ");
  document.getElementById("source").textContent = D.source || "";
  document.title = (D.title || "Issue Radar") + (D.repo ? " — " + D.repo : "");

  var propsByNumber = {{}};
  proposals.forEach(function (p) {{ (propsByNumber[p.number] = propsByNumber[p.number] || []).push(p); }});
  var approvalsByProposal = {{}};
  approvals.forEach(function (a) {{ (approvalsByProposal[a.proposal_id] = approvalsByProposal[a.proposal_id] || []).push(a); }});

  // summary cards
  var counts = {{ P0: 0, P1: 0, P2: 0, P3: 0, dup: 0, info: 0, model: 0, fallback: 0 }};
  decisions.forEach(function (d) {{
    var dec = d.decision || d;
    if (counts[dec.severity] !== undefined) counts[dec.severity] += 1;
    if (dec.duplicate_of) counts.dup += 1;
    if (dec.needs_info) counts.info += 1;
    if (d.source === "fallback") counts.fallback += 1; else counts.model += 1;
  }});
  var pCounts = {{ staged: 0, applied: 0, denied: 0 }};
  proposals.forEach(function (p) {{ pCounts[p.status] = (pCounts[p.status] || 0) + 1; }});
  var aCounts = {{ allow_once: 0, deny: 0 }};
  approvals.forEach(function (a) {{ aCounts[a.decision] = (aCounts[a.decision] || 0) + 1; }});
  var cards = [
    ["Issues", decisions.length],
    ["P0 / P1", counts.P0 + " / " + counts.P1],
    ["P2 / P3", counts.P2 + " / " + counts.P3],
    ["Duplicates", counts.dup],
    ["Needs info", counts.info],
    ["Proposals", proposals.length],
    ["Applied", pCounts.applied || 0],
    ["Denied", pCounts.denied || 0],
    ["Approvals allow / deny", aCounts.allow_once + " / " + aCounts.deny]
  ];
  var stats = document.getElementById("stats");
  cards.forEach(function (c) {{
    var card = el("div", "card");
    card.appendChild(el("div", "num", c[1]));
    card.appendChild(el("div", "label", c[0]));
    stats.appendChild(card);
  }});

  // filter option lists
  var cats = {{}}, sevs = {{}};
  decisions.forEach(function (d) {{
    var dec = d.decision || d;
    if (dec.category) cats[dec.category] = 1;
    if (dec.severity) sevs[dec.severity] = 1;
  }});
  var selCat = document.getElementById("f-category");
  Object.keys(cats).sort().forEach(function (c) {{ var o = el("option", null, c); o.value = c; selCat.appendChild(o); }});
  var selSev = document.getElementById("f-severity");
  Object.keys(sevs).sort().forEach(function (s) {{ var o = el("option", null, s); o.value = s; selSev.appendChild(o); }});

  function proposalTable(list) {{
    if (!list.length) return el("div", "empty", "No proposals match.");
    var table = el("table");
    var thead = el("thead");
    var hr = el("tr");
    ["Proposal", "#", "Kind", "Status", "Detail", "Run", "Approval trail"].forEach(function (h) {{ hr.appendChild(el("th", null, h)); }});
    thead.appendChild(hr); table.appendChild(thead);
    var tbody = el("tbody");
    list.forEach(function (p) {{
      var tr = el("tr");
      tr.appendChild(el("td", null, p.proposal_id));
      tr.appendChild(el("td", null, "#" + p.number));
      tr.appendChild(el("td", null, p.kind));
      var st = el("td"); st.appendChild(badge(p.status, "status-" + p.status)); tr.appendChild(st);
      var detail = p.kind === "label" ? ("label: " + ((p.payload || {{}}).label || ""))
        : ((p.payload || {{}}).body || "");
      tr.appendChild(el("td", null, detail));
      tr.appendChild(el("td", null, p.run_id || "—"));
      var trail = approvalsByProposal[p.proposal_id] || [];
      tr.appendChild(el("td", null, trail.length ? trail.map(function (a) {{
        return a.tool + " → " + a.decision + " (" + a.approval_id + ")";
      }}).join("; ") : "—"));
      tbody.appendChild(tr);
    }});
    table.appendChild(tbody);
    return table;
  }}

  var decisionsEl = document.getElementById("decisions");
  function renderDecisions() {{
    var q = document.getElementById("q").value.trim().toLowerCase();
    var cat = selCat.value, sev = selSev.value, status = document.getElementById("f-status").value;
    var needs = document.getElementById("f-needs").checked;
    var p01 = document.getElementById("f-p01").checked;
    decisionsEl.textContent = "";
    var shown = 0;
    decisions.slice().sort(function (a, b) {{
      var da = a.decision || a, db = b.decision || b;
      var order = {{ P0: 0, P1: 1, P2: 2, P3: 3 }};
      return (order[da.severity] - order[db.severity]) || (a.number - b.number);
    }}).forEach(function (d) {{
      var dec = d.decision || d;
      var mine = propsByNumber[d.number] || [];
      var st = mine.length ? mine.map(function (p) {{ return p.status; }}) : ["none"];
      var text = [d.number, d.issue_title || "", dec.rationale || "", dec.suggested_reply || "", dec.area || ""].join(" ").toLowerCase();
      if (q && text.indexOf(q) === -1) return;
      if (cat && dec.category !== cat) return;
      if (sev && dec.severity !== sev) return;
      if (needs && !dec.needs_info) return;
      if (p01 && dec.severity !== "P0" && dec.severity !== "P1") return;
      if (status) {{
        if (status === "none") {{ if (mine.length) return; }}
        else if (st.indexOf(status) === -1) return;
      }}
      shown += 1;
      var det = el("details", "decision");
      var sum = el("summary");
      sum.appendChild(el("span", "num", "#" + d.number));
      sum.appendChild(el("span", "title", d.issue_title || "(untitled)"));
      sum.appendChild(badge(dec.severity, "sev-" + dec.severity));
      sum.appendChild(badge(dec.category, "cat"));
      sum.appendChild(badge(dec.area || "other", "area"));
      sum.appendChild(badge("conf " + Number(dec.confidence || 0).toFixed(2), "area"));
      if (d.source === "fallback") sum.appendChild(badge("fallback", "area"));
      if (dec.duplicate_of) sum.appendChild(badge("dup #" + dec.duplicate_of, "cat"));
      if (dec.needs_info) sum.appendChild(badge("needs info", "area"));
      if (dec.needs_human) sum.appendChild(badge("needs human", "area"));
      mine.forEach(function (p) {{ sum.appendChild(badge(p.kind + ": " + p.status, "status-" + p.status)); }});
      det.appendChild(sum);

      var body = el("div", "detail");
      var left = el("div");
      left.appendChild(el("h4", null, "Why (evidence)"));
      left.appendChild(el("p", null, dec.rationale || "—"));
      left.appendChild(el("h4", null, "Suggested reply"));
      left.appendChild(el("p", "reply", dec.suggested_reply || "—"));
      if (dec.human_reason) {{
        left.appendChild(el("h4", null, "Why a human is needed"));
        left.appendChild(el("p", null, dec.human_reason));
      }}
      var right = el("div");
      right.appendChild(el("h4", null, "Staged proposals"));
      if (!mine.length) {{
        right.appendChild(el("p", null, "No write proposal was staged for this issue."));
      }} else {{
        mine.forEach(function (p) {{
          var wrap = el("p");
          wrap.appendChild(badge(p.kind + " · " + p.status, "status-" + p.status));
          wrap.appendChild(document.createTextNode(" " + p.proposal_id + " · staged by run " + (p.run_id || "?") + (p.reason ? " — " + p.reason : "")));
          right.appendChild(wrap);
        }});
      }}
      right.appendChild(el("h4", null, "Decision source"));
      right.appendChild(el("p", null, (d.source || "model") + " · run " + (d.run_id || "?") + " · " + (d.decided_at || "")));
      body.appendChild(left); body.appendChild(right);
      det.appendChild(body);
      decisionsEl.appendChild(det);
    }});
    if (!shown) decisionsEl.appendChild(el("div", "empty", "No decisions match the current filters."));
    document.getElementById("shown").textContent = "showing " + shown + " of " + decisions.length + " decisions · " + proposals.length + " proposals · " + approvals.length + " approvals";
    var fstatus = document.getElementById("f-status").value;
    var list = proposals.filter(function (p) {{ return !fstatus || fstatus === "none" ? true : p.status === fstatus; }});
    var pel = document.getElementById("proposals");
    pel.textContent = "";
    pel.appendChild(proposalTable(list));
    if (D.notes && D.notes.length) {{
      document.getElementById("notes-heading").classList.remove("hidden");
      var notes = document.getElementById("notes");
      notes.textContent = "";
      D.notes.forEach(function (n) {{ notes.appendChild(el("li", null, n)); }});
    }}
  }}

  ["q", "f-category", "f-severity", "f-status", "f-needs", "f-p01"].forEach(function (id) {{
    document.getElementById(id).addEventListener("input", renderDecisions);
    document.getElementById(id).addEventListener("change", renderDecisions);
  }});
  document.getElementById("reset").addEventListener("click", function () {{
    document.getElementById("q").value = "";
    document.getElementById("f-category").value = "";
    document.getElementById("f-severity").value = "";
    document.getElementById("f-status").value = "";
    document.getElementById("f-needs").checked = false;
    document.getElementById("f-p01").checked = false;
    renderDecisions();
  }});

  // approval trail
  var trail = document.getElementById("approvals");
  if (!approvals.length) {{
    trail.appendChild(el("div", "empty", "No gated write was proposed in this run, so the approval callback was never asked."));
  }} else {{
    var ul = el("ul", "trail");
    approvals.slice().reverse().forEach(function (a) {{
      var li = el("li");
      li.appendChild(el("span", a.decision === "allow_once" ? "allow" : "deny", a.decision));
      li.appendChild(document.createTextNode(" · " + a.tool + " · proposal " + (a.proposal_id || "—") + " · approval_id " + a.approval_id + " · " + (a.operator || "") + " · " + (a.created_at || "")));
      ul.appendChild(li);
    }});
    trail.appendChild(ul);
  }}

  // reference comparison
  if (reference.length) {{
    document.getElementById("reference-heading").classList.remove("hidden");
    var rel = document.getElementById("reference");
    rel.classList.remove("hidden");
    var t = el("table"); var th = el("thead"); var hr = el("tr");
    ["#", "Agent", "Reference", "Agreement", "Reference rationale"].forEach(function (h) {{ hr.appendChild(el("th", null, h)); }});
    th.appendChild(hr); t.appendChild(th);
    var tb = el("tbody");
    var byNum = {{}};
    decisions.forEach(function (d) {{ byNum[d.number] = d.decision || d; }});
    reference.forEach(function (r) {{
      var a = byNum[r.number] || null;
      var tr = el("tr");
      tr.appendChild(el("td", null, "#" + r.number));
      tr.appendChild(el("td", null, a ? ((a.severity || "—") + " / " + (a.category || "—") + " / " + (a.area || "—")) : "not triaged"));
      tr.appendChild(el("td", null, (r.severity || "—") + " / " + (r.category || "—") + " / " + (r.area || "—")));
      var agree = a ? ((a.severity === r.severity ? "sev ✓" : "sev ✗") + " · " + (a.category === r.category ? "cat ✓" : "cat ✗")) : "—";
      tr.appendChild(el("td", null, agree));
      tr.appendChild(el("td", null, r.rationale || ""));
      tb.appendChild(tr);
    }});
    t.appendChild(tb); rel.appendChild(t);
  }}

  renderDecisions();
}})();
</script>
</body>
</html>
"""


def _html(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
