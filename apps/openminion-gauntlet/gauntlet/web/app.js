/* Gauntlet dashboard. No build step: plain JS, hash routing, SVG + HTML charts. */
"use strict";

const SC = { pass: "#4ade80", fail: "#fb7185", error: "#fbbf24", skip: "#6b667f" };
const TCOL = { "cortensor-portal": "#a78bfa", groq: "#f6a07a", "groq-120b": "#f0abfc", "groq-qwen": "#fde68a", gemini: "#7dd3fc", gemma: "#86efac", echo: "#9ca3af" };
const PALETTE = ["#a78bfa", "#7dd3fc", "#f0abfc", "#f6a07a", "#86efac", "#fde68a", "#fca5a5"];
const ISSUE_URL = "https://github.com/openminion/openminion/issues/";
const REPO = "https://github.com/codeswithroh/openminion-gauntlet";
const STATIC = !!window.GAUNTLET_STATIC;
const KEYS = ["pass", "fail", "error", "skip"];
const SHORT = { execution: "exec", models: "model", tools: "tools", permissions: "perm", sessions: "sess", memory: "mem", skills: "skill", tasks: "tasks", delegation: "deleg", diagnostics: "diag" };
const state = {
  summary: null, focus: null, page: null, liveRun: null, cache: {}, drawerRun: null, loadedOnce: false,
  probeBlock: "all", probeQuery: "", probeFailing: "all", runStatus: "all", runQuery: "", runTarget: "all",
  issueQuery: "", issueState: "all", issueLabel: null, issueLimit: 40, diffOnly: "all", calOffset: 0,
};
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const tcolor = (id) => TCOL[id] || PALETTE[[...String(id)].reduce((a, c) => a + c.charCodeAt(0), 0) % PALETTE.length];

// ------------------------------------------------------------ helpers
function esc(v) { return String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }
function fmtMs(ms) { if (ms == null) return "–"; return ms < 1000 ? `${ms}ms` : `${(ms / 1000).toFixed(1)}s`; }
function ago(ts) {
  if (!ts) return "";
  const s = Math.max(1, Math.round(Date.now() / 1000 - ts));
  if (s < 60) return `${s}s ago`;
  if (s < 3600) return `${Math.round(s / 60)}m ago`;
  if (s < 86400) return `${Math.round(s / 3600)}h ago`;
  return `${Math.round(s / 86400)}d ago`;
}
const fmtDay = (ts) => new Date(ts * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric" });
const fmtTime = (ts) => new Date(ts * 1000).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
function dayKey(ts) { const d = new Date(ts * 1000); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; }
function chip(status, label) { const s = String(status || ""); return `<span class="chip ${esc(s)}">${esc(label ?? s.replace(/_/g, " "))}</span>`; }
function issueLinks(nums) { return (nums || []).map((n) => `<a class="issue-link" href="${ISSUE_URL}${n}" target="_blank" rel="noopener" data-tip="Open #${n} on GitHub">#${n}</a>`).join(" "); }
function counted(c) { return (c?.pass || 0) + (c?.fail || 0) + (c?.error || 0); }
function rate(c) { const n = counted(c); return n ? Math.round((100 * (c.pass || 0)) / n) : null; }
function tipCounts(c) { return `${c?.pass || 0} pass · ${c?.fail || 0} fail · ${c?.error || 0} error · ${c?.skip || 0} skip`; }
const findingsBy = (k) => state.summary.findings.filter((f) => f.classification === k);
const probeById = (id) => state.summary.probes.find((p) => p.id === id);
const targetById = (id) => state.summary.targets.find((t) => t.id === id);

async function api(path, opts = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  if (!res.ok) {
    let msg = res.statusText;
    try { msg = (await res.json()).detail || msg; } catch (_) {}
    throw new Error(msg || `HTTP ${res.status}`);
  }
  const type = res.headers.get("content-type") || "";
  return type.includes("json") ? res.json() : res.text();
}
async function cached(path) { if (!(path in state.cache)) state.cache[path] = await api(path); return state.cache[path]; }

function toast(text) {
  const el = $("#toast");
  el.textContent = text;
  el.classList.add("show");
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.remove("show"), 2600);
}

const ICON = {
  check: '<path d="M5 12l5 5 9-11"/>', bug: '<path d="M8 8a4 4 0 018 0v1H8zM6 13h12M6 17h12M12 9v12M4 10l3 2M20 10l-3 2M4 20l3-3M20 20l-3-3"/>',
  grid: '<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>', play: '<path d="M7 4l13 8-13 8z"/>', spark: '<path d="M12 3l2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z"/>',
  link: '<path d="M10 14a4 4 0 006 0l3-3a4 4 0 00-6-6l-1 1M14 10a4 4 0 00-6 0l-3 3a4 4 0 006 6l1-1"/>', shield: '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/>',
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>', ext: '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 01-1 1H5a1 1 0 01-1-1V7a1 1 0 011-1h5"/>',
  copy: '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5a1 1 0 011-1h10"/>', down: '<path d="M12 4v12M6 11l6 6 6-6M5 20h14"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/>', x: '<path d="M6 6l12 12M18 6L6 18"/>', chevL: '<path d="M15 6l-6 6 6 6"/>', chevR: '<path d="M9 6l6 6-6 6"/>',
};
const ico = (name, cls = "") => `<svg class="${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" width="16" height="16">${ICON[name]}</svg>`;

// ------------------------------------------------------------- charts
function smooth(pts) {
  if (pts.length < 2) return "";
  let d = `M${pts[0][0].toFixed(2)} ${pts[0][1].toFixed(2)}`;
  for (let i = 0; i < pts.length - 1; i++) {
    const [x1, y1] = pts[i], [x2, y2] = pts[i + 1], mx = (x2 - x1) / 2;
    d += ` C${(x1 + mx).toFixed(2)} ${y1.toFixed(2)} ${(x2 - mx).toFixed(2)} ${y2.toFixed(2)} ${x2.toFixed(2)} ${y2.toFixed(2)}`;
  }
  return d;
}
let gid = 0;
function spark(vals, color = "#c4b5fd") {
  const v = vals.filter((x) => x != null);
  if (v.length < 2) return "";
  const min = Math.min(...v), max = Math.max(...v), span = max - min || 1;
  const d = smooth(v.map((y, i) => [(i / (v.length - 1)) * 100, 30 - ((y - min) / span) * 26]));
  const id = `sp${++gid}`;
  return `<svg class="spark" viewBox="0 0 100 34" preserveAspectRatio="none" aria-hidden="true"><defs><linearGradient id="${id}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${color}" stop-opacity=".35"/><stop offset="1" stop-color="${color}" stop-opacity="0"/></linearGradient></defs>
    <path d="${d} L100 34 L0 34 Z" fill="url(#${id})"/><path d="${d}" fill="none" stroke="${color}" stroke-width="2" vector-effect="non-scaling-stroke" stroke-linecap="round"/></svg>`;
}
const CHARTS = {};
function lineChart(id, series, { h = 240 } = {}) {
  const all = series.flatMap((s) => s.pts);
  if (!all.length) return `<div class="empty-col">The chart fills in after the first run.</div>`;
  let t0 = Math.min(...all.map((p) => p.t)), t1 = Math.max(...all.map((p) => p.t));
  if (t1 - t0 < 600) { t0 -= 1800; t1 += 1800; }
  const px = (t) => 3 + ((t - t0) / (t1 - t0)) * 94;
  const py = (y) => 96 - (y / 100) * 90;
  const pts = [];
  const defs = series.map((s, i) => `<linearGradient id="${id}g${i}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${s.color}" stop-opacity=".22"/><stop offset="1" stop-color="${s.color}" stop-opacity="0"/></linearGradient>`).join("");
  const paths = series.map((s, i) => {
    const P = s.pts.map((p) => [px(p.t), py(p.y)]);
    s.pts.forEach((p, k) => pts.push({ x: P[k][0], y: P[k][1], c: s.color, tip: p.tip, act: p.act }));
    if (P.length < 2) return "";
    const d = smooth(P);
    return `<path d="${d} L${P[P.length - 1][0].toFixed(2)} 100 L${P[0][0].toFixed(2)} 100 Z" fill="url(#${id}g${i})"/><path d="${d}" class="line" stroke="${s.color}" vector-effect="non-scaling-stroke"/>`;
  }).join("");
  CHARTS[id] = pts;
  const yl = [0, 25, 50, 75, 100].map((v) => `<span style="top:${py(v)}%">${v}%</span>`).join("");
  const grid = [0, 25, 50, 75, 100].map((v) => `<i style="top:${py(v)}%"></i>`).join("");
  const ticks = [0, 1 / 3, 2 / 3, 1].map((f) => t0 + f * (t1 - t0));
  const xl = ticks.map((t) => `<span style="left:${px(t)}%">${t1 - t0 < 86400 * 2 ? fmtTime(t).replace(/^.*?, /, "") : fmtDay(t)}</span>`).join("");
  return `<div class="lc" style="height:${h}px"><div class="lc-y">${yl}</div>
    <div class="lc-plot" data-lc="${id}"><div class="lc-grid">${grid}</div><svg class="lc-svg" viewBox="0 0 100 100" preserveAspectRatio="none"><defs>${defs}</defs>${paths}</svg>
      ${pts.map((p, i) => `<i class="lc-dot" data-i="${i}" style="left:${p.x}%;top:${p.y}%;--c:${p.c};animation-delay:${0.8 + i * 0.03}s"></i>`).join("")}
      <div class="lc-vline"></div><div class="chart-tip"></div></div><div class="lc-x">${xl}</div></div>`;
}
function donut(counts, size = 170, label = "pass rate") {
  const total = KEYS.reduce((a, k) => a + (counts[k] || 0), 0) || 1;
  const r = size / 2 - 14, c = 2 * Math.PI * r, gap = 3;
  let off = 0;
  const segs = KEYS.map((k) => {
    const v = counts[k] || 0;
    if (!v) return "";
    const len = Math.max(0, (v / total) * c - gap);
    const s = `<circle class="seg" cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="${SC[k]}" stroke-width="14" stroke-linecap="round" stroke-dasharray="${len} ${c - len}" stroke-dashoffset="${-off}" transform="rotate(-90 ${size / 2} ${size / 2})" data-tip="${v} ${k} (${Math.round((100 * v) / total)}%)" style="--len:${len};--c:${c}"/>`;
    off += (v / total) * c;
    return s;
  }).join("");
  const pct = rate(counts);
  return `<svg class="donut" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" role="img" aria-label="Status breakdown">
    <circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="rgba(255,255,255,.05)" stroke-width="14"/>${segs}
    <text x="50%" y="49%" text-anchor="middle" font-size="30" font-weight="600" fill="#fff" letter-spacing="-1">${pct == null ? "–" : pct + "%"}</text>
    <text x="50%" y="63%" text-anchor="middle" font-size="11" fill="#7b7690">${label}</text></svg>`;
}
function ring(pct, size = 64, color = "#c4b5fd", stroke = 7) {
  const r = size / 2 - stroke / 2 - 1, c = 2 * Math.PI * r, len = ((pct || 0) / 100) * c;
  return `<svg class="ring" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}"><circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="rgba(255,255,255,.08)" stroke-width="${stroke}"/>
    <circle class="ring-val" cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="${color}" stroke-width="${stroke}" stroke-linecap="round" stroke-dasharray="${len} ${c}" transform="rotate(-90 ${size / 2} ${size / 2})" style="--len:${len};--c:${c};filter:drop-shadow(0 0 6px ${color}88)"/>
    <text x="50%" y="54%" text-anchor="middle" dominant-baseline="middle" font-size="${size / 4.4}" font-weight="600" fill="#fff">${pct == null ? "–" : pct + "%"}</text></svg>`;
}
function stackBar(c, tip = true) {
  const total = KEYS.reduce((a, k) => a + (c?.[k] || 0), 0) || 1;
  return `<div class="stackbar" ${tip ? `data-tip="${tipCounts(c)}"` : ""}>${KEYS.map((k) => (c?.[k] ? `<span style="width:${(100 * c[k]) / total}%;background:${SC[k]}"></span>` : "")).join("")}</div>`;
}
function heat(c) {
  const n = counted(c);
  if (!n) return { bg: "rgba(255,255,255,.035)", fg: "var(--ink4)", label: "–" };
  const p = (c.pass || 0) / n, label = `${c.pass || 0}/${n}`;
  if (p === 1) return { bg: "rgba(74,222,128,.16)", fg: "#86efac", label };
  if (p >= 0.5) return { bg: "rgba(251,191,36,.14)", fg: "#fcd34d", label };
  return { bg: "rgba(251,113,133,.17)", fg: "#fda4af", label };
}
function radar(blocks, series, size = 320) {
  const cx = size / 2, cy = size / 2, R = size / 2 - 52, n = blocks.length;
  const pt = (i, v) => { const a = -Math.PI / 2 + (i / n) * Math.PI * 2; return [cx + Math.cos(a) * R * v, cy + Math.sin(a) * R * v]; };
  const webs = [0.25, 0.5, 0.75, 1].map((f) => `<polygon class="web" points="${blocks.map((_, i) => pt(i, f).join(",")).join(" ")}"/>`).join("");
  const axes = blocks.map((b, i) => { const [x, y] = pt(i, 1), [lx, ly] = pt(i, 1.2); return `<line class="ax" x1="${cx}" y1="${cy}" x2="${x}" y2="${y}"/><text x="${lx}" y="${ly}" text-anchor="middle" dominant-baseline="middle">${esc(b)}</text>`; }).join("");
  const polys = series.map((s, k) => `<polygon class="poly" points="${s.vals.map((v, i) => pt(i, (v ?? 0) / 100).join(",")).join(" ")}" fill="${s.color}" fill-opacity=".16" stroke="${s.color}" style="animation-delay:${k * 0.15}s"/>` +
    s.vals.map((v, i) => { const [x, y] = pt(i, (v ?? 0) / 100); return `<circle cx="${x}" cy="${y}" r="4" fill="${s.color}" data-tip="${esc(s.name)} · ${esc(blocks[i])}: ${v == null ? "no data" : v + "% pass"}"/>`; }).join("")).join("");
  return `<svg class="radar" viewBox="0 0 ${size} ${size}" width="100%" style="max-width:${size + 40}px;display:block;margin:auto">${webs}${axes}${polys}</svg>`;
}

// ------------------------------------------------------------ markdown
function md(src) {
  const lines = String(src || "").split("\n");
  const out = [];
  let i = 0;
  const inline = (t) => esc(t)
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|\s)_([^_]+)_(?=\s|$|[.,])/g, "$1<em>$2</em>")
    .replace(/\[([^\]]+)\]\((https?:[^)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
    .replace(/(^|[\s(])#(\d{3,5})\b/g, `$1<a class="issue-link" href="${ISSUE_URL}$2" target="_blank" rel="noopener">#$2</a>`);
  while (i < lines.length) {
    const line = lines[i];
    if (line.startsWith("```")) {
      const buf = [];
      i++;
      while (i < lines.length && !lines[i].startsWith("```")) buf.push(lines[i++]);
      i++;
      out.push(`<pre class="block"><code>${esc(buf.join("\n"))}</code></pre>`);
      continue;
    }
    const h = line.match(/^(#{1,3})\s+(.*)/);
    if (h) { out.push(`<h${h[1].length}>${inline(h[2])}</h${h[1].length}>`); i++; continue; }
    if (line.startsWith("|")) {
      const rows = [];
      while (i < lines.length && lines[i].startsWith("|")) rows.push(lines[i++]);
      const cells = (r) => r.replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
      const body = rows.filter((r, k) => !(k === 1 && /^\|[\s:|-]+\|$/.test(r)));
      out.push("<table>" + body.map((r, k) => `<tr>${cells(r).map((c) => (k === 0 ? `<th>${inline(c)}</th>` : `<td>${inline(c)}</td>`)).join("")}</tr>`).join("") + "</table>");
      continue;
    }
    if (/^(\s*[-*]|\s*\d+\.)\s+/.test(line)) {
      const ordered = /^\s*\d+\./.test(line);
      const items = [];
      while (i < lines.length && /^(\s*[-*]|\s*\d+\.)\s+/.test(lines[i])) items.push(lines[i++].replace(/^(\s*[-*]|\s*\d+\.)\s+/, ""));
      const tag = ordered ? "ol" : "ul";
      out.push(`<${tag}>${items.map((t) => `<li>${inline(t)}</li>`).join("")}</${tag}>`);
      continue;
    }
    if (line.trim()) out.push(`<p>${inline(line)}</p>`);
    i++;
  }
  return out.join("\n");
}

// ------------------------------------------------------------ drawer
function openDrawer(title, meta, html) {
  $("#drawer-title").textContent = title;
  $("#drawer-meta").innerHTML = meta || "";
  $("#drawer-body").innerHTML = html;
  $("#drawer-body").scrollTop = 0;
  $("#drawer").classList.add("open");
  $("#drawer").setAttribute("aria-hidden", "false");
  $("#scrim").classList.add("open");
}
function drawerLoading(title) {
  openDrawer(title, `<span class="sk" style="display:inline-block;width:70px;height:20px;border-radius:999px"></span>`,
    `<div class="sk" style="height:120px;margin-bottom:16px"></div>${'<div class="sk sk-line"></div>'.repeat(6)}`);
}
function closeDrawer() {
  $("#drawer").classList.remove("open");
  $("#drawer").setAttribute("aria-hidden", "true");
  $("#scrim").classList.remove("open");
  state.drawerRun = null;
}
const SETUP = [
  ["Get the code", `git clone ${REPO} && cd openminion-gauntlet`],
  ["Install", "python3.11 -m venv .venv && . .venv/bin/activate && pip install -e ."],
  ["Add a key (Groq is free)", "cp .env.example .env  # then set GROQ_API_KEY or CORTENSOR_API_KEY"],
];
function localOnly(title, why, cmds) {
  openDrawer(title, `<span class="chip skip">runs on your machine</span>`, `
    <p class="muted">${esc(why)}</p>
    <ol class="cmd-steps">${cmds.map(([label, cmd]) => `<li><span>${esc(label)}</span><button class="cmd" data-copy="${esc(cmd)}" data-tip="Copy command"><code>${esc(cmd)}</code><b>Copy</b></button></li>`).join("")}</ol>
    ${STATIC ? `<p class="muted small">This page is a read-only snapshot built with <code>gauntlet publish</code>. Every number here came from a stored run.</p>` : ""}`);
}

// ------------------------------------------------------------ data
async function refresh() {
  state.summary = await api("/api/summary");
  const s = state.summary;
  const withRuns = s.targets.filter((t) => t.latest);
  if (!state.focus || !s.targets.find((t) => t.id === state.focus && t.latest)) {
    // Prefer Cortensor; otherwise the model run that got furthest, so the first
    // screen shows SDK results rather than free-tier limits.
    const done = (t) => (t.latest.counts.pass || 0) + (t.latest.counts.fail || 0);
    const models = withRuns.filter((t) => t.network !== "offline").sort((a, b) => done(b) - done(a));
    state.focus = (withRuns.find((t) => t.network === "cortensor") || models[0] || withRuns[0] || {}).id || null;
  }
  const select = $("#run-target");
  const current = select.value;
  if (STATIC) {
    const c = $("#snapshot-chip");
    c.hidden = false;
    c.textContent = `Snapshot · ${new Date(s.generated_at * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" })}`;
    c.dataset.tip = "Read-only build of stored runs. Runs and triage work locally.";
  }
  const usable = (t) => STATIC || t.ready;
  select.innerHTML = s.targets.map((t) => `<option value="${t.id}" ${usable(t) ? "" : "disabled"}>${esc(t.label)}${usable(t) ? "" : " (add key)"}</option>`).join("");
  const preferred = current && s.targets.find((t) => t.id === current && usable(t)) ? current
    : state.focus || (s.targets.find((t) => t.ready && t.network !== "offline") || s.targets.find((t) => t.ready) || {}).id;
  if (preferred) select.value = preferred;
  $("#run-btn").dataset.tip = `Run all ${s.probe_count} probes on the selected target`;
  const newBugs = findingsBy("new_bug").length;
  const fb = $("#nav-findings");
  fb.hidden = !newBugs;
  fb.textContent = newBugs;
  const running = s.runs.filter((r) => r.status === "running").length;
  const rb = $("#nav-runs");
  rb.hidden = !s.runs.length;
  rb.textContent = running ? `${running} live` : s.runs.length;
  rb.classList.toggle("live", !!running);
  const ib = $("#nav-issues");
  ib.hidden = !s.known_issue_count;
  ib.textContent = s.known_issue_count;
  const ver = withRuns[0]?.latest?.openminion_version;
  $("#side-foot").textContent = ver ? `OpenMinion ${ver} · ${s.probe_count} probes · ${s.blocks.length} blocks` : `${s.probe_count} probes`;
}

// ------------------------------------------------------------ routing
const PAGES = {
  overview: { title: "Overview", render: viewOverview, skel: "overview" },
  runs: { title: "Runs", render: viewRuns, skel: "table", fetch: ["/api/runs"] },
  probes: { title: "Probes", render: viewProbes, skel: "table" },
  compare: { title: "Compare targets", render: viewCompare, skel: "cards" },
  findings: { title: "Findings", render: viewFindings, skel: "cards" },
  models: { title: "Models", render: viewModels, skel: "cards" },
  issues: { title: "Known issues", render: viewIssues, skel: "table", fetch: ["/api/issues"] },
  report: { title: "Report", render: viewReport, skel: "doc", fetch: ["/api/report.md"] },
};
const params = () => new URLSearchParams(location.hash.split("?")[1] || "");

function skeleton(kind) {
  const card = (h, extra = "") => `<div class="sk-card"><div class="sk" style="width:40%;height:14px"></div><div class="sk" style="height:${h}px;margin-top:16px"></div>${extra}</div>`;
  const kpis = `<div class="grid g4 mb">${'<div class="sk-card"><div class="sk" style="width:36px;height:36px"></div><div class="sk" style="width:60%;height:26px;margin-top:14px"></div><div class="sk sk-line" style="width:80%"></div></div>'.repeat(4)}</div>`;
  if (kind === "overview") return `<div class="sk" style="height:196px;border-radius:22px;margin-bottom:16px"></div>${kpis}<div class="grid rail"><div class="grid">${card(240)}${card(300)}</div><div class="grid">${card(220)}${card(200)}</div></div>`;
  if (kind === "cards") return `${kpis}<div class="grid g3">${card(220)}${card(220)}${card(220)}</div>`;
  if (kind === "doc") return card(30, '<div class="sk sk-line"></div>'.repeat(14));
  return `<div class="toolbar"><div class="sk" style="width:260px;height:38px"></div><div class="sk" style="width:200px;height:38px"></div></div>${card(160)}<div class="sk-card" style="margin-top:16px">${'<div class="sk" style="height:44px;margin:8px 0"></div>'.repeat(7)}</div>`;
}

let routeToken = 0;
async function route() {
  const token = ++routeToken;
  const name = location.hash.replace(/^#\//, "").split(/[/?]/)[0] || "overview";
  const page = PAGES[name] ? name : "overview";
  const changed = page !== state.page;
  state.page = page;
  const P = PAGES[page];
  $$("#nav a").forEach((a) => a.classList.toggle("active", a.dataset.page === page));
  moveNavInd();
  $("#title").textContent = P.title;
  $("#crumb").textContent = P.title;
  document.title = `${P.title} · Gauntlet`;
  $("#sidebar").classList.remove("open");
  const bar = $("#route-bar");
  bar.className = "route-bar";
  void bar.offsetWidth;
  bar.className = "route-bar go";
  const view = $("#view");
  const needs = !state.summary || (P.fetch || []).some((p) => !(p in state.cache));
  if (needs) view.innerHTML = `<div class="page">${skeleton(P.skel)}</div>`;
  try {
    if (!state.summary) await refresh();
    for (const p of P.fetch || []) await cached(p);
    const html = await P.render();
    if (token !== routeToken) return;
    view.innerHTML = `<div class="page">${html}</div>`;
    afterRender(view);
    if (changed) window.scrollTo({ top: 0 });
  } catch (err) {
    if (token !== routeToken) return;
    view.innerHTML = `<div class="page"><div class="card empty"><div class="icon">!</div><h3>Could not load data</h3><p>${esc(err.message)}</p><button class="btn" data-act="retry">Retry</button></div></div>`;
  }
  bar.className = "route-bar done";
}
async function reload(full = true) {
  if (full) state.cache = {};
  state.summary = null;
  const btn = $("#refresh-btn");
  btn.classList.remove("spin");
  void btn.offsetWidth;
  btn.classList.add("spin");
  await route();
}
function afterRender(root) {
  placeSegs(root);
  countUp(root);
}
function countUp(root) {
  $$("[data-num]", root).forEach((el) => {
    const to = Number(el.dataset.num), suffix = el.dataset.suffix || "", dec = el.dataset.dec ? Number(el.dataset.dec) : 0;
    if (!isFinite(to)) return;
    const t0 = performance.now(), dur = 900;
    const step = (t) => {
      const k = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - k, 3);
      el.textContent = (to * e).toLocaleString(undefined, { minimumFractionDigits: dec, maximumFractionDigits: dec }) + suffix;
      if (k < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
    setTimeout(() => { el.textContent = to.toLocaleString(undefined, { minimumFractionDigits: dec, maximumFractionDigits: dec }) + suffix; }, dur + 150);
  });
}
const num = (v, suffix = "", dec = 0) => (v == null ? "–" : `<span data-num="${v}" data-suffix="${suffix}" data-dec="${dec}">0${suffix}</span>`);
function moveNavInd() {
  const a = $("#nav a.active"), ind = $("#side-ind");
  if (!a) { ind.style.opacity = 0; return; }
  ind.style.opacity = 1;
  ind.style.transform = `translateY(${a.offsetTop}px)`;
  ind.style.height = `${a.offsetHeight}px`;
}
function seg(group, options, current) {
  return `<div class="seg" data-seg-group="${group}"><span class="seg-ind"></span>${options.map(([v, label, tip]) => `<button type="button" data-seg="${group}" data-val="${esc(v)}" class="${String(v) === String(current) ? "on" : ""}" ${tip ? `data-tip="${esc(tip)}"` : ""}>${label}</button>`).join("")}</div>`;
}
function placeSegs(root = document) {
  $$(".seg", root).forEach((s) => {
    const on = $("button.on", s), ind = $(".seg-ind", s);
    if (!on || !ind) return;
    ind.style.width = `${on.offsetWidth}px`;
    ind.style.transform = `translateX(${on.offsetLeft}px)`;
  });
}

function keyNotice() {
  const real = state.summary.targets.filter((t) => t.network !== "offline");
  if (STATIC || real.some((t) => t.ready)) return "";
  return `<div class="notice"><strong>No model keys found.</strong> Add <code>CORTENSOR_API_KEY</code>, <code>GROQ_API_KEY</code> or <code>GEMINI_API_KEY</code> to <code>.env</code> and restart. The offline echo suite still runs.</div>`;
}
function emptyRuns() {
  return `<div class="card empty"><div class="icon">${ico("play")}</div><h3>No runs yet</h3><p>Pick a target in the top bar and press Run suite. The echo target needs no key and finishes in about 10 seconds.</p><button class="btn primary" data-act="run-now">${ico("play")}Run suite</button></div>`;
}
function kpi({ cls = "", icon, icoCls = "ico-l", label, value, foot, sp, spColor, tip }) {
  return `<div class="card kpi ${cls}" ${tip ? `data-tip="${esc(tip)}"` : ""}><div class="k-top"><span class="k-ico ${icoCls}">${ico(icon)}</span><span class="k-label">${label}</span></div>
    <div class="k-row"><div class="k-val">${value}</div>${sp ? spark(sp, spColor) : ""}</div><div class="k-foot">${foot}</div></div>`;
}
const doneRuns = (target) => state.summary.runs.filter((r) => r.status === "done" && (!target || r.target === target)).sort((a, b) => a.started_at - b.started_at);

// ------------------------------------------------------------ overview
async function viewOverview() {
  const s = state.summary;
  const ran = s.targets.filter((t) => t.latest);
  if (!ran.length) return keyNotice() + emptyRuns();
  const focus = targetById(state.focus) || ran[0];
  const L = focus.latest;
  const newBugs = findingsBy("new_bug").length, dups = findingsBy("known_issue").length;
  const failing = L.results.filter((r) => r.status === "fail" || r.status === "error");
  const fRuns = doneRuns(focus.id), rates = fRuns.map((r) => rate(r.counts));
  const prev = rates.length > 1 ? rates[rates.length - 2] : null;
  const delta = prev != null && L.pass_rate != null ? L.pass_rate - prev : null;
  const allDone = doneRuns();
  const findSorted = [...s.findings].sort((a, b) => (a.created_at || 0) - (b.created_at || 0));
  const maxP90 = Math.max(1, ...ran.map((t) => t.latest.p90_ms || 0));
  const ver = L.openminion_version;

  const banner = `<section class="banner mb">
    <div><div class="hello">Latest run on ${esc(focus.label)} · ${ago(L.finished_at || L.started_at)}</div>
      <h2>${L.counts.pass || 0} of ${counted(L.counts)} probes pass on <span class="mono" style="font-size:.8em;color:var(--acc-l)">${esc(focus.model)}</span></h2>
      <p>${L.counts.fail || 0} fail and ${L.counts.error || 0} hit provider errors. The triage agent has found ${newBugs} new SDK ${newBugs === 1 ? "bug" : "bugs"} and matched ${dups} to existing issues.</p>
      <div class="acts"><button class="btn light" data-run="${L.run_id}" data-tip="Every probe result from this run">${ico("play")}Open this run</button>
        <a class="btn" href="#/findings" data-tip="Classified failures and draft reports">${ico("bug")}Findings</a>
        <a class="btn" href="#/compare" data-tip="Two targets side by side">${ico("grid")}Compare</a></div></div>
    <div class="banner-art" aria-hidden="true"><div class="orbit"><b></b></div><div class="cube">${"<i></i>".repeat(6)}</div></div>
</section>`;

  const kpis = `<div class="grid g4 mb">
    ${kpi({ cls: "hero-k", icon: "check", label: `Pass rate · ${esc(focus.label)}`, value: num(L.pass_rate, "%"), foot: delta == null ? `${L.counts.pass} of ${counted(L.counts)} that ran` : `<span class="delta ${delta >= 0 ? "up" : "down"}">${delta >= 0 ? "▲" : "▼"} ${Math.abs(delta)} pts</span> vs previous run`, sp: rates, spColor: "#fff", tip: "Passing probes over probes that ran (skips excluded)" })}
    ${kpi({ icon: "bug", icoCls: "ico-r", label: "Findings triaged", value: num(s.findings.length), foot: `${newBugs} new · ${dups} known`, sp: findSorted.map((_, i) => i + 1), spColor: "#fb7185", tip: "Failures the triage agent classified" })}
    ${kpi({ icon: "play", icoCls: "ico-s", label: "Finished runs", value: num(allDone.length), foot: `across ${ran.length} targets`, sp: allDone.map((r) => rate(r.counts)), spColor: "#7dd3fc", tip: "Every finished suite run, all targets" })}
    ${kpi({ icon: "clock", icoCls: "ico-e", label: "Median probe time", value: fmtMs(L.p50_ms), foot: `p90 ${fmtMs(L.p90_ms)} · ${(L.tokens || 0).toLocaleString()} tokens`, sp: L.results.filter((r) => r.latency_ms).map((r) => r.latency_ms), spColor: "#f6a07a", tip: "Wall time per probe on the focus target" })}
  </div>`;

  const series = ran.filter((t) => doneRuns(t.id).some((r) => rate(r.counts) != null)).map((t) => ({
    color: tcolor(t.id), name: t.label,
    pts: doneRuns(t.id).filter((r) => rate(r.counts) != null).map((r) => ({ t: r.started_at, y: rate(r.counts), act: { run: r.id },
      tip: `<div class="tt">${esc(t.label)} · ${rate(r.counts)}%</div><div class="tr"><span><i style="background:${SC.pass}"></i>pass</span><b>${r.counts.pass || 0}</b></div><div class="tr"><span><i style="background:${SC.fail}"></i>fail</span><b>${r.counts.fail || 0}</b></div><div class="tr"><span><i style="background:${SC.error}"></i>error</span><b>${r.counts.error || 0}</b></div><div class="tr muted small"><span>${fmtTime(r.started_at)}</span><span>click to open</span></div>` })),
  }));
  const legend = `<div class="legend">${series.map((x) => `<span><i style="background:${x.color};border-radius:50%"></i>${esc(x.name)}</span>`).join("")}</div>`;

  const trend = `<div class="card"><div class="card-head"><div><h3>Pass rate over time</h3><p class="sub">One line per target. Hover a point, click to open the run.</p></div><span class="spacer"></span>${legend}</div>${lineChart("trend", series)}</div>`;

  const status = `<div class="card"><div class="card-head"><h3>Status</h3><span class="spacer"></span>
      <select id="focus-select" data-tip="Switch the focus target">${ran.map((t) => `<option value="${t.id}" ${t.id === focus.id ? "selected" : ""}>${esc(t.label)}</option>`).join("")}</select></div>
    <div class="donut-wrap">${donut(L.counts)}<div class="donut-legend">${KEYS.map((k) => `<div><i style="background:${SC[k]}"></i>${k}<b>${L.counts[k] || 0}</b></div>`).join("")}</div></div></div>`;

  const maxB = Math.max(1, ...s.blocks.map((b) => KEYS.reduce((a, k) => a + (L.blocks[b]?.[k] || 0), 0)));
  const blockBars = `<div class="card"><div class="card-head"><div><h3>By building block</h3><p class="sub">${esc(focus.label)}. Click a bar for its probes.</p></div></div>
    <div class="bars-v">${s.blocks.map((b, i) => { const c = L.blocks[b] || {}; const tot = KEYS.reduce((a, k) => a + (c[k] || 0), 0);
      return `<div class="bv" data-heat="${focus.id}|${b}" data-tip="${esc(b)}: ${tipCounts(c)}"><div class="stack" style="height:${(100 * tot) / maxB}%">${KEYS.map((k) => (c[k] ? `<span style="height:${(100 * c[k]) / tot}%;background:${SC[k]};animation-delay:${i * 0.05}s"></span>` : "")).join("")}</div><span class="lab">${esc(SHORT[b] || b.slice(0, 5))}</span></div>`; }).join("")}</div></div>`;

  const heatmap = `<div class="card"><div class="card-head"><div><h3>Building blocks × targets</h3><p class="sub">Passing over ran, latest run per target. Click a cell.</p></div><span class="spacer"></span>
      <div class="legend"><span><i style="background:rgba(74,222,128,.5)"></i>all pass</span><span><i style="background:rgba(251,191,36,.5)"></i>half or more</span><span><i style="background:rgba(251,113,133,.5)"></i>under half</span></div></div>
    <div class="tbl-wrap"><table class="heat"><tr><th></th>${ran.map((t) => `<th data-tip="${esc(t.model)}"><span style="color:${tcolor(t.id)}">●</span> ${esc(t.label)}<span class="m">${esc(t.model)}</span></th>`).join("")}</tr>
    ${s.blocks.map((b) => `<tr><td class="name">${esc(b)}</td>${ran.map((t) => { const c = t.latest.blocks[b] || {}; const h = heat(c);
      return `<td class="cell" style="background:${h.bg};color:${h.fg}" data-heat="${t.id}|${b}" data-tip="${esc(b)} on ${esc(t.label)}\n${tipCounts(c)}">${h.label}</td>`; }).join("")}</tr>`).join("")}</table></div></div>`;

  const latency = `<div class="card"><div class="card-head"><div><h3>Probe time by target</h3><p class="sub">Bright bar p50, faint bar p90.</p></div></div>
    ${ran.filter((t) => t.latest.p50_ms != null).map((t) => `<div class="hbar" data-tip="${esc(t.label)}: p50 ${fmtMs(t.latest.p50_ms)}, p90 ${fmtMs(t.latest.p90_ms)}"><span class="nm"><span style="color:${tcolor(t.id)}">●</span> ${esc(t.label)}</span>
      <div class="track"><div class="fill ghost" style="width:${(100 * t.latest.p90_ms) / maxP90}%;background:${tcolor(t.id)}"></div><div class="fill" style="width:${(100 * t.latest.p50_ms) / maxP90}%;background:${tcolor(t.id)}"></div></div><span class="val">${fmtMs(t.latest.p50_ms)}</span></div>`).join("") || `<p class="muted">Shows after a run on a real model.</p>`}</div>`;

  const failTable = `<div class="card"><div class="card-head"><div><h3>Not passing on ${esc(focus.label)}</h3><p class="sub">${failing.length} probes. Open one to triage it.</p></div><span class="spacer"></span><a href="#/runs" class="link">All runs ${ico("arrow")}</a></div>
    ${failing.length ? `<div class="tbl-wrap"><table class="table"><tr><th>Probe</th><th>Status</th><th class="hide-sm">What happened</th><th class="hide-sm">Time</th><th></th></tr>
      ${failing.map((r) => `<tr class="click" data-result="${L.run_id}|${r.probe_id}"><td><div class="t1">${esc(r.title)}</div><div class="t2">${esc(r.probe_id)} ${issueLinks(r.related_issues)}</div></td><td>${chip(r.status)}</td>
        <td class="hide-sm muted small truncate" style="max-width:340px">${esc(r.detail)}</td><td class="hide-sm small mono">${fmtMs(r.latency_ms)}</td><td class="right"><span class="row-arrow">${ico("arrow")}</span></td></tr>`).join("")}</table></div>`
      : `<div class="empty-col">Every probe that ran passed.</div>`}</div>`;

  return keyNotice() + banner + kpis + `<div class="grid rail">
    <div class="grid">
      <div class="grid g2x">${trend}${status}</div>
      ${heatmap}
      <div class="grid g2">${blockBars}${latency}</div>
      ${failTable}
    </div>
    <div class="grid">${aiPanel(failing, L)}${calendarCard()}${recentRuns()}${targetsCard()}</div>
  </div>`;
}
function aiPanel(failing, L) {
  const f = [...state.summary.findings].sort((a, b) => (b.created_at || 0) - (a.created_at || 0)).slice(0, 4);
  const first = failing[0];
  return `<div class="card ai-card"><div class="ai-head"><div class="orb"></div><div><h3 style="justify-content:center">Triage agent</h3>
      <p class="sub">Investigator, classifier, reviewer and a publisher that asks before it writes.</p></div></div>
    <div class="feed">${f.map((x) => `<div class="feed-item" data-finding="${x.id}"><span class="feed-ico ${x.classification === "new_bug" ? "ico-r" : x.classification === "known_issue" ? "ico-s" : "ico-e"}">${ico(x.classification === "new_bug" ? "bug" : x.classification === "known_issue" ? "link" : "shield")}</span>
      <div style="min-width:0"><div class="ft">${esc(x.title || x.probe_id)}</div><div class="fs">${chip(x.classification)} ${x.duplicate_of ? `→ #${esc(x.duplicate_of)}` : ""}</div></div></div>`).join("") || `<div class="empty-col">No findings yet.</div>`}</div>
    ${first ? `<button class="btn primary" style="width:100%;justify-content:center;margin-top:14px" data-result="${L.run_id}|${first.probe_id}" data-tip="Opens ${esc(first.probe_id)}, the first failing probe">${ico("spark")}Triage a failing probe</button>` : ""}</div>`;
}
function calendarCard() {
  const runs = state.summary.runs;
  const byDay = {};
  runs.forEach((r) => { const k = dayKey(r.started_at); byDay[k] = (byDay[k] || 0) + 1; });
  const latest = runs.length ? new Date(Math.max(...runs.map((r) => r.started_at)) * 1000) : new Date();
  const base = new Date(latest.getFullYear(), latest.getMonth() + state.calOffset, 1);
  const startDow = (base.getDay() + 6) % 7, daysIn = new Date(base.getFullYear(), base.getMonth() + 1, 0).getDate();
  const todayK = dayKey(Date.now() / 1000);
  const cells = [];
  for (let i = 0; i < startDow; i++) cells.push(`<span class="d other"></span>`);
  for (let d = 1; d <= daysIn; d++) {
    const k = `${base.getFullYear()}-${String(base.getMonth() + 1).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
    const n = byDay[k];
    cells.push(`<span class="d ${n ? "has" : ""} ${k === todayK ? "today" : ""}" ${n ? `data-day="${k}" data-tip="${n} run${n > 1 ? "s" : ""}"` : ""}>${d}</span>`);
  }
  return `<div class="card" id="cal-card"><div class="card-head"><h3>${base.toLocaleDateString(undefined, { month: "long", year: "numeric" })}</h3><span class="spacer"></span>
      <button class="icon-btn sm" data-act="cal" data-arg="-1" aria-label="Previous month" data-tip="Previous month">${ico("chevL")}</button><button class="icon-btn sm" data-act="cal" data-arg="1" aria-label="Next month" data-tip="Next month">${ico("chevR")}</button></div>
    <div class="cal">${["M", "T", "W", "T", "F", "S", "S"].map((d) => `<span class="dow">${d}</span>`).join("")}${cells.join("")}</div></div>`;
}
function recentRuns() {
  const items = state.summary.runs.slice(0, 6).map((r) => {
    const c = r.counts || {}, live = r.status === "running";
    const color = live ? "var(--acc)" : c.fail || c.error ? SC.fail : SC.pass;
    return `<li data-run="${r.id}"><span class="dot ${live ? "live" : ""}" style="background:${color}"></span><div style="flex:1;min-width:0"><div class="t1">${esc(r.target)} <span class="muted small mono">${esc(r.model)}</span></div>
      <div class="t2">${live ? "running now" : `${c.pass || 0} pass · ${(c.fail || 0) + (c.error || 0)} not passing`} · ${ago(r.started_at)}</div>${stackBar(c, false)}</div></li>`;
  }).join("");
  return `<div class="card"><div class="card-head"><h3>Recent runs</h3><span class="spacer"></span><a class="link" href="#/runs">All ${ico("arrow")}</a></div><ul class="timeline">${items || '<div class="empty-col">No runs yet.</div>'}</ul></div>`;
}
function targetsCard() {
  return `<div class="card"><div class="card-head"><div><h3>Targets</h3><p class="sub">Keys are read from .env, never stored.</p></div></div>
    ${state.summary.targets.map((t) => `<div class="target-row"><span class="av" style="background:${tcolor(t.id)}22;color:${tcolor(t.id)}">${esc(t.label[0])}</span>
      <div style="flex:1;min-width:0"><div style="font-weight:600">${esc(t.label)}</div><div class="muted small mono truncate">${esc(t.model)}</div></div>
      ${t.latest ? `<span class="small mono" style="color:${tcolor(t.id)}">${t.latest.pass_rate ?? "–"}%</span>` : ""}
      ${STATIC ? "" : t.ready ? chip("ready") : `<span class="chip skip" data-tip="Add ${esc(t.key_env)} to .env">needs key</span>`}</div>`).join("")}</div>`;
}

// ------------------------------------------------------------ runs
async function viewRuns() {
  const runs = await cached("/api/runs");
  if (!runs.length) return keyNotice() + emptyRuns();
  const day = params().get("day");
  const statuses = [...new Set(runs.map((r) => r.status))];
  const last = [...runs].sort((a, b) => a.started_at - b.started_at).slice(-28);
  const maxT = Math.max(1, ...last.map((r) => KEYS.reduce((a, k) => a + (r.counts?.[k] || 0), 0)));
  const targets = [...new Set(runs.map((r) => r.target))];
  const totalDone = runs.filter((r) => r.status === "done");
  const avg = Math.round(totalDone.reduce((a, r) => a + (rate(r.counts) || 0), 0) / Math.max(1, totalDone.length));
  const durs = totalDone.filter((r) => r.finished_at).map((r) => r.finished_at - r.started_at);
  return `<div class="grid g4 mb">
      ${kpi({ cls: "hero-k", icon: "play", label: "Runs", value: num(runs.length), foot: `${totalDone.length} finished`, sp: last.map((r) => counted(r.counts)), spColor: "#fff" })}
      ${kpi({ icon: "check", icoCls: "ico-g", label: "Average pass rate", value: num(avg, "%"), foot: "finished runs, all targets", sp: totalDone.map((r) => rate(r.counts)), spColor: "#4ade80" })}
      ${kpi({ icon: "grid", icoCls: "ico-l", label: "Targets run", value: num(targets.length), foot: targets.slice(0, 3).join(", ") })}
      ${kpi({ icon: "clock", icoCls: "ico-e", label: "Median run time", value: durs.length ? fmtMs(Math.round(durs.sort((a, b) => a - b)[Math.floor(durs.length / 2)] * 1000)) : "–", foot: "start to finish", sp: durs, spColor: "#f6a07a" })}
    </div>
    <div class="card mb"><div class="card-head"><div><h3>Last ${last.length} runs</h3><p class="sub">Stacked results per run, oldest on the left. Click a bar.</p></div><span class="spacer"></span>
      <div class="legend">${KEYS.map((k) => `<span><i style="background:${SC[k]}"></i>${k}</span>`).join("")}</div></div>
      <div class="bars-v tall">${last.map((r, i) => { const c = r.counts || {}; const tot = KEYS.reduce((a, k) => a + (c[k] || 0), 0) || 0;
        return `<div class="bv" data-run="${r.id}" data-tip="${esc(r.target)} · ${fmtTime(r.started_at)}\n${tipCounts(c)}"><div class="stack" style="height:${Math.max(3, (100 * tot) / maxT)}%">${KEYS.map((k) => (c[k] ? `<span style="height:${(100 * c[k]) / tot}%;background:${SC[k]};animation-delay:${i * 0.025}s"></span>` : "")).join("")}</div><span class="lab" style="color:${tcolor(r.target)}">●</span></div>`; }).join("")}</div></div>
    <div class="toolbar"><label class="input">${ico("search")}<input id="runs-q" placeholder="Search target, model or run id" value="${esc(state.runQuery)}" /></label>
      ${seg("runStatus", [["all", "All"], ...statuses.map((x) => [x, x[0].toUpperCase() + x.slice(1)])], state.runStatus)}
      <select id="runs-t" data-tip="Filter by target"><option value="all">All targets</option>${targets.map((t) => `<option value="${esc(t)}" ${t === state.runTarget ? "selected" : ""}>${esc(t)}</option>`).join("")}</select>
      ${day ? `<span class="chip running nodot">Day ${esc(day)} <a href="#/runs" data-tip="Clear day filter" style="color:inherit">✕</a></span>` : ""}</div>
    <div class="card" id="runs-table">${runsTable()}</div>`;
}
function runsTable() {
  const day = params().get("day"), q = state.runQuery.toLowerCase();
  const rows = (state.cache["/api/runs"] || []).filter((r) => (state.runStatus === "all" || r.status === state.runStatus) && (state.runTarget === "all" || r.target === state.runTarget)
    && (!day || dayKey(r.started_at) === day) && (!q || `${r.target} ${r.model} ${r.id}`.toLowerCase().includes(q)));
  if (!rows.length) return `<div class="empty-col">No runs match these filters.</div>`;
  return `<div class="tbl-wrap"><table class="table"><tr><th>Started</th><th>Target</th><th class="hide-sm">Model</th><th>Result</th><th class="hide-sm">Pass</th><th class="hide-sm">Duration</th><th>Status</th><th></th></tr>
    ${rows.map((r) => { const c = r.counts || {}; const dur = r.finished_at ? fmtMs(Math.round((r.finished_at - r.started_at) * 1000)) : "–";
      return `<tr class="click" data-run="${r.id}"><td class="nowrap"><div class="t1">${ago(r.started_at)}</div><div class="t2">${esc(r.id)}</div></td>
        <td class="nowrap"><span style="color:${tcolor(r.target)}">●</span> ${esc(r.target)}</td><td class="hide-sm mono small">${esc(r.model)}</td>
        <td style="min-width:150px">${stackBar(c)}<div class="muted small" style="margin-top:5px">${c.pass || 0} · ${c.fail || 0} · ${c.error || 0} · ${c.skip || 0}</div></td>
        <td class="hide-sm mono">${rate(c) ?? "–"}%</td><td class="hide-sm mono small">${dur}</td><td>${chip(r.status)}</td><td class="right"><span class="row-arrow">${ico("arrow")}</span></td></tr>`; }).join("")}</table></div>`;
}

// ------------------------------------------------------------ probes
async function viewProbes() {
  const s = state.summary;
  const ran = s.targets.filter((t) => t.latest);
  const blockTotals = (b) => { const c = { pass: 0, fail: 0, error: 0, skip: 0 }; ran.forEach((t) => KEYS.forEach((k) => (c[k] += t.latest.blocks[b]?.[k] || 0))); return c; };
  const all = { pass: 0, fail: 0, error: 0, skip: 0 };
  s.blocks.forEach((b) => { const c = blockTotals(b); KEYS.forEach((k) => (all[k] += c[k])); });
  const mbar = (c) => { const tot = KEYS.reduce((a, k) => a + c[k], 0) || 1; return `<span class="mbar">${KEYS.map((k) => `<i style="width:${(100 * c[k]) / tot}%;background:${SC[k]}"></i>`).join("")}</span>`; };
  const noModel = s.probes.filter((p) => !p.needs_model).length;
  const linked = new Set(s.probes.flatMap((p) => p.related_issues || [])).size;
  return `<div class="grid g4 mb">
      ${kpi({ cls: "hero-k", icon: "check", label: "Probes", value: num(s.probe_count), foot: `${s.blocks.length} building blocks` })}
      ${kpi({ icon: "grid", icoCls: "ico-s", label: "Results stored", value: num(ran.reduce((a, t) => a + t.latest.results.length, 0)), foot: `latest run on ${ran.length} targets` })}
      ${kpi({ icon: "shield", icoCls: "ico-g", label: "Run offline", value: num(noModel), foot: "need no model or key" })}
      ${kpi({ icon: "link", icoCls: "ico-p", label: "Linked issues", value: num(linked), foot: "OpenMinion issues probes cover" })}
    </div>
    <div class="ptabs mb">${[["all", "All", all], ...s.blocks.map((b) => [b, b, blockTotals(b)])].map(([v, label, c]) => `<button class="ptab ${state.probeBlock === v ? "on" : ""}" data-ptab="${esc(v)}" data-tip="${tipCounts(c)}">${esc(label)}${mbar(c)}</button>`).join("")}</div>
    <div class="toolbar"><label class="input">${ico("search")}<input id="probe-q" placeholder="Search probes" value="${esc(state.probeQuery)}" /></label>
      ${seg("probeFailing", [["all", "All probes"], ["failing", "Not passing somewhere", "Fail or error on at least one target"]], state.probeFailing)}
      <span class="spacer"></span><div class="legend">${KEYS.map((k) => `<span><i style="background:${SC[k]};border-radius:50%"></i>${k}</span>`).join("")}</div></div>
    <div class="card" id="probe-matrix">${probeMatrix()}</div>`;
}
function probeMatrix() {
  const s = state.summary;
  const ran = s.targets.filter((t) => t.latest);
  const by = Object.fromEntries(ran.map((t) => [t.id, Object.fromEntries(t.latest.results.map((r) => [r.probe_id, r]))]));
  const q = state.probeQuery.toLowerCase();
  const rows = s.probes.filter((p) => (state.probeBlock === "all" || p.block === state.probeBlock) && (!q || `${p.id} ${p.title} ${p.expect}`.toLowerCase().includes(q))
    && (state.probeFailing === "all" || ran.some((t) => ["fail", "error"].includes(by[t.id][p.id]?.status))));
  if (!rows.length) return `<div class="empty-col">No probes match.</div>`;
  return `<div class="tbl-wrap"><table class="table"><tr><th>Probe</th><th class="hide-sm">Block</th>${ran.map((t) => `<th class="nowrap" style="text-align:center" data-tip="${esc(t.model)}"><span style="color:${tcolor(t.id)}">●</span> ${esc(t.label)}</th>`).join("")}</tr>
    ${rows.map((p) => `<tr><td style="min-width:240px"><a class="t1 plink" data-probe="${esc(p.id)}" data-tip="Probe details and every target's result">${esc(p.title)}</a><div class="t2">${esc(p.id)} ${issueLinks(p.related_issues)}${p.needs_model ? "" : ' <span class="chip skip nodot">offline</span>'}</div></td>
      <td class="hide-sm"><span class="chip label">${esc(p.block)}</span></td>
      ${ran.map((t) => { const r = by[t.id][p.id]; return `<td style="text-align:center">${r ? `<span class="dotcell" data-result="${t.latest.run_id}|${p.id}" data-tip="${esc(t.label)}: ${r.status} · ${fmtMs(r.latency_ms)}${r.detail ? "\n" + esc(String(r.detail).slice(0, 120)) : ""}" style="background:${SC[r.status] || SC.skip}1f"><i style="background:${SC[r.status] || SC.skip}"></i></span>` : '<span class="muted">–</span>'}</td>`; }).join("")}</tr>`).join("")}</table></div>`;
}

// ------------------------------------------------------------ compare
async function viewCompare() {
  const s = state.summary;
  const ran = s.targets.filter((t) => t.latest);
  if (ran.length < 2) {
    return keyNotice() + `<div class="card empty"><div class="icon">⇄</div><h3>Run at least two targets to compare</h3>
      <p>The useful pair is Cortensor Portal and Groq: both serve gpt-oss-20b, so differences come from the network and the adapter, not the model.</p></div>`;
  }
  const p = params();
  const pick = (id, fb) => ran.find((t) => t.id === id) || fb;
  const a = pick(p.get("a"), ran.find((t) => t.network === "cortensor") || ran.find((t) => t.id === state.focus) || ran[0]);
  const b = pick(p.get("b"), ran.find((t) => t.id !== a.id && t.network !== "offline") || ran.find((t) => t.id !== a.id));
  const ra = Object.fromEntries(a.latest.results.map((r) => [r.probe_id, r]));
  const rb = Object.fromEntries(b.latest.results.map((r) => [r.probe_id, r]));
  const diffs = s.probes.filter((x) => ra[x.id] && rb[x.id] && ra[x.id].status !== rb[x.id].status);
  const aOnly = diffs.filter((x) => ra[x.id].status === "pass").length, bOnly = diffs.filter((x) => rb[x.id].status === "pass").length;
  const sel = (name, cur) => `<select data-compare="${name}" data-tip="Pick target ${name.toUpperCase()}">${ran.map((t) => `<option value="${t.id}" ${t.id === cur.id ? "selected" : ""}>${esc(t.label)} · ${esc(t.model)}</option>`).join("")}</select>`;
  const ca = tcolor(a.id), cb = b.id === a.id ? "#fff" : tcolor(b.id);
  const side = (t, c) => `<div class="card cmp-card" style="--tc:${c}"><div class="cmp-top">${ring(t.latest.pass_rate, 88, c, 8)}<div><div class="muted small">${esc(t.network)}</div><h3 style="font-size:18px">${esc(t.label)}</h3><div class="mono small muted">${esc(t.model)}</div></div></div>
    <div class="stats3">${[["p50", fmtMs(t.latest.p50_ms)], ["p90", fmtMs(t.latest.p90_ms)], ["tokens", (t.latest.tokens || 0).toLocaleString()]].map(([k, v]) => `<div class="mini"><span>${k}</span><b>${v}</b></div>`).join("")}</div>${stackBar(t.latest.counts)}</div>`;
  const max = Math.max(1, ...s.probes.map((x) => Math.max(ra[x.id]?.latency_ms || 0, rb[x.id]?.latency_ms || 0)));
  const rows = s.probes.filter((x) => state.diffOnly === "all" || diffs.includes(x));
  return `<div class="toolbar">${sel("a", a)}<button class="icon-btn" data-act="swap" data-tip="Swap A and B" aria-label="Swap">⇄</button>${sel("b", b)}</div>
    <div class="grid g3 mb">${side(a, ca)}
      <div class="card cmp-mid"><div class="muted small">Probes with different outcomes</div><div class="big">${num(diffs.length)}</div>
        <div class="vs"><span style="color:${ca}">${aOnly} only pass on ${esc(a.label)}</span><span style="color:${cb}">${bOnly} only pass on ${esc(b.label)}</span></div>
        <p class="sub">Same probes, same checks. A gap here is the network, the adapter or the model.</p></div>
      ${side(b, cb)}</div>
    <div class="grid g2 mb"><div class="card"><div class="card-head"><div><h3>Pass rate by block</h3><p class="sub">Hover a point for the number.</p></div><span class="spacer"></span>
        <div class="legend"><span><i style="background:${ca}"></i>${esc(a.label)}</span><span><i style="background:${cb}"></i>${esc(b.label)}</span></div></div>
        ${radar(s.blocks, [{ name: a.label, color: ca, vals: s.blocks.map((x) => rate(a.latest.blocks[x])) }, { name: b.label, color: cb, vals: s.blocks.map((x) => rate(b.latest.blocks[x])) }])}</div>
      <div class="card"><div class="card-head"><div><h3>Where they differ</h3><p class="sub">Click a row for the result.</p></div></div>
        ${diffs.length ? `<div class="feed">${diffs.slice(0, 7).map((x) => `<div class="feed-item" data-result="${a.latest.run_id}|${x.id}"><div style="flex:1;min-width:0"><div class="ft truncate">${esc(x.title)}</div><div class="fs mono">${esc(x.id)}</div></div>${chip(ra[x.id].status)}<span class="muted">vs</span>${chip(rb[x.id].status)}</div>`).join("")}</div>` : `<div class="empty-col">Same outcome on every probe.</div>`}</div></div>
    <div class="card"><div class="card-head"><div><h3>Probe by probe</h3><p class="sub">Bars show wall time per probe.</p></div><span class="spacer"></span>${seg("diffOnly", [["all", "All"], ["diff", `Different (${diffs.length})`]], state.diffOnly)}</div>
    <div class="tbl-wrap"><table class="table"><tr><th>Probe</th><th style="color:${ca}">${esc(a.label)}</th><th style="color:${cb}">${esc(b.label)}</th><th class="hide-sm" style="width:34%">Time</th></tr>
    ${rows.map((x) => { const X = ra[x.id], Y = rb[x.id], differ = X && Y && X.status !== Y.status;
      return `<tr class="${differ ? "diff" : ""}"><td><a class="t1 plink" data-probe="${esc(x.id)}">${esc(x.title)}</a><div class="t2">${esc(x.id)}</div></td>
        <td>${X ? `<span class="click-chip" data-result="${a.latest.run_id}|${x.id}">${chip(X.status)}</span>` : "–"}</td><td>${Y ? `<span class="click-chip" data-result="${b.latest.run_id}|${x.id}">${chip(Y.status)}</span>` : "–"}</td>
        <td class="hide-sm"><div class="hbar slim"><div class="track"><div class="fill" style="width:${(100 * (X?.latency_ms || 0)) / max}%;background:${ca}"></div></div><span class="val">${fmtMs(X?.latency_ms)}</span></div>
          <div class="hbar slim"><div class="track"><div class="fill" style="width:${(100 * (Y?.latency_ms || 0)) / max}%;background:${cb}"></div></div><span class="val">${fmtMs(Y?.latency_ms)}</span></div></td></tr>`; }).join("")}</table></div></div>`;
}

// ------------------------------------------------------------ findings
async function viewFindings() {
  const s = state.summary, f = s.findings;
  const n = (k) => findingsBy(k).length;
  const saved = f.filter((x) => x.approval === "approved").length, pending = f.filter((x) => x.approval === "pending").length;
  const stats = `<div class="grid g4 mb">
    ${kpi({ cls: "hero-k", icon: "bug", label: "New SDK bugs", value: num(n("new_bug")), foot: "each drafted as a report" })}
    ${kpi({ icon: "link", icoCls: "ico-s", label: "Known issues", value: num(n("known_issue")), foot: `matched against ${s.known_issue_count} indexed` })}
    ${kpi({ icon: "shield", icoCls: "ico-e", label: "Provider limits", value: num(n("provider_limit")), foot: "model or network, not the SDK" })}
    ${kpi({ icon: "check", icoCls: "ico-g", label: "Drafts saved", value: num(saved), foot: `${pending} waiting for approval` })}</div>`;
  const pipe = `<div class="card mb"><div class="card-head"><div><h3>How a failure becomes a finding</h3><p class="sub">Four OpenMinion agents. The last one stops for your approval.</p></div></div>
    <div class="pipe-strip">${[["01", "Investigator", "reads evidence, searches issues", f.length], ["02", "Classifier", "typed verdict", f.length], ["03", "Reviewer", "subagent second opinion", f.filter((x) => x.review).length], ["04", "Approval", "approval_callback", f.filter((x) => x.approval && x.approval !== "none").length], ["05", "Draft saved", "reports/drafts/*.md", saved]]
      .map(([k, t, d, v]) => `<div class="ps" data-tip="${esc(d)}"><span class="pn">${k}</span><b>${v}</b><div>${t}</div><span>${d}</span></div>`).join("")}</div></div>`;
  if (!f.length) return stats + pipe + `<div class="card empty"><div class="icon">${ico("bug")}</div><h3>No findings yet</h3><p>Open a failed probe from a run and press Triage with agent. It classifies the failure, checks it against known issues and drafts a report.</p><a class="btn primary" href="#/overview">Find a failing probe</a></div>`;
  const col = (title, color, items) => `<div><div class="col-h"><i style="width:8px;height:8px;border-radius:50%;background:${color}"></i>${title}<span class="n">${items.length}</span></div>
    ${items.map((x) => `<div class="fcard" data-finding="${x.id}"><div class="fm">${chip(x.classification)}${x.duplicate_of ? `<span class="mono" style="color:var(--sky)">#${esc(x.duplicate_of)}</span>` : ""}<span class="spacer"></span>${x.approval === "approved" ? chip("approved", "saved") : x.approval === "denied" ? chip("denied") : x.approval === "pending" ? chip("pending") : ""}</div>
      <div class="ft">${esc(x.title || x.probe_id)}</div><div class="muted small" style="display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden">${esc(x.summary || "")}</div>
      <div class="fm mono"><span>${esc(x.probe_id)}</span><span class="spacer"></span><span>${esc(x.triage_target)}</span></div></div>`).join("") || `<div class="empty-col">None</div>`}</div>`;
  return stats + pipe + `<div class="board">${col("New bugs", SC.fail, findingsBy("new_bug"))}${col("Known issues", "#7dd3fc", findingsBy("known_issue"))}${col("Not the SDK", SC.error, f.filter((x) => !["new_bug", "known_issue"].includes(x.classification)))}</div>`;
}

// ------------------------------------------------------------ models
async function viewModels() {
  const s = state.summary;
  const card = (t) => {
    const L = t.latest, c = tcolor(t.id);
    const runs = doneRuns(t.id);
    return `<div class="card model-card" style="--tc:${c}"><div class="mh"><span class="avatar" style="background:${c}22;color:${c}">${esc(t.label[0])}</span>
        <div style="flex:1;min-width:0"><h3>${esc(t.label)}</h3><div class="mono small muted truncate">${esc(t.model)}</div></div>${chip(t.network)}</div>
      ${L ? `<div class="mrow">${ring(L.pass_rate, 92, c, 8)}<div class="stats3" style="flex:1">${[["p50", fmtMs(L.p50_ms)], ["p90", fmtMs(L.p90_ms)], ["runs", runs.length]].map(([k, v]) => `<div class="mini"><span>${k}</span><b>${v}</b></div>`).join("")}</div></div>
        <div class="blocks-row">${s.blocks.map((b) => { const h = heat(L.blocks[b]); return `<i style="background:${h.bg};box-shadow:inset 0 0 0 1px ${h.fg}33" data-heat="${t.id}|${b}" data-tip="${esc(b)}: ${tipCounts(L.blocks[b])}"></i>`; }).join("")}</div>
        ${runs.length > 1 ? `<div class="mspark">${spark(runs.map((r) => rate(r.counts)), c)}<span class="muted small">pass rate, last ${runs.length} runs</span></div>` : ""}
        <div class="acts"><button class="btn sm" data-run="${L.run_id}" data-tip="Open the latest run">${ico("play")}Latest run</button>
          <a class="btn sm" href="#/compare?a=${t.id}&b=${state.focus === t.id ? (s.targets.find((x) => x.latest && x.id !== t.id) || {}).id : state.focus}" data-tip="Compare with another target">${ico("grid")}Compare</a>
          <button class="btn sm" data-act="run-target" data-arg="${t.id}" data-tip="Run the suite on ${esc(t.label)}">Run again</button></div>`
      : `<div class="empty-col">${STATIC || t.ready ? "No runs yet." : `Add <code>${esc(t.key_env)}</code> to .env to run it.`}</div>
        <div class="acts"><button class="btn sm" data-act="run-target" data-arg="${t.id}" ${!STATIC && !t.ready ? "disabled" : ""} data-tip="${!STATIC && !t.ready ? "Needs an API key" : "Run the suite"}">${ico("play")}Run suite</button></div>`}
      ${t.note ? `<p class="muted small" style="margin:0">${esc(t.note)}</p>` : ""}</div>`;
  };
  const ran = s.targets.filter((t) => t.latest);
  const best = [...ran].sort((a, b) => (b.latest.pass_rate || 0) - (a.latest.pass_rate || 0))[0];
  const fastest = [...ran].filter((t) => t.latest.p50_ms).sort((a, b) => a.latest.p50_ms - b.latest.p50_ms)[0];
  return `<div class="grid g4 mb">
      ${kpi({ cls: "hero-k", icon: "grid", label: "Targets", value: num(s.targets.length), foot: `${ran.length} with results` })}
      ${kpi({ icon: "check", icoCls: "ico-g", label: "Best pass rate", value: best ? num(best.latest.pass_rate, "%") : "–", foot: best ? esc(best.label) : "" })}
      ${kpi({ icon: "clock", icoCls: "ico-e", label: "Fastest p50", value: fastest ? fmtMs(fastest.latest.p50_ms) : "–", foot: fastest ? esc(fastest.label) : "" })}
      ${kpi({ icon: "shield", icoCls: "ico-l", label: "Networks", value: num(new Set(s.targets.map((t) => t.network)).size), foot: [...new Set(s.targets.map((t) => t.network))].join(", ") })}</div>
    <div class="grid g3">${s.targets.map(card).join("")}</div>`;
}

// ------------------------------------------------------------ issues
async function viewIssues() {
  const issues = await cached("/api/issues");
  const s = state.summary;
  const refd = new Set(s.probes.flatMap((p) => p.related_issues || []).map(Number));
  const dupd = new Set(s.findings.map((f) => Number(f.duplicate_of)).filter(Boolean));
  const open = issues.filter((i) => i.state === "open").length;
  const labels = {};
  issues.forEach((i) => i.labels.forEach((l) => (labels[l] = (labels[l] || 0) + 1)));
  const top = Object.entries(labels).sort((a, b) => b[1] - a[1]).slice(0, 9);
  return `<div class="grid g4 mb">
      ${kpi({ cls: "hero-k", icon: "search", label: "Indexed issues", value: num(issues.length), foot: "openminion/openminion, searched offline" })}
      ${kpi({ icon: "spark", icoCls: "ico-s", label: "Open", value: num(open), foot: `${issues.length - open} closed`, tip: "Triage checks these before it drafts a new report" })}
      ${kpi({ icon: "check", icoCls: "ico-l", label: "Covered by probes", value: num(refd.size), foot: "a probe checks the behaviour" })}
      ${kpi({ icon: "link", icoCls: "ico-p", label: "Matched by triage", value: num(dupd.size), foot: "found as duplicates, no new report" })}</div>
    <div class="toolbar"><label class="input grow">${ico("search")}<input id="issue-q" placeholder="Search titles and bodies, e.g. skill goal, timeout, gemma" value="${esc(state.issueQuery)}" /></label>
      ${seg("issueState", [["all", "All"], ["open", "Open"], ["closed", "Closed"], ["probed", "Covered", "Issues a probe checks"]], state.issueState)}</div>
    <div class="label-row mb">${top.map(([l, n]) => `<button class="chip label lbtn ${state.issueLabel === l ? "on" : ""}" data-label="${esc(l)}" data-tip="${n} issues">${esc(l)} <span class="muted">${n}</span></button>`).join("")}</div>
    <div class="card" id="issue-list">${issueList()}</div>`;
}
function issueList() {
  const s = state.summary;
  const refd = new Set(s.probes.flatMap((p) => p.related_issues || []).map(Number));
  const q = state.issueQuery.trim().toLowerCase();
  const terms = q.split(/\s+/).filter(Boolean);
  const all = (state.cache["/api/issues"] || []).filter((i) => (state.issueState === "all" || (state.issueState === "probed" ? refd.has(i.number) : i.state === state.issueState))
    && (!state.issueLabel || i.labels.includes(state.issueLabel)) && terms.every((t) => `#${i.number} ${i.title} ${i.excerpt}`.toLowerCase().includes(t)));
  if (!all.length) return `<div class="empty-col">No issues match.</div>`;
  const hl = (text) => { let h = esc(text); terms.forEach((t) => { if (t.length > 1) h = h.replace(new RegExp(`(${t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")})`, "gi"), "<mark>$1</mark>"); }); return h; };
  return `<div class="muted small" style="padding:0 8px 6px">${all.length} issues</div>` + all.slice(0, state.issueLimit).map((i) => `<div class="issue-row" data-issue="${i.number}">
      <span class="num">#${i.number}</span><div style="min-width:0"><div class="it">${hl(i.title)}</div><div class="ix">${hl(i.excerpt)}</div>
        <div class="labels">${i.labels.slice(0, 4).map((l) => `<span class="chip label">${esc(l)}</span>`).join("")}${refd.has(i.number) ? '<span class="chip running nodot">probed</span>' : ""}</div></div>${chip(i.state)}</div>`).join("")
    + (all.length > state.issueLimit ? `<div class="pager"><button class="btn" data-act="more-issues">Show ${Math.min(40, all.length - state.issueLimit)} more</button></div>` : "");
}

// ------------------------------------------------------------ report
async function viewReport() {
  const text = await cached("/api/report.md");
  const s = state.summary;
  const heads = [...String(text).matchAll(/^##\s+(.*)$/gm)].map((m) => m[1]);
  return `<div class="grid report-grid"><div class="card"><div class="card-head"><div><h3>BUILDING_BLOCKS_TESTED.md</h3><p class="sub">Generated from the latest run on each target.</p></div><span class="spacer"></span>
      <button class="btn sm" data-act="copy-report" data-tip="Copy the markdown">${ico("copy")}Copy</button><a class="btn sm" href="/api/report.md" download="BUILDING_BLOCKS_TESTED.md" data-tip="Download the .md file">${ico("down")}Download</a></div>
      <div class="md">${md(text)}</div></div>
    <div class="grid" style="align-self:start;position:sticky;top:90px"><div class="card"><h3>In this report</h3><div class="toc">${heads.map((h, i) => `<a data-toc="${i}">${esc(h)}</a>`).join("") || '<span class="muted small">No sections</span>'}</div></div>
      <div class="card"><h3>Coverage</h3><div class="stats3" style="margin-top:12px">${[["blocks", s.blocks.length], ["probes", s.probe_count], ["targets", s.targets.filter((t) => t.latest).length]].map(([k, v]) => `<div class="mini"><span>${k}</span><b>${v}</b></div>`).join("")}</div></div></div></div>`;
}

// ------------------------------------------------------------ drawers
async function showRun(runId, follow = true) {
  if (!$("#drawer").classList.contains("open") || state.drawerRun !== runId) drawerLoading("Loading run…");
  let run;
  try { run = await api(`/api/runs/${runId}`); } catch (err) { return openDrawer("Run", "", `<div class="notice">${esc(err.message)}</div>`); }
  state.drawerRun = runId;
  const c = { pass: 0, fail: 0, error: 0, skip: 0 };
  run.results.forEach((r) => (c[r.status] = (c[r.status] || 0) + 1));
  const done = run.results.length, total = run.total || done, live = run.status === "running";
  const rows = run.results.map((r) => `<tr class="click" data-result="${run.id}|${r.probe_id}"><td><div class="t1">${esc(r.title)}</div><div class="t2">${esc(r.probe_id)}</div></td>
    <td>${chip(r.status)}</td><td class="nowrap small mono">${fmtMs(r.latency_ms)}</td><td class="hide-sm muted small truncate" style="max-width:220px">${esc(r.detail)}</td></tr>`).join("");
  openDrawer(`${run.target} · ${run.model}`, chip(run.status, live ? `running ${done}/${total}` : run.status), `
    <div class="run-head">${donut(c, 140)}<div style="flex:1;min-width:0"><dl class="kv"><dt>Run</dt><dd class="mono">${esc(run.id)}</dd><dt>Started</dt><dd>${fmtTime(run.started_at)}</dd><dt>OpenMinion</dt><dd>${esc(run.openminion_version || "–")}</dd>
      <dt>Network</dt><dd>${chip(run.network)}</dd><dt>Progress</dt><dd><div class="track" style="height:8px"><div class="fill" style="width:${(100 * done) / Math.max(1, total)}%"></div></div><div class="muted small" style="margin-top:6px">${done} of ${total} probes · ${tipCounts(c)}</div></dd></dl>
      ${live ? `<button class="btn sm danger" data-act="stop" data-arg="${run.id}" data-tip="Stop after the current probe">Stop run</button>` : ""}${run.error ? `<div class="notice">${esc(run.error)}</div>` : ""}</div></div>
    <div class="tbl-wrap"><table class="table"><tr><th>Probe</th><th>Status</th><th>Time</th><th class="hide-sm">Detail</th></tr>${rows}
    ${live ? `<tr><td colspan="4"><div class="sk" style="height:34px"></div></td></tr>` : ""}</table></div>`);
  if (live && follow) followRun(run.id);
}
function followRun(runId) {
  if (STATIC || state.liveRun?.id === runId) return;
  if (state.liveRun?.source) state.liveRun.source.close();
  const source = new EventSource(`/api/runs/${runId}/events`);
  state.liveRun = { id: runId, source };
  let timer = null;
  source.onmessage = (msg) => {
    const ev = JSON.parse(msg.data);
    if (ev.event !== "probe_result" && ev.event !== "finished") return;
    clearTimeout(timer);
    timer = setTimeout(async () => {
      if (state.drawerRun === runId && $("#drawer").classList.contains("open")) await showRun(runId, false);
      if (ev.event === "finished") {
        source.close();
        if (state.liveRun?.id === runId) state.liveRun = null;
        toast(`Run ${ev.status}`);
        reload();
      }
    }, 120);
  };
  source.onerror = () => { source.close(); if (state.liveRun?.id === runId) state.liveRun = null; };
}
async function showResult(runId, probeId) {
  drawerLoading("Loading result…");
  let run;
  try { run = await api(`/api/runs/${runId}`); } catch (err) { return openDrawer("Result", "", `<div class="notice">${esc(err.message)}</div>`); }
  const r = run.results.find((x) => x.probe_id === probeId);
  if (!r) return openDrawer("Result not found", "", `<div class="empty-col">This run has no result for ${esc(probeId)}.</div>`);
  state.drawerRun = null;
  const tel = r.telemetry || {};
  const canTriage = r.status === "fail" || r.status === "error";
  const existing = state.summary.findings.filter((f) => f.run_id === runId && f.probe_id === probeId);
  openDrawer(r.title, `${chip(r.status)} <span class="chip label">${esc(run.target)}</span>`, `
    <div class="tele">${[["time", fmtMs(r.latency_ms)], ["turns", tel.turns || 0], ["LLM calls", tel.llm_calls || 0], ["tokens", (tel.tokens || 0).toLocaleString()], ["tool calls", tel.tool_calls || 0]].map(([k, v]) => `<div class="mini"><span>${k}</span><b>${v}</b></div>`).join("")}</div>
    <div class="compare-box"><div class="exp"><div class="cl">Expected</div><div class="cv">${esc(r.expected || r.expect || "–")}</div></div><div class="act"><div class="cl">Actual</div><div class="cv">${esc(r.actual || "–")}</div></div></div>
    <dl class="kv"><dt>Probe</dt><dd><a class="mono plink" data-probe="${esc(r.probe_id)}">${esc(r.probe_id)}</a> ${issueLinks(r.related_issues)}</dd><dt>Target</dt><dd>${esc(run.target)} · <span class="mono">${esc(run.model)}</span></dd>
      <dt>Passes when</dt><dd>${esc(r.expect)}</dd><dt>Detail</dt><dd>${esc(r.detail)}</dd></dl>
    ${existing.length ? `<div class="feed mb">${existing.map((x) => `<div class="feed-item" data-finding="${x.id}"><span class="feed-ico ico-l">${ico("spark")}</span><div><div class="ft">Already triaged: ${esc(x.classification.replace("_", " "))}</div><div class="fs">${esc(x.title || "")}</div></div></div>`).join("")}</div>` : ""}
    ${canTriage ? `<div class="triage-cta"><div class="orb sm"></div><div style="flex:1"><strong>Triage with agent</strong><div class="muted small">Classifies it, checks ${state.summary.known_issue_count} known issues, drafts a report and asks you before saving.</div></div>
      <button class="btn primary" id="triage-btn" data-act="triage" data-arg="${runId}|${probeId}" data-tip="Starts four agents on your triage model">${ico("spark")}Triage</button></div><div id="triage-live"></div>` : ""}
    <h3 style="font-size:13px;margin:18px 0 8px">Evidence</h3><pre class="block">${esc(JSON.stringify({ evidence: r.evidence, telemetry: tel }, null, 2))}</pre>`);
}
function startTriage(runId, probeId) {
  if (STATIC) return localOnly("Triage with the agent", "Triage runs four OpenMinion agents on your model and stops for your approval before it writes a report, so it runs locally.",
    [...SETUP, ["Triage this failure", `gauntlet triage --run ${runId} --probe ${probeId}`]]);
  const box = $("#triage-live");
  $("#triage-btn").disabled = true;
  box.innerHTML = `<ol class="steps" id="steps"></ol>`;
  const names = { investigate: "Investigator agent", classify: "Typed verdict", review: "Reviewer subagent", approve: "Human approval", done: "Done", error: "Error" };
  let n = 0;
  const add = (step, text) => {
    n += 1;
    $$("#steps li.cur").forEach((li) => li.classList.remove("cur"));
    $("#steps").insertAdjacentHTML("beforeend", `<li class="cur ${step === "error" ? "err" : ""}"><span class="n">${n}</span><div><strong>${esc(names[step] || step)}</strong><div class="txt muted small">${esc(text)}</div></div></li>`);
  };
  add("investigate", "Starting triage…");
  api("/api/triage", { method: "POST", body: JSON.stringify({ run_id: runId, probe_id: probeId }) }).then(({ job_id }) => {
    const source = new EventSource(`/api/triage/${job_id}/events`);
    source.onmessage = (msg) => {
      const ev = JSON.parse(msg.data);
      if (ev.event === "step") add(ev.step, ev.text);
      if (ev.event === "approval") {
        box.insertAdjacentHTML("beforeend", `<div class="approve-box" id="approve-box"><strong>The publisher agent wants to run save_bug_draft</strong>
          <div class="small" style="margin:4px 0 12px;color:#5b5670">Writes reports/drafts/…md titled “${esc(ev.title)}”. Nothing is posted to GitHub.</div>
          <button class="btn primary sm" data-act="approve" data-arg="${job_id}|1">Allow once</button> <button class="btn sm" data-act="approve" data-arg="${job_id}|0">Deny</button></div>`);
      }
      if (ev.event === "finished") {
        source.close();
        $$("#steps li.cur").forEach((li) => li.classList.remove("cur"));
        if (ev.error) add("error", ev.error);
        else { toast("Finding stored"); box.insertAdjacentHTML("beforeend", `<a class="btn" href="#/findings">Open findings ${ico("arrow")}</a>`); state.summary = null; refresh(); }
      }
    };
  }).catch((err) => add("error", err.message));
}
function showFinding(id) {
  const f = state.summary.findings.find((x) => x.id === Number(id));
  if (!f) return;
  state.drawerRun = null;
  const steps = [["Investigator", true], ["Classifier", true], ["Reviewer", !!f.review], ["Approval", f.approval && f.approval !== "none"], ["Draft", f.approval === "approved"]];
  openDrawer(f.title || f.probe_id, `${chip(f.classification)} ${f.approval === "approved" ? chip("approved", "draft saved") : f.approval ? chip(f.approval) : ""}`, `
    <div class="mini-pipe mb">${steps.map(([t, ok], i) => `<div class="${ok ? "ok" : ""}"><span>${i + 1}</span>${t}</div>`).join("")}</div>
    <dl class="kv"><dt>Probe</dt><dd><a class="mono plink" data-probe="${esc(f.probe_id)}">${esc(f.probe_id)}</a></dd><dt>Run</dt><dd><a class="mono plink" data-run="${esc(f.run_id)}">${esc(f.run_id)}</a></dd>
    <dt>Duplicate of</dt><dd>${f.duplicate_of ? issueLinks([f.duplicate_of]) : "–"}</dd><dt>Triaged on</dt><dd>${esc(f.triage_target)} · <span class="mono">${esc(f.triage_model)}</span></dd>
    <dt>Reviewer</dt><dd>${esc(f.review || "–")}</dd><dt>Draft</dt><dd>${f.draft_path ? `<span class="mono">${esc(f.draft_path)}</span>` : esc(f.approval || "–")}</dd></dl>
    <div class="card" style="padding:18px"><div class="card-head" style="margin-bottom:4px"><h3>Draft report</h3><span class="spacer"></span><button class="btn sm" data-copy="${esc(f.report_md || "")}" data-tip="Copy the markdown">${ico("copy")}Copy</button></div><div class="md">${md(f.report_md)}</div></div>`);
}
function showProbe(id) {
  const s = state.summary, p = probeById(id);
  if (!p) return;
  state.drawerRun = null;
  const ran = s.targets.filter((t) => t.latest);
  const rows = ran.map((t) => ({ t, r: t.latest.results.find((x) => x.probe_id === id) })).filter((x) => x.r);
  const c = { pass: 0, fail: 0, error: 0, skip: 0 };
  rows.forEach(({ r }) => (c[r.status] = (c[r.status] || 0) + 1));
  openDrawer(p.title, `<span class="chip label">${esc(p.block)}</span> ${p.needs_model ? "" : '<span class="chip skip nodot">offline</span>'}`, `
    <div class="run-head">${donut(c, 130, "targets pass")}<dl class="kv" style="flex:1"><dt>Probe</dt><dd class="mono">${esc(p.id)}</dd><dt>Passes when</dt><dd>${esc(p.expect)}</dd><dt>Issues</dt><dd>${issueLinks(p.related_issues) || "–"}</dd></dl></div>
    <h3 style="font-size:13px;margin:6px 0 10px">On each target</h3>
    <div class="feed">${rows.map(({ t, r }) => `<div class="feed-item" data-result="${t.latest.run_id}|${id}"><span class="feed-ico" style="background:${tcolor(t.id)}22;color:${tcolor(t.id)}">${esc(t.label[0])}</span><div style="flex:1;min-width:0"><div class="ft">${esc(t.label)}</div><div class="fs truncate">${esc(r.detail || "")}</div></div><span class="mono small muted">${fmtMs(r.latency_ms)}</span>${chip(r.status)}</div>`).join("") || '<div class="empty-col">No results yet.</div>'}</div>`);
}
function showBlock(targetId, block) {
  const s = state.summary, t = targetById(targetId);
  if (!t?.latest) return;
  const ids = new Set(s.probes.filter((p) => p.block === block).map((p) => p.id));
  const rs = t.latest.results.filter((r) => ids.has(r.probe_id));
  const c = t.latest.blocks[block] || {};
  openDrawer(`${block} on ${t.label}`, `<span class="chip label">${esc(t.model)}</span>`, `
    <div class="run-head">${donut(c, 130)}<div style="flex:1"><p class="muted" style="margin-top:0">${rs.length} probes in this building block. Open one for its evidence.</p>${stackBar(c)}</div></div>
    <div class="feed">${rs.map((r) => `<div class="feed-item" data-result="${t.latest.run_id}|${r.probe_id}"><div style="flex:1;min-width:0"><div class="ft">${esc(r.title)}</div><div class="fs mono">${esc(r.probe_id)} · ${fmtMs(r.latency_ms)}</div></div>${chip(r.status)}</div>`).join("")}</div>`);
}
async function showIssue(number) {
  drawerLoading(`#${number}`);
  const issues = await cached("/api/issues");
  const i = issues.find((x) => x.number === Number(number));
  if (!i) return openDrawer(`#${number}`, "", `<div class="empty-col">Not in the local index.</div><a class="btn" href="${ISSUE_URL}${number}" target="_blank" rel="noopener">Open on GitHub ${ico("ext")}</a>`);
  const s = state.summary;
  const probes = s.probes.filter((p) => (p.related_issues || []).map(Number).includes(i.number));
  const finds = s.findings.filter((f) => Number(f.duplicate_of) === i.number);
  openDrawer(i.title, `${chip(i.state)} <span class="mono" style="color:var(--sky)">#${i.number}</span>`, `
    <div class="label-row mb">${i.labels.map((l) => `<span class="chip label">${esc(l)}</span>`).join("") || '<span class="muted small">No labels</span>'}</div>
    <p class="muted">${esc(i.excerpt)}${i.excerpt.length >= 220 ? "…" : ""}</p>
    <a class="btn light mb" href="${esc(i.url || ISSUE_URL + i.number)}" target="_blank" rel="noopener">Read on GitHub ${ico("ext")}</a>
    <h3 style="font-size:13px;margin:16px 0 10px">Probes that check it</h3>
    <div class="feed mb">${probes.map((p) => `<div class="feed-item" data-probe="${esc(p.id)}"><span class="feed-ico ico-l">${ico("check")}</span><div><div class="ft">${esc(p.title)}</div><div class="fs mono">${esc(p.id)}</div></div></div>`).join("") || '<div class="empty-col">No probe covers this issue yet.</div>'}</div>
    <h3 style="font-size:13px;margin:16px 0 10px">Findings matched to it</h3>
    <div class="feed">${finds.map((f) => `<div class="feed-item" data-finding="${f.id}"><span class="feed-ico ico-s">${ico("link")}</span><div><div class="ft">${esc(f.title || f.probe_id)}</div><div class="fs">${esc(f.triage_target)}</div></div></div>`).join("") || '<div class="empty-col">None.</div>'}</div>`);
}

// ------------------------------------------------------------ palette
let pal = { items: [], sel: 0 };
async function openPalette() {
  const p = $("#palette");
  p.classList.add("open");
  p.setAttribute("aria-hidden", "false");
  const input = $("#pal-input");
  input.value = "";
  setTimeout(() => input.focus(), 30);
  renderPal("");
  if (!state.cache["/api/issues"]) { try { await cached("/api/issues"); renderPal(input.value); } catch (_) {} }
}
function closePalette() { $("#palette").classList.remove("open"); $("#palette").setAttribute("aria-hidden", "true"); }
function renderPal(q) {
  const s = state.summary;
  if (!s) return;
  q = q.trim().toLowerCase();
  const m = (t) => !q || t.toLowerCase().includes(q);
  const groups = [
    ["Pages", Object.entries(PAGES).filter(([k, v]) => m(v.title)).map(([k, v], i) => ({ icon: String(Object.keys(PAGES).indexOf(k) + 1), title: v.title, sub: `#/${k}`, go: () => (location.hash = `#/${k}`) }))],
    ["Probes", s.probes.filter((p) => m(`${p.id} ${p.title}`)).slice(0, 6).map((p) => ({ icon: "✓", title: p.title, sub: p.id, go: () => showProbe(p.id) }))],
    ["Runs", s.runs.filter((r) => m(`${r.target} ${r.model} ${r.id}`)).slice(0, 5).map((r) => ({ icon: "▶", title: `${r.target} · ${r.model}`, sub: `${r.id} · ${ago(r.started_at)}`, go: () => showRun(r.id) }))],
    ["Findings", s.findings.filter((f) => m(`${f.title} ${f.probe_id} ${f.classification}`)).slice(0, 5).map((f) => ({ icon: "!", title: f.title || f.probe_id, sub: f.classification, go: () => showFinding(f.id) }))],
    ["Known issues", (state.cache["/api/issues"] || []).filter((i) => q && m(`#${i.number} ${i.number} ${i.title}`)).slice(0, 6).map((i) => ({ icon: "#", title: i.title, sub: `#${i.number} · ${i.state}`, go: () => showIssue(i.number) }))],
  ].filter(([, items]) => items.length);
  pal.items = groups.flatMap(([, items]) => items);
  pal.sel = 0;
  let k = 0;
  $("#pal-list").innerHTML = groups.map(([g, items]) => `<div class="pal-group">${g}</div>${items.map((it) => `<div class="pal-item ${k === 0 ? "sel" : ""}" data-pal="${k++}"><span class="pi">${esc(it.icon)}</span><div class="pt"><div>${esc(it.title)}</div><div>${esc(it.sub)}</div></div></div>`).join("")}`).join("")
    || `<div class="pal-empty">Nothing matches “${esc(q)}”.</div>`;
}
function palMove(d) {
  if (!pal.items.length) return;
  pal.sel = (pal.sel + d + pal.items.length) % pal.items.length;
  $$(".pal-item").forEach((el) => el.classList.toggle("sel", Number(el.dataset.pal) === pal.sel));
  $(`.pal-item[data-pal="${pal.sel}"]`)?.scrollIntoView({ block: "nearest" });
}
function palGo(i) { const it = pal.items[i]; if (!it) return; closePalette(); it.go(); }

// ------------------------------------------------------------ tooltips
const tip = $("#tip");
let tipEl = null, tipT = null;
function showTip(el) {
  const text = el.dataset.tip;
  if (!text || !document.body.contains(el)) return;
  tip.innerHTML = esc(text).replace(/\n/g, "<br>");
  tip.classList.add("show");
  const r = el.getBoundingClientRect(), tr = tip.getBoundingClientRect(), pos = el.dataset.tipPos || "top";
  let x = r.left + r.width / 2 - tr.width / 2, y = r.top - tr.height - 8;
  if (pos === "right") { x = r.right + 10; y = r.top + r.height / 2 - tr.height / 2; }
  if (pos === "bottom" || (pos === "top" && y < 6)) y = r.bottom + 8;
  x = Math.max(8, Math.min(window.innerWidth - tr.width - 8, x));
  tip.style.left = `${x}px`;
  tip.style.top = `${y}px`;
}
function hideTip() { clearTimeout(tipT); tipEl = null; tip.classList.remove("show"); }
document.addEventListener("mouseover", (e) => {
  const el = e.target.closest?.("[data-tip]");
  if (el === tipEl) return;
  clearTimeout(tipT);
  tipEl = el;
  if (!el) return tip.classList.remove("show");
  tipT = setTimeout(() => showTip(el), tip.classList.contains("show") ? 0 : 160);
});
window.addEventListener("scroll", hideTip, { passive: true, capture: true });
document.addEventListener("mousedown", hideTip);

// chart hover
document.addEventListener("mousemove", (e) => {
  const plot = e.target.closest?.(".lc-plot");
  $$(".lc-plot.hover").forEach((p) => { if (p !== plot) { p.classList.remove("hover"); $(".chart-tip", p).classList.remove("show"); $$(".lc-dot.on", p).forEach((d) => d.classList.remove("on")); } });
  if (!plot) return;
  const pts = CHARTS[plot.dataset.lc];
  if (!pts?.length) return;
  const r = plot.getBoundingClientRect(), mx = ((e.clientX - r.left) / r.width) * 100, my = ((e.clientY - r.top) / r.height) * 100;
  let best = 0, bd = Infinity;
  pts.forEach((p, i) => { const d = Math.abs(p.x - mx) * 3 + Math.abs(p.y - my) * (r.height / r.width); if (d < bd) { bd = d; best = i; } });
  const p = pts[best];
  plot.classList.add("hover");
  plot.dataset.sel = best;
  $$(".lc-dot", plot).forEach((d) => d.classList.toggle("on", Number(d.dataset.i) === best));
  const v = $(".lc-vline", plot);
  v.style.left = `${p.x}%`;
  const t = $(".chart-tip", plot);
  t.innerHTML = p.tip;
  t.classList.add("show");
  const tw = t.offsetWidth, th = t.offsetHeight, px = (p.x / 100) * r.width, py = (p.y / 100) * r.height;
  t.style.left = `${Math.max(0, Math.min(r.width - tw, px + (px > r.width / 2 ? -tw - 14 : 14)))}px`;
  t.style.top = `${Math.max(-10, Math.min(r.height - th, py - th / 2))}px`;
});

// ------------------------------------------------------------ events
async function copyText(text, el) {
  try { await navigator.clipboard.writeText(text); toast("Copied"); const b = el?.querySelector?.("b"); if (b) b.textContent = "Copied"; } catch (_) { toast("Copy failed"); }
}
async function runSuite(target) {
  if (STATIC) return localOnly("Run the suite", "Runs call your model provider with your key, so they happen on your machine. The dashboard there is this one, with live progress.",
    [...SETUP, ["Run every probe", `gauntlet run --target ${target || "groq"}`], ["Open this dashboard locally", "gauntlet serve"]]);
  if (!target) return toast("Add a key to .env first");
  const btn = $("#run-btn");
  btn.disabled = true;
  try {
    const { run_id } = await api("/api/runs", { method: "POST", body: JSON.stringify({ target }) });
    toast(`Started ${target}`);
    state.cache = {};
    refresh();
    await showRun(run_id);
  } catch (err) { toast(err.message); } finally { btn.disabled = false; }
}
document.addEventListener("click", async (e) => {
  if (e.target.closest("a.issue-link, a[target=_blank]")) return;
  const el = e.target.closest("[data-copy],[data-act],[data-seg],[data-ptab],[data-label],[data-pal],[data-toc],[data-day],[data-result],[data-run],[data-finding],[data-probe],[data-heat],[data-issue],.lc-plot");
  if (!el) {
    if ($("#sidebar").classList.contains("open") && !e.target.closest("#sidebar, #menu")) $("#sidebar").classList.remove("open");
    return;
  }
  const d = el.dataset;
  if (d.copy != null) return copyText(d.copy, el);
  if (d.act) {
    e.preventDefault();
    const arg = d.arg || "";
    if (d.act === "retry") return route();
    if (d.act === "run-now") return runSuite($("#run-target").value);
    if (d.act === "run-target") { $("#run-target").value = arg; return runSuite(arg); }
    if (d.act === "triage") { const [r, p] = arg.split("|"); return startTriage(r, p); }
    if (d.act === "stop") { await api(`/api/runs/${arg}/stop`, { method: "POST" }); return toast("Stopping after this probe"); }
    if (d.act === "approve") { const [job, allow] = arg.split("|"); await api(`/api/triage/${job}/approval`, { method: "POST", body: JSON.stringify({ allow: allow === "1" }) }); $("#approve-box")?.remove(); return toast(allow === "1" ? "Allowed once" : "Denied"); }
    if (d.act === "cal") { state.calOffset += Number(arg); const c = $("#cal-card"); if (c) c.outerHTML = calendarCard(); return; }
    if (d.act === "swap") { const a = $('[data-compare="a"]').value, b = $('[data-compare="b"]').value; location.hash = `#/compare?a=${b}&b=${a}`; return; }
    if (d.act === "more-issues") { state.issueLimit += 40; $("#issue-list").innerHTML = issueList(); return; }
    if (d.act === "copy-report") return copyText(await cached("/api/report.md"));
    return;
  }
  if (d.seg) {
    state[d.seg] = d.val;
    const group = el.closest(".seg");
    $$("button", group).forEach((b) => b.classList.toggle("on", b === el));
    placeSegs(group.parentElement);
    if (d.seg === "runStatus") $("#runs-table").innerHTML = runsTable();
    if (d.seg === "probeFailing") $("#probe-matrix").innerHTML = probeMatrix();
    if (d.seg === "issueState") { state.issueLimit = 40; $("#issue-list").innerHTML = issueList(); }
    if (d.seg === "diffOnly") route();
    return;
  }
  if (d.ptab != null) { state.probeBlock = d.ptab; $$(".ptab").forEach((b) => b.classList.toggle("on", b === el)); $("#probe-matrix").innerHTML = probeMatrix(); return; }
  if (d.label != null) { state.issueLabel = state.issueLabel === d.label ? null : d.label; $$(".lbtn").forEach((b) => b.classList.toggle("on", b.dataset.label === state.issueLabel)); state.issueLimit = 40; $("#issue-list").innerHTML = issueList(); return; }
  if (d.pal != null) return palGo(Number(d.pal));
  if (d.toc != null) { const h = $$(".md h2")[Number(d.toc)]; if (h) window.scrollTo({ top: h.getBoundingClientRect().top + scrollY - 90, behavior: "smooth" }); return; }
  if (d.day) { location.hash = `#/runs?day=${d.day}`; return; }
  if (el.classList.contains("lc-plot")) { const p = CHARTS[d.lc]?.[Number(d.sel)]; if (p?.act?.run) showRun(p.act.run); return; }
  e.preventDefault();
  if (d.result) { const [r, p] = d.result.split("|"); return showResult(r, p); }
  if (d.run) return showRun(d.run);
  if (d.finding) return showFinding(d.finding);
  if (d.probe) return showProbe(d.probe);
  if (d.heat) { const [t, b] = d.heat.split("|"); return showBlock(t, b); }
  if (d.issue) return showIssue(d.issue);
});
document.addEventListener("change", (e) => {
  const el = e.target;
  if (el.id === "focus-select") { state.focus = el.value; route(); }
  if (el.dataset.compare) location.hash = `#/compare?a=${$('[data-compare="a"]').value}&b=${$('[data-compare="b"]').value}`;
  if (el.id === "runs-t") { state.runTarget = el.value; $("#runs-table").innerHTML = runsTable(); }
});
let inputT;
document.addEventListener("input", (e) => {
  const el = e.target;
  if (el.id === "pal-input") return renderPal(el.value);
  clearTimeout(inputT);
  inputT = setTimeout(() => {
    if (el.id === "runs-q") { state.runQuery = el.value; $("#runs-table").innerHTML = runsTable(); }
    if (el.id === "probe-q") { state.probeQuery = el.value; $("#probe-matrix").innerHTML = probeMatrix(); }
    if (el.id === "issue-q") { state.issueQuery = el.value; state.issueLimit = 40; $("#issue-list").innerHTML = issueList(); }
  }, 120);
});
document.addEventListener("keydown", (e) => {
  const typing = /INPUT|TEXTAREA|SELECT/.test(e.target.tagName);
  const palOpen = $("#palette").classList.contains("open");
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); return palOpen ? closePalette() : openPalette(); }
  if (palOpen) {
    if (e.key === "Escape") return closePalette();
    if (e.key === "ArrowDown") { e.preventDefault(); return palMove(1); }
    if (e.key === "ArrowUp") { e.preventDefault(); return palMove(-1); }
    if (e.key === "Enter") { e.preventDefault(); return palGo(pal.sel); }
    return;
  }
  if (e.key === "Escape") { closeDrawer(); $("#sidebar").classList.remove("open"); return; }
  if (typing || e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.key === "/") { e.preventDefault(); return openPalette(); }
  const link = $(`#nav a[data-key="${e.key}"]`);
  if (link) location.hash = link.getAttribute("href");
});
$("#palette").addEventListener("click", (e) => { if (e.target.id === "palette") closePalette(); });
$("#open-palette").addEventListener("click", openPalette);
$("#run-btn").addEventListener("click", () => runSuite($("#run-target").value));
$("#refresh-btn").addEventListener("click", () => reload());
$("#side-run").addEventListener("click", () => localOnly("Run Gauntlet on your machine", "Runs and triage call your model provider with your own key. Three commands get you this dashboard locally with live runs.",
  [...SETUP, ["Run every probe", "gauntlet run --target groq"], ["Open the dashboard", "gauntlet serve"]]));
$("#drawer-close").addEventListener("click", closeDrawer);
$("#scrim").addEventListener("click", closeDrawer);
$("#menu").addEventListener("click", () => $("#sidebar").classList.toggle("open"));
window.addEventListener("resize", () => { moveNavInd(); placeSegs(); });
window.addEventListener("hashchange", route);
route();
