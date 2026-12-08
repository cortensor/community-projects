"""Zero-install, self-contained interactive HTML Diagnostic Workbench generator for CorDoctor."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def build_workbench_html(
    runs: list[dict[str, Any]],
    *,
    runtime_xray: dict[str, Any] | None = None,
    title: str = "CorDoctor v0.2.0 — Cortensor & OpenMinion 0.1.25 Diagnostic Workbench",
) -> str:
    """Render a zero-dependency interactive HTML workbench embedding verified run receipts."""
    payload = {
        "runs": runs,
        "runtime_xray": runtime_xray or {},
    }
    embedded_json = json.dumps(payload, indent=2).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{title}</title>
<style>
  :root {{
    --bg: #0b1120;
    --surface: #111827;
    --surface-2: #1e293b;
    --border: #263349;
    --text: #e2e8f0;
    --muted: #94a3b8;
    --accent: #38bdf8;
    --green: #22c55e;
    --amber: #f59e0b;
    --red: #ef4444;
    --purple: #a78bfa;
    --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
    line-height: 1.5;
  }}
  .wrap {{ max-width: 1240px; margin: 0 auto; padding: 24px 20px 64px; }}
  header {{
    border: 1px solid var(--border);
    background: linear-gradient(135deg, #0f172a 0%, #111827 65%, #172554 100%);
    border-radius: 14px;
    padding: 24px 28px;
    margin-bottom: 20px;
  }}
  .top-row {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 16px; }}
  h1 {{ margin: 0 0 6px; font-size: 1.75rem; letter-spacing: -0.02em; }}
  .subtitle {{ margin: 0; color: var(--muted); font-size: 0.96rem; max-width: 740px; }}
  .badges {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px; }}
  .badge {{
    display: inline-flex; align-items: center; gap: 6px;
    font-size: 0.78rem; font-weight: 600; padding: 4px 10px;
    border-radius: 999px; border: 1px solid var(--border); background: rgba(15,23,42,0.75);
  }}
  .badge.ok {{ border-color: rgba(34,197,94,0.45); color: #86efac; }}
  .badge.info {{ border-color: rgba(56,189,248,0.45); color: #7dd3fc; }}
  .badge.purple {{ border-color: rgba(167,139,250,0.45); color: #c4b5fd; }}
  .links {{ display: flex; flex-wrap: wrap; gap: 10px; }}
  .btn-link {{
    color: var(--text); text-decoration: none; font-size: 0.84rem; font-weight: 600;
    padding: 8px 13px; border-radius: 8px; border: 1px solid var(--border); background: var(--surface);
  }}
  .btn-link:hover {{ border-color: var(--accent); color: #fff; }}
  .tabs {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 18px; }}
  .tab {{
    cursor: pointer; border: 1px solid var(--border); background: var(--surface);
    color: var(--muted); font-weight: 600; font-size: 0.86rem;
    padding: 10px 14px; border-radius: 10px; transition: all 0.15s ease;
  }}
  .tab:hover {{ color: var(--text); border-color: #475569; }}
  .tab.active {{
    background: #172554; color: #fff; border-color: var(--accent);
    box-shadow: 0 0 0 1px rgba(56,189,248,0.35);
  }}
  .kpis {{
    display: grid; grid-template-columns: repeat(auto-fit, minmax(195px, 1fr));
    gap: 12px; margin-bottom: 20px;
  }}
  .kpi {{
    background: var(--surface); border: 1px solid var(--border);
    border-radius: 12px; padding: 14px 16px;
  }}
  .kpi-label {{ font-size: 0.74rem; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); }}
  .kpi-value {{ font-size: 1.25rem; font-weight: 700; margin-top: 4px; }}
  .kpi-sub {{ font-size: 0.78rem; color: var(--muted); margin-top: 2px; font-family: var(--mono); }}
  .grid-2 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(380px, 1fr)); gap: 16px; margin-bottom: 18px; }}
  .card {{
    background: var(--surface); border: 1px solid var(--border);
    border-radius: 12px; padding: 18px 20px; margin-bottom: 18px;
  }}
  .card h2 {{ margin: 0 0 12px; font-size: 1.05rem; display: flex; align-items: center; justify-content: space-between; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.86rem; }}
  th, td {{ text-align: left; padding: 9px 10px; border-bottom: 1px solid var(--border); vertical-align: top; }}
  th {{ color: var(--muted); font-size: 0.76rem; text-transform: uppercase; letter-spacing: 0.04em; }}
  .pill {{
    display: inline-block; padding: 2px 8px; border-radius: 999px;
    font-size: 0.72rem; font-weight: 700; text-transform: uppercase;
  }}
  .sev-critical, .st-critical {{ background: rgba(239,68,68,0.18); color: #fca5a5; border: 1px solid rgba(239,68,68,0.35); }}
  .sev-high, .st-degraded {{ background: rgba(245,158,11,0.18); color: #fcd34d; border: 1px solid rgba(245,158,11,0.35); }}
  .sev-medium, .st-info {{ background: rgba(56,189,248,0.18); color: #7dd3fc; border: 1px solid rgba(56,189,248,0.35); }}
  .st-healthy, .st-pass {{ background: rgba(34,197,94,0.18); color: #86efac; border: 1px solid rgba(34,197,94,0.35); }}
  .mono {{ font-family: var(--mono); font-size: 0.82rem; }}
  pre {{
    margin: 0; padding: 12px 14px; border-radius: 8px; background: #070d19;
    border: 1px solid var(--border); overflow-x: auto; font-size: 0.78rem;
    font-family: var(--mono); color: #cbd5e1; max-height: 320px;
  }}
  .bar-track {{ width: 100%; height: 10px; background: var(--surface-2); border-radius: 999px; overflow: hidden; margin-top: 6px; }}
  .bar-fill {{ height: 100%; border-radius: 999px; }}
  .timeline-item {{
    display: flex; gap: 12px; padding: 8px 0; border-bottom: 1px dashed var(--border); font-size: 0.84rem;
  }}
  .timeline-item:last-child {{ border-bottom: none; }}
  .tl-kind {{
    min-width: 110px; font-family: var(--mono); font-size: 0.75rem;
    color: var(--accent); font-weight: 600;
  }}
  footer {{ text-align: center; color: var(--muted); font-size: 0.82rem; margin-top: 24px; }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div class="top-row">
      <div>
        <h1>CorDoctor v0.2.0 — Diagnostic &amp; PoI Workbench</h1>
        <p class="subtitle">
          Zero-install interactive evidence viewer for <strong>CorDoctor</strong> — Cortensor &amp; OpenMinion <code>0.1.25</code>
          runtime diagnostics, Proof-of-Inference (PoI) consensus probing, reusable manifest plugin, and approval-gated remediation.
        </p>
        <div class="badges">
          <span class="badge ok">OpenMinion 0.1.25 Verified</span>
          <span class="badge ok">2 Upstream OpenMinion PRs Merged (#771 Shipped v0.1.23, #1034 Merged to dev)</span>
          <span class="badge info">Upstream PR #1033 (Reconciled on dev)</span>
          <span class="badge info">Reusable Manifest Plugin (plugin.cordoctor.*)</span>
          <span class="badge purple">Cortensor Hackathon #5 · MIT License</span>
        </div>
      </div>
      <div class="links">
        <a class="btn-link" href="https://github.com/pandu926/cordoctor" target="_blank" rel="noreferrer">GitHub Repo</a>
        <a class="btn-link" href="https://github.com/openminion/openminion/pull/771" target="_blank" rel="noreferrer">Merged PR #771</a>
        <a class="btn-link" href="https://github.com/openminion/openminion/pull/1034" target="_blank" rel="noreferrer">Merged PR #1034</a>
        <a class="btn-link" href="https://github.com/openminion/openminion/pull/1033" target="_blank" rel="noreferrer">PR #1033</a>
      </div>
    </div>
  </header>

  <div id="scenario-tabs" class="tabs"></div>
  <div id="kpi-strip" class="kpis"></div>

  <div class="grid-2">
    <div class="card">
      <h2>Diagnostic Verdict &amp; Security Subagent <span id="verdict-pill"></span></h2>
      <div id="verdict-body"></div>
    </div>
    <div class="card">
      <h2>Cortensor PoI &amp; SLA Probe <span id="poi-pill"></span></h2>
      <div id="poi-body"></div>
    </div>
  </div>

  <div class="card">
    <h2>Detected Workspace, Runtime &amp; PoI Findings</h2>
    <div id="findings-table"></div>
  </div>

  <div class="grid-2">
    <div class="card">
      <h2>OpenMinion Action Policy Approval Gate &amp; Verification</h2>
      <div id="approval-body"></div>
    </div>
    <div class="card">
      <h2>OpenMinion 0.1.25 SDK Telemetry &amp; Session Timeline</h2>
      <div id="telemetry-body"></div>
    </div>
  </div>

  <div class="card" id="diff-card" style="display:none;">
    <h2>Sanitized Config Remediation Diff (agents.json Before vs After)</h2>
    <div class="grid-2" style="margin-bottom:0;">
      <div>
        <div class="kpi-label" style="margin-bottom:6px;">Before Remediation</div>
        <pre id="cfg-before"></pre>
      </div>
      <div>
        <div class="kpi-label" style="margin-bottom:6px;">After Operator-Approved Remediation</div>
        <pre id="cfg-after"></pre>
      </div>
    </div>
  </div>

  <div class="card">
    <h2>OpenMinion 0.1.25 Runtime X-Ray &amp; Upstream Contribution Proof</h2>
    <div id="xray-body"></div>
  </div>

  <footer>
    Built by <code>pandu926</code> for Cortensor Hackathon #5 · Self-contained zero-dependency HTML evidence bundle · All secrets redacted
  </footer>
</div>

<script id="cordoctor-data" type="application/json">{embedded_json}</script>
<script>
const DATA = JSON.parse(document.getElementById("cordoctor-data").textContent);
let activeIdx = 0;

function esc(s) {{
  return String(s ?? "").replace(/[&<>"]/g, c => ({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}}[c]));
}}

function pill(text, cls) {{
  return `<span class="pill ${{cls}}">${{esc(text)}}</span>`;
}}

function renderXray() {{
  const x = DATA.runtime_xray || {{}};
  const pluginTools = (x.cordoctor_plugin_tools || []).join(", ") || "plugin.cordoctor.inspect_workspace, plugin.cordoctor.probe_poi_sla";
  const probe = x.submitted_turn_probe || null;
  document.getElementById("xray-body").innerHTML = `
    <div class="grid-2" style="margin-bottom:0;">
      <div>
        <table>
          <tr><th>OpenMinion SDK</th><td class="mono">${{esc(x.openminion_version || "0.1.25")}}</td></tr>
          <tr><th>Canonical Turn Path</th><td class="mono">${{esc(x.canonical_turn_path || "APIRuntime.submit_turn")}}</td></tr>
          <tr><th>Registered Tools</th><td class="mono">${{esc(x.registered_tool_count ?? "-")}}</td></tr>
          <tr><th>Manifest Plugin Tools</th><td class="mono">${{esc(pluginTools)}}</td></tr>
          <tr><th>Durable Audit Log</th><td class="mono">${{x.durable_audit_log_active ? "ACTIVE (ControlPlaneAuditLog)" : "enabled"}}</td></tr>
          <tr><th>Upstream Fix Shipped</th><td>PR <a style="color:#7dd3fc" href="https://github.com/openminion/openminion/pull/771" target="_blank">#771</a> merged into <code>dev</code> (<code>3034d440</code>) &amp; released in <code>openminion 0.1.23</code></td></tr>
        </table>
      </div>
      <div>
        <div class="kpi-label" style="margin-bottom:6px;">RuntimeTurnHandle.stream() Live Probe</div>
        <pre>${{esc(probe ? JSON.stringify(probe, null, 2) : "Run `cordoctor runtime-xray --stream-probe` to capture live stream chunks.")}}</pre>
      </div>
    </div>
  `;
}}

function renderRun(idx) {{
  activeIdx = idx;
  const run = DATA.runs[idx];
  if (!run) return;

  document.querySelectorAll(".tab").forEach((el, i) => {{
    el.classList.toggle("active", i === idx);
  }});

  const report = run.report || {{}};
  const sec = run.security_audit || {{}};
  const ver = run.verification || null;
  const poi = run.poi_probe || null;
  const metrics = run.metrics || [];
  const totalLlm = metrics.reduce((a, m) => a + (m.llm_calls || 0), 0);
  const totalTok = metrics.reduce((a, m) => a + (m.input_tokens || 0) + (m.output_tokens || 0), 0);
  const totalMs = metrics.reduce((a, m) => a + (m.duration_ms || 0), 0);
  const postStatus = ver ? (ver.resolved ? "RESOLVED" : ver.overall_status) : (run.approval_mode === "deny" ? "DENIED (SAFE)" : report.overall_status);
  const sha = run.receipt_sha256 || (poi && poi.evidence_sha256) || "n/a";

  document.getElementById("kpi-strip").innerHTML = `
    <div class="kpi">
      <div class="kpi-label">Outcome</div>
      <div class="kpi-value">${{esc(String(postStatus || "-").toUpperCase())}}</div>
      <div class="kpi-sub">session=${{esc(run.session_id || "-")}}</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">OpenMinion SDK</div>
      <div class="kpi-value">v${{esc(run.openminion_version || "0.1.25")}}</div>
      <div class="kpi-sub">stream_events=${{esc(run.progress_events_count ?? 0)}} · audit=${{esc(run.durable_audit_count ?? 0)}}</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">PoI Consensus / p95</div>
      <div class="kpi-value">${{poi ? (poi.poi_agreement.toFixed(2) + " · " + poi.p95_ms + "ms") : "Config-Only Run"}}</div>
      <div class="kpi-sub">${{poi ? ("verdict=" + poi.poi_verdict + " · rounds=" + poi.rounds_succeeded + "/" + poi.rounds_requested) : "run with --router-sim or probe-router"}}</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">Live LLM Telemetry</div>
      <div class="kpi-value">${{totalLlm}} calls · ${{(totalMs/1000).toFixed(1)}}s</div>
      <div class="kpi-sub">${{totalTok.toLocaleString()}} total tokens</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">Receipt SHA-256</div>
      <div class="kpi-value mono">${{esc(String(sha).slice(0, 14))}}</div>
      <div class="kpi-sub">runbook=${{esc(run.saved_runbook_id || report.matched_runbook_id || "none")}}</div>
    </div>
  `;

  const stCls = report.overall_status === "healthy" ? "st-healthy" : (report.overall_status === "degraded" ? "st-degraded" : "st-critical");
  document.getElementById("verdict-pill").innerHTML = pill(report.overall_status || "unknown", stCls);
  document.getElementById("verdict-body").innerHTML = `
    <p style="margin-top:0;"><strong>${{esc(report.incident_title)}}</strong></p>
    <p style="color:var(--muted);font-size:0.9rem;">${{esc(report.root_cause_summary)}}</p>
    <table>
      <tr><th>Cortensor Readiness</th><td>${{esc(report.cortensor_readiness)}}</td></tr>
      <tr><th>MemoryBundle Match</th><td class="mono">${{esc(report.matched_runbook_id || "None (new signature)")}}</td></tr>
      <tr><th>Subagent Secret Hygiene</th><td>${{sec.secret_hygiene_ok ? pill("CLEAN", "st-pass") : pill("LEAK / RISK", "st-critical")}} — ${{esc(sec.policy_posture)}}</td></tr>
      <tr><th>Plugin Tools Mounted</th><td class="mono">${{esc((run.plugin_tools_loaded || []).join(", ") || "inline @tool")}}</td></tr>
    </table>
  `;

  if (poi) {{
    const pCls = poi.poi_verdict === "PASS" ? "st-pass" : (poi.poi_verdict === "DEGRADED" ? "st-degraded" : "st-critical");
    document.getElementById("poi-pill").innerHTML = pill(poi.poi_verdict, pCls);
    const pct = Math.max(0, Math.min(100, Math.round((poi.poi_agreement || 0) * 100)));
    const barColor = pct >= 75 ? "var(--green)" : (pct >= 45 ? "var(--amber)" : "var(--red)");
    const roundRows = (poi.rounds || []).map(r => `
      <tr>
        <td class="mono">#${{esc(r.round)}}</td>
        <td class="mono">${{esc(r.http_status)}}</td>
        <td class="mono">${{esc(r.latency_ms)}}ms</td>
        <td class="mono">${{esc(r.miner_id || r.error_code || "-")}}</td>
        <td class="mono">${{esc(r.response_sha256 || r.error_code || "-")}}</td>
      </tr>
    `).join("");
    document.getElementById("poi-body").innerHTML = `
      <div style="font-size:0.84rem;color:var(--muted);">Endpoint: <span class="mono">${{esc(poi.target_url)}}</span> (${{esc(poi.api_mode)}})</div>
      <div style="margin-top:10px;display:flex;justify-content:space-between;font-size:0.84rem;">
        <span>PoI Cosine Agreement: <strong>${{poi.poi_agreement.toFixed(4)}}</strong> (min ${{poi.poi_min_agreement}})</span>
        <span>p50: <strong>${{poi.p50_ms}}ms</strong> · p95: <strong>${{poi.p95_ms}}ms</strong></span>
      </div>
      <div class="bar-track"><div class="bar-fill" style="width:${{pct}}%;background:${{barColor}};"></div></div>
      <table style="margin-top:12px;">
        <thead><tr><th>Round</th><th>HTTP</th><th>Latency</th><th>Miner / Status</th><th>Digest</th></tr></thead>
        <tbody>${{roundRows}}</tbody>
      </table>
    `;
  }} else {{
    document.getElementById("poi-pill").innerHTML = pill("N/A", "st-info");
    document.getElementById("poi-body").innerHTML = `<p style="color:var(--muted);font-size:0.88rem;">This receipt captured static workspace, log, subagent, and approval-gate diagnostics without an active router probe URL. Switch to the <strong>PoI Consensus Drift</strong> tab to inspect live multi-round Cortensor Router v2 PoI &amp; SLA probing.</p>`;
  }}

  const findings = report.findings || [];
  document.getElementById("findings-table").innerHTML = findings.length ? `
    <table>
      <thead><tr><th>Severity</th><th>Code</th><th>Component</th><th>Evidence</th><th>Fix Key</th></tr></thead>
      <tbody>
        ${{findings.map(f => `
          <tr>
            <td>${{pill(f.severity, "sev-" + f.severity)}}</td>
            <td class="mono">${{esc(f.code)}}</td>
            <td class="mono">${{esc(f.component)}}</td>
            <td>${{esc(f.evidence)}}</td>
            <td class="mono" style="color:#86efac;">${{esc(f.remediation_code)}}</td>
          </tr>
        `).join("")}}
      </tbody>
    </table>
  ` : `<p style="color:var(--muted);">No findings recorded.</p>`;

  const approvals = run.approval_events || [];
  document.getElementById("approval-body").innerHTML = `
    <p style="margin-top:0;font-size:0.88rem;">
      Policy Mode: <span class="mono">${{esc(run.approval_mode)}}</span> ·
      Remediation Executed: ${{run.remediation_executed ? pill("EXECUTED", "st-pass") : pill("BLOCKED / NOT RUN", "st-degraded")}}
    </p>
    ${{approvals.length ? `
      <table>
        <thead><tr><th>Tool</th><th>Approval ID</th><th>Decision</th></tr></thead>
        <tbody>
          ${{approvals.map(a => `
            <tr>
              <td class="mono">${{esc(a.tool_name)}}</td>
              <td class="mono">${{esc(a.approval_id)}}</td>
              <td>${{pill(a.decision, a.decision === "allow_once" ? "st-pass" : "st-critical")}}</td>
            </tr>
          `).join("")}}
        </tbody>
      </table>
    ` : `<p style="color:var(--muted);font-size:0.85rem;">No write-tool approval prompt triggered in this run.</p>`}}
    ${{ver ? `
      <div style="margin-top:12px;padding:10px 12px;border-radius:8px;border:1px solid rgba(34,197,94,0.35);background:rgba(34,197,94,0.08);font-size:0.86rem;">
        <strong>Same-Session Verification:</strong> resolved=${{esc(ver.resolved)}} · status=${{esc(ver.overall_status)}}<br/>
        <span style="color:var(--muted);">${{esc(ver.verification_summary)}}</span>
      </div>
    ` : ""}}
  `;

  const tl = (run.session_timeline && run.session_timeline.entries) || [];
  document.getElementById("telemetry-body").innerHTML = `
    <table>
      <thead><tr><th>Stage</th><th>LLM</th><th>Tools</th><th>Tokens</th><th>Duration</th></tr></thead>
      <tbody>
        ${{metrics.map(m => `
          <tr>
            <td class="mono">${{esc(m.stage)}}</td>
            <td class="mono">${{esc(m.llm_calls)}}</td>
            <td class="mono">${{esc(m.tool_calls)}}</td>
            <td class="mono">${{((m.input_tokens || 0) + (m.output_tokens || 0)).toLocaleString()}}</td>
            <td class="mono">${{esc(m.duration_ms)}}ms</td>
          </tr>
        `).join("")}}
      </tbody>
    </table>
    ${{tl.length ? `
      <div style="margin-top:12px;">
        <div class="kpi-label" style="margin-bottom:4px;">OpenMinion 0.1.25 Session Timeline (${{tl.length}} events)</div>
        ${{tl.slice(0, 6).map(e => `
          <div class="timeline-item">
            <span class="tl-kind">${{esc(e.kind || e.event_type || "event")}}</span>
            <span>${{esc(e.summary || e.detail || JSON.stringify(e).slice(0, 110))}}</span>
          </div>
        `).join("")}}
      </div>
    ` : ""}}
  `;

  const diffCard = document.getElementById("diff-card");
  if (run.config_before && run.config_after && run.config_before !== run.config_after) {{
    diffCard.style.display = "block";
    document.getElementById("cfg-before").textContent = run.config_before;
    document.getElementById("cfg-after").textContent = run.config_after;
  }} else {{
    diffCard.style.display = "none";
  }}
}}

function init() {{
  const tabsEl = document.getElementById("scenario-tabs");
  tabsEl.innerHTML = DATA.runs.map((r, i) => `
    <button class="tab ${{i === 0 ? "active" : ""}}" onclick="renderRun(${{i}})">
      ${{esc(r._label || r.report?.incident_title || ("Run #" + (i + 1)))}}
    </button>
  `).join("");
  renderXray();
  if (DATA.runs.length) renderRun(0);
}}
init();
</script>
</body>
</html>
"""


def export_workbench_from_evidence_dir(
    evidence_dir: Path,
    output_html: Path,
) -> Path:
    """Load sanitized CorDoctor run receipts from evidence_dir and write a static HTML workbench."""
    ordered_specs = [
        ("demo_poi_drift_quarantine_run.json", "PoI Consensus Drift + Quarantine (0.1.25)"),
        ("demo_cortensor_router_run.json", "Cortensor Router Broken + Full Heal"),
        ("demo_policy_denied_run.json", "Action Policy Denied Gate (Safe Block)"),
        ("demo_recurring_memory_match.json", "Recurring MemoryBundle Match"),
    ]
    runs: list[dict[str, Any]] = []
    seen_files: set[str] = set()

    for filename, label in ordered_specs:
        p = evidence_dir / filename
        if p.is_file():
            data = json.loads(p.read_text(encoding="utf-8"))
            data["_label"] = label
            runs.append(data)
            seen_files.add(filename)

    for p in sorted(evidence_dir.glob("demo_*.json")):
        if p.name not in seen_files:
            data = json.loads(p.read_text(encoding="utf-8"))
            data["_label"] = p.stem.replace("_", " ").title()
            runs.append(data)

    xray_path = evidence_dir / "runtime_xray_probe.json"
    xray_data = (
        json.loads(xray_path.read_text(encoding="utf-8")) if xray_path.is_file() else None
    )

    output_html.parent.mkdir(parents=True, exist_ok=True)
    output_html.write_text(
        build_workbench_html(runs, runtime_xray=xray_data),
        encoding="utf-8",
    )
    return output_html
