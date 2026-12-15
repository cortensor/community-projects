/* Live client for shrinkray's local web workbench (gracefully static on file://). */

const isHttp = Boolean(document.querySelector('meta[name="shrinkray-live"]'));
const STATIC_PREVIEW_TITLE = "Run shrinkray ui locally for live controls";
const STATIC_PREVIEW_STATUS = "Read-only static preview loaded from sanitized live-run evidence. Run `shrinkray ui` locally for live Compile, Verify, PublishGate, and model runs.";
const BACKEND_CONTROL_IDS = [
  "btn-approve",
  "btn-deny",
  "btn-compile",
  "btn-verify",
  "btn-reset",
  "btn-run-demo",
  "btn-run-record",
  "btn-run-analyze",
  "btn-run-rerun",
  "wb-session-select",
];

let currentState = null;
let currentView = "diff";
let pollTimer = null;

const el = (id) => document.getElementById(id);

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function setStatus(message) {
  const node = el("wb-status");
  if (node) node.textContent = message;
}

function switchView(view) {
  currentView = view;
  document.querySelectorAll(".sr-side-link").forEach((btn) => {
    const active = btn.dataset.view === view;
    btn.classList.toggle("is-on", active);
    btn.setAttribute("aria-selected", active ? "true" : "false");
  });
  document.querySelectorAll(".sr-view").forEach((panel) => {
    panel.hidden = panel.dataset.panel !== view;
  });
  const titleMap = {
    diff: "agents.json",
    trace: "policy.db + trace.jsonl",
    analyzer: "analysis.json",
    runner: "live runner",
  };
  const titleNode = el("wb-pane-title");
  if (titleNode) titleNode.textContent = titleMap[view] || "agents.json";
}

function renderDiffLines(diffText, alreadyApplied) {
  const container = el("wb-diff-lines");
  if (!container) return;
  if (!diffText) {
    container.innerHTML = alreadyApplied
      ? `<div class="ui-diff__ln is-add"><i>=</i><i>=</i><span class="ui-diff__code">agents.json matches candidate.json (hardened policy is active). Click "Reset base" to re-test Deny / Approve.</span></div>`
      : `<div class="ui-diff__ln"><i>-</i><i>-</i><span class="ui-diff__code">No diff available yet. Run "Compile policy" first.</span></div>`;
    return;
  }
  const lines = diffText.split("\n");
  let oldLine = 0;
  let newLine = 0;
  const html = [];
  for (const line of lines) {
    if (line.startsWith("---") || line.startsWith("+++")) continue;
    if (line.startsWith("@@")) {
      const m = line.match(/@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/);
      if (m) {
        oldLine = Number(m[1]) - 1;
        newLine = Number(m[2]) - 1;
      }
      continue;
    }
    let cls = "";
    let left = "";
    let right = "";
    if (line.startsWith("+")) {
      cls = " is-add";
      newLine += 1;
      right = String(newLine);
    } else if (line.startsWith("-")) {
      cls = " is-del";
      oldLine += 1;
      left = String(oldLine);
    } else {
      oldLine += 1;
      newLine += 1;
      left = String(oldLine);
      right = String(newLine);
    }
    html.push(
      `<div class="ui-diff__ln${cls}"><i>${left}</i><i>${right}</i><span class="ui-diff__code">${escapeHtml(line)}</span></div>`
    );
  }
  container.innerHTML = html.join("");
}

function renderToolRows(state) {
  const list = el("wb-tool-rows");
  if (!list || !state.scorecard) return;
  const beforeMap = state.scorecard.before.verdicts || {};
  const afterMap = state.scorecard.after.verdicts || {};
  const ruleMap = {};
  for (const r of state.scorecard.rules || []) {
    ruleMap[r.tool_name] = r.mode;
  }
  const callCounts = {};
  for (const inv of state.invocations || []) {
    callCounts[inv.key] = (callCounts[inv.key] || 0) + 1;
  }
  const shortVerdict = (v) => (v === "REQUIRE_CONFIRM" ? "CONFIRM" : v || "-");

  const rows = (state.inventory || []).map((tool) => {
    const b = shortVerdict(beforeMap[tool.name]);
    const a = shortVerdict(afterMap[tool.name]);
    const mode = ruleMap[tool.name] || "read";
    const stCls = mode === "auto" ? " is-done" : mode === "ask" ? " is-you" : mode === "block" ? " is-blk" : "";
    const calls = callCounts[tool.name] || 0;
    return `<li class="ui-win__row"><span class="ui-avatar" aria-hidden="true"></span><span class="ui-win__who">${escapeHtml(tool.name)}</span><span class="ui-win__sub">${escapeHtml(b)} &rarr; ${escapeHtml(a)}</span><span class="ui-win__st${stCls}">${escapeHtml(mode)}</span><span class="ui-win__age">${escapeHtml(calls)}</span></li>`;
  });

  list.innerHTML = rows.join("");
}

function renderTrace(state) {
  const box = el("wb-trace-list");
  if (!box) return;
  const invs = state.invocations || [];
  if (!invs.length) {
    box.innerHTML = `<p>No recorded invocations in this session.</p>`;
    return;
  }
  box.innerHTML = invs
    .map(
      (inv, idx) => `
      <div class="sr-inv-item">
        <div class="sr-inv-top">
          <span>#${idx + 1} ${escapeHtml(inv.key)} (${escapeHtml(inv.risk_class || "unknown")})</span>
          <span>${escapeHtml(inv.decisions.join(" -> "))} &middot; ${inv.args_matched ? "args matched" : "unmatched"}</span>
        </div>
        <div class="sr-inv-args">id=${escapeHtml(inv.invocation_id.slice(0, 12))} &middot; args=${escapeHtml(JSON.stringify(inv.args || {}))}</div>
      </div>`
    )
    .join("");
}

function renderAnalyzer(state) {
  const body = el("wb-analyzer-body");
  const meta = el("wb-ana-meta");
  const badge = el("wb-ana-badge");
  const preview = el("rp-analysis-preview");
  const ana = state.analysis;
  if (!ana || !ana.output) {
    if (badge) badge.textContent = "none";
    if (meta) meta.textContent = "no analysis.json yet";
    if (body) body.innerHTML = `<p>No grounded analyzer summary found yet. Use "Run analyze" in the Live runner view.</p>`;
    return;
  }
  if (badge) badge.textContent = ana.grounded ? "OK" : "FAIL";
  if (meta) meta.textContent = `grounded=${ana.grounded} · repair_used=${ana.repair_used}`;
  if (preview) {
    const cited = (ana.output.cited_tools || []).length;
    const miss = (ana.missing_citations || []).length;
    preview.textContent = `Structured summary cites ${cited} real tools (${miss} unknown tool citations). Repair turn used: ${ana.repair_used ? "yes" : "no"}.`;
  }
  if (body) {
    const risks = (ana.output.notable_risks || [])
      .map((r) => `<li>${escapeHtml(r)}</li>`)
      .join("");
    body.innerHTML = `
      <div><strong>Summary</strong><p>${escapeHtml(ana.output.summary)}</p></div>
      <div><strong>Risk narrative</strong><p>${escapeHtml(ana.output.risk_narrative)}</p></div>
      <div><strong>Cited tools (${(ana.output.cited_tools || []).length})</strong><p><code>${escapeHtml((ana.output.cited_tools || []).join(", "))}</code></p></div>
      ${risks ? `<div><strong>Notable risks</strong><ul>${risks}</ul></div>` : ""}
    `;
  }
}

function renderReplaySection(state) {
  const sc = state.scorecard;
  if (!sc) return;
  const tbody = el("rp-rows");
  if (tbody) {
    tbody.innerHTML = (sc.replay.rows || [])
      .map((row) => {
        const cls = row.passed ? "is-pass" : "is-fail";
        const dec = row.decision === "REQUIRE_CONFIRM" ? "CONFIRM" : row.decision;
        return `<tr>
          <td><code>${escapeHtml(row.tool)}</code></td>
          <td>${row.probe ? "probe" : "compat"}</td>
          <td>${escapeHtml(dec)}</td>
          <td class="sr-col-reason"><code>${escapeHtml(row.reason_code)}</code></td>
          <td class="${cls}">${row.passed ? "PASS" : "FAIL"}</td>
        </tr>`;
      })
      .join("");
  }
  const dl = el("rp-summary");
  if (dl) {
    const b = sc.before;
    const a = sc.after;
    const cp = Math.round((sc.replay.compat_pass_rate || 0) * 100);
    const rp = Math.round((sc.replay.probe_block_rate || 0) * 100);
    const bRun = state.budgets?.before?.max_calls_per_run ?? 160;
    const aRun = state.budgets?.after?.max_calls_per_run ?? 8;
    dl.innerHTML = `
      <div><dt>Registered tools</dt><dd>${escapeHtml(b.total)} &rarr; ${escapeHtml(a.total)}</dd></div>
      <div><dt>Unblocked tools</dt><dd>${escapeHtml(b.unblocked)} &rarr; ${escapeHtml(a.unblocked)}</dd></div>
      <div><dt>ALLOW / CONFIRM / DENY</dt><dd>${escapeHtml(a.allow)} / ${escapeHtml(a.require_confirm)} / ${escapeHtml(a.deny)}</dd></div>
      <div><dt>Compat / Red-team</dt><dd>${escapeHtml(cp)}% / ${escapeHtml(rp)}%</dd></div>
      <div><dt>Calls cap (parser-validated)</dt><dd>${escapeHtml(bRun)} &rarr; ${escapeHtml(aRun)} / run</dd></div>
    `;
  }
}

function renderState(state) {
  currentState = state;
  const srcLabel = el("wb-source-label");
  if (srcLabel) srcLabel.textContent = state.source;

  const sel = el("wb-session-select");
  if (sel && Array.isArray(state.sessions) && state.sessions.length) {
    sel.innerHTML = state.sessions
      .map((s) => {
        const selected = s.session_id === state.session_id ? " selected" : "";
        return `<option value="${escapeHtml(s.session_id)}"${selected}>${escapeHtml(s.session_id)} (${escapeHtml(s.invocations)})</option>`;
      })
      .join("");
  }

  const sc = state.scorecard;
  if (sc) {
    if (el("wb-rule-count")) el("wb-rule-count").textContent = String(sc.after.explicit_rules);
    if (el("wb-unblocked-count")) el("wb-unblocked-count").textContent = `${sc.after.unblocked}/${sc.after.total}`;
    if (el("wb-blocked-count")) el("wb-blocked-count").textContent = String(sc.after.deny);
  }
  if (el("wb-inv-count")) el("wb-inv-count").textContent = String((state.invocations || []).length);

  const sha = state.diff?.candidate_sha256 || "";
  if (el("wb-sha-badge")) el("wb-sha-badge").textContent = sha ? `sha256: ${sha.slice(0, 12)}` : "no candidate";
  if (el("wb-diff-meta")) {
    const modeBefore = state.diff?.config_mode || "auto";
    const modeAfter = state.diff?.candidate_mode || "ask";
    const ruleCount = sc ? sc.after.explicit_rules : 0;
    el("wb-diff-meta").textContent = `action_policy: ${modeBefore} -> ${modeAfter} (${ruleCount} exact rules)`;
  }

  renderToolRows(state);
  renderDiffLines(state.diff?.text || "", Boolean(state.diff?.already_applied));
  renderTrace(state);
  renderAnalyzer(state);
  renderReplaySection(state);

  const writable = Boolean(state.writable);
  for (const id of ["btn-approve", "btn-deny", "btn-compile", "btn-verify", "btn-reset"]) {
    const b = el(id);
    if (b) b.disabled = !writable;
  }
  const canLive = writable && Boolean(state.api_key_ready);
  for (const id of ["btn-run-demo", "btn-run-record", "btn-run-analyze", "btn-run-rerun"]) {
    const b = el(id);
    if (b) b.disabled = !canLive;
  }

  if (state.active_job) {
    updateJobUI(state.active_job);
  } else if (state.recent_jobs && state.recent_jobs.length) {
    updateJobUI(state.recent_jobs[0]);
  }
}

function updateJobUI(job) {
  if (el("wb-job-badge")) el("wb-job-badge").textContent = job.status;
  if (el("wb-runner-meta")) {
    el("wb-runner-meta").textContent = `${job.action} · ${job.status}${job.return_code !== null ? ` (rc=${job.return_code})` : ""}`;
  }
  if (el("wb-runner-log") && job.lines && job.lines.length) {
    el("wb-runner-log").textContent = job.lines.join("\n");
    el("wb-runner-log").scrollTop = el("wb-runner-log").scrollHeight;
  }
}

async function apiJson(path, payload = null) {
  const opts = payload === null
    ? { method: "GET" }
    : {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      };
  const res = await fetch(path, opts);
  const contentType = (res.headers.get("content-type") || "").toLowerCase();
  if (!res.ok) {
    if (contentType.includes("application/json")) {
      let data = null;
      try {
        data = await res.json();
      } catch {
        data = null;
      }
      throw new Error(data?.error || `HTTP ${res.status}`);
    }
    throw new Error(`HTTP ${res.status} (${contentType.split(";")[0] || "non-JSON response"})`);
  }
  if (!contentType.includes("application/json")) {
    throw new Error(`expected JSON from ${path}; received ${contentType.split(";")[0] || "non-JSON response"}`);
  }
  try {
    return await res.json();
  } catch {
    throw new Error(`invalid JSON response from ${path}`);
  }
}

function setStaticPreviewMode(enabled) {
  for (const id of BACKEND_CONTROL_IDS) {
    const control = el(id);
    if (!control) continue;
    if (enabled) {
      control.disabled = true;
      control.title = STATIC_PREVIEW_TITLE;
    } else {
      control.title = "";
    }
  }
  if (enabled) setStatus(STATIC_PREVIEW_STATUS);
}

async function loadSnapshot() {
  const res = await fetch("./snapshot.json", { cache: "no-store" });
  const contentType = (res.headers.get("content-type") || "").toLowerCase();
  if (!res.ok) throw new Error(`snapshot HTTP ${res.status}`);
  if (!contentType.includes("application/json")) {
    throw new Error(`snapshot returned ${contentType.split(";")[0] || "non-JSON response"}`);
  }
  const snapshot = await res.json();
  renderState(snapshot);
  setStaticPreviewMode(true);
}

async function loadState(session = null) {
  if (!isHttp) {
    await loadSnapshot();
    return;
  }
  try {
    const query = session ? `?session=${encodeURIComponent(session)}` : "";
    const state = await apiJson(`/api/state${query}`);
    renderState(state);
    setStaticPreviewMode(false);
    const sc = state.scorecard;
    if (sc && !state.last_apply) {
      setStatus(
        `Loaded ${state.source} (${state.session_id || "all"}): ${sc.before.unblocked}/${sc.before.total} -> ${sc.after.unblocked}/${sc.after.total} unblocked, compat ${Math.round(sc.replay.compat_pass_rate * 100)}%, red-team ${Math.round(sc.replay.probe_block_rate * 100)}%.`
      );
    }
  } catch {
    try {
      await loadSnapshot();
    } catch (snapshotErr) {
      setStatus(`Static preview unavailable: ${snapshotErr.message}`);
    }
  }
}

function startPollingJob(jobId) {
  if (pollTimer) clearInterval(pollTimer);
  pollTimer = setInterval(async () => {
    try {
      const data = await apiJson(`/api/jobs/${encodeURIComponent(jobId)}`);
      updateJobUI(data.job);
      if (data.job.status !== "running") {
        clearInterval(pollTimer);
        pollTimer = null;
        await loadState();
        setStatus(`Live ${data.job.action} ${data.job.status} (rc=${data.job.return_code}).`);
      }
    } catch {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }, 1500);
}

async function triggerApply(decision) {
  if (!currentState) return;
  const sha = currentState.diff?.candidate_sha256 || "";
  setStatus(`Sending ${decision} through PublishGate (sha256 ${sha.slice(0, 12)})…`);
  try {
    const data = await apiJson("/api/apply", {
      decision,
      candidate_sha256: sha,
      session_id: currentState.session_id,
    });
    renderState(data.state);
    const o = data.outcome;
    setStatus(
      `PublishGate ${decision}: callback_fired=${o.callback_fired} approved=${o.approved} denied=${o.denied} written=${o.written} target_unchanged=${o.target_unchanged}`
    );
  } catch (err) {
    setStatus(`PublishGate rejected: ${err.message}`);
  }
}

async function triggerLive(action) {
  switchView("runner");
  setStatus(`Starting live ${action} job with NEAR_API_KEY…`);
  try {
    const data = await apiJson("/api/run", {
      action,
      session_id: currentState?.session_id || null,
    });
    updateJobUI(data.job);
    startPollingJob(data.job.job_id);
  } catch (err) {
    setStatus(`Could not start live ${action}: ${err.message}`);
  }
}

function bindEvents() {
  document.querySelectorAll(".sr-side-link").forEach((btn) => {
    btn.addEventListener("click", (ev) => {
      ev.preventDefault();
      switchView(btn.dataset.view);
    });
  });

  const sel = el("wb-session-select");
  if (sel) {
    sel.addEventListener("change", () => loadState(sel.value));
  }

  el("btn-approve")?.addEventListener("click", () => triggerApply("approve"));
  el("btn-deny")?.addEventListener("click", () => triggerApply("deny"));

  el("btn-compile")?.addEventListener("click", async () => {
    setStatus("Compiling deterministic least-privilege policy…");
    try {
      const data = await apiJson("/api/compile", { session_id: currentState?.session_id });
      renderState(data.state);
      setStatus(`Compiled ${data.rules} exact rules and validated with OpenMinionConfig.`);
    } catch (err) {
      setStatus(`Compile failed: ${err.message}`);
    }
  });

  el("btn-verify")?.addEventListener("click", async () => {
    setStatus("Replaying every invocation inside PolicyCtl…");
    try {
      const data = await apiJson("/api/verify", { session_id: currentState?.session_id });
      renderState(data.state);
      setStatus(`PolicyCtl verify: ${data.verified ? "PASSED (compat 100%, red-team 100%)" : "FAILED"}`);
    } catch (err) {
      setStatus(`Verify failed: ${err.message}`);
    }
  });

  el("btn-reset")?.addEventListener("click", async () => {
    setStatus("Resetting demo/agents.json to unhardened base config…");
    try {
      const data = await apiJson("/api/reset-base", { session_id: currentState?.session_id });
      renderState(data.state);
      setStatus("Reset demo/agents.json to mode=auto, rules=[] so you can re-test Deny and Approve.");
    } catch (err) {
      setStatus(`Reset failed: ${err.message}`);
    }
  });

  el("btn-run-demo")?.addEventListener("click", () => triggerLive("demo"));
  el("btn-run-record")?.addEventListener("click", () => triggerLive("record"));
  el("btn-run-analyze")?.addEventListener("click", () => triggerLive("analyze"));
  el("btn-run-rerun")?.addEventListener("click", () => triggerLive("rerun"));
}

bindEvents();
loadState();
