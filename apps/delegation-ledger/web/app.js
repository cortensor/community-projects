"use strict";
const $ = (id) => document.getElementById(id);
let routes = [], sampleTask = "", currentRun = null, currentReceipt = null, pollTimer = null;
const sessionId = "desk-" + Math.random().toString(36).slice(2, 10);

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

async function api(path, options) {
  const res = await fetch(path, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || ("Request failed: " + res.status));
  return data;
}

function showError(message) {
  const box = $("error-box");
  box.hidden = !message;
  box.textContent = message || "";
}

async function loadRoutes() {
  const data = await api("/api/routes");
  routes = data.routes; sampleTask = data.sample_task;
  $("route").innerHTML = routes.map((r) =>
    `<option value="${esc(r.id)}" ${r.ready ? "" : "disabled"}>` +
    `${esc(r.label)}: ${esc(r.model)}${r.ready ? "" : " (key not set)"}</option>`).join("");
  updateRouteNote();
}
function updateRouteNote() {
  const route = routes.find((r) => r.id === $("route").value);
  $("route-note").textContent = route ? route.note : "";
}

function renderLog(events) {
  const log = $("run-log");
  if (!events.length) return;
  // Collapse repeated phase labels, keep every tool and decision line.
  const lines = [];
  for (const e of events) {
    const last = lines[lines.length - 1];
    if (e.kind === "phase" && last && last.kind === "phase" && last.detail === e.detail) continue;
    lines.push(e);
  }
  log.innerHTML = lines.map((e) =>
    `<li><span class="t">${e.t.toFixed(1)}s</span> ` +
    `<span class="kind-${esc(e.kind)}">${esc(e.kind)}</span> ${esc(e.detail)}</li>`).join("");
  log.scrollTop = log.scrollHeight;
}

function fillReceipt(draft, receipt) {
  $("receipt-empty").hidden = true;
  $("receipt-body").hidden = false;
  const brief = draft.brief;
  $("r-id").textContent = receipt ? receipt.id : "draft, not filed";
  $("r-task").textContent = draft.task;
  $("r-verdict").textContent = brief.verdict;
  $("r-priority").textContent = brief.priority;
  $("r-route").textContent = draft.route;
  $("r-model").textContent = draft.model;
  $("r-session").textContent = draft.session_id || "not reported";
  $("r-run").textContent = draft.run_id || "not reported";
  const stats = receipt ? receipt.stats : draft.stats;
  const seconds = receipt ? stats.seconds : draft.seconds;
  $("r-time").textContent = seconds ? seconds + "s" : "not reported";
  $("r-calls").textContent = stats && stats.llm_calls != null
    ? `${stats.llm_calls} model, ${draft.tool_log.length} tool on record, ${stats.input_tokens ?? 0} input tokens`
    : "not reported";
  $("r-summary").textContent = brief.summary;
  $("r-steps").innerHTML = brief.next_steps.map((s) => `<li>${esc(s)}</li>`).join("");
  $("r-risks").innerHTML = (brief.risks.length ? brief.risks : ["None recorded."])
    .map((s) => `<li>${esc(s)}</li>`).join("");
  $("r-tools").innerHTML = draft.tool_log.length
    ? draft.tool_log.map((t) =>
        `<li>${esc(t.tool)}(${esc(t.args.join(", "))}) in ${t.seconds}s<br>` +
        `<span class="hint">${esc(t.result_preview)}</span></li>`).join("")
    : "<li>No tool calls recorded.</li>";
  $("r-source").textContent = "Brief source: " + (brief.brief_source || "not recorded") +
    (brief.verdict_source ? ". Verdict: " + brief.verdict_source : "") +
    (brief.priority_source ? ". Priority: " + brief.priority_source : "");
  $("r-raw").textContent = brief.raw_text || "";
  const stamp = $("stamp");
  if (receipt) {
    stamp.textContent = receipt.decision;
    stamp.className = "stamp " + receipt.decision;
    $("r-hashes").hidden = false;
    $("r-proof").textContent = receipt.proof_hash;
    $("r-prev").textContent = receipt.prev_hash;
    $("decision-row").hidden = true;
    $("filed-row").hidden = false;
    $("export-link").href = `/api/receipts/${receipt.id}/export.md`;
    currentReceipt = receipt;
  } else {
    stamp.textContent = "Pending";
    stamp.className = "stamp";
    $("r-hashes").hidden = true;
    $("decision-row").hidden = false;
    $("filed-row").hidden = true;
    currentReceipt = null;
  }
}

async function pollRun(runId) {
  clearTimeout(pollTimer);
  try {
    const state = await api(`/api/runs/${runId}`);
    renderLog(state.events);
    if (state.status === "running") {
      pollTimer = setTimeout(() => pollRun(runId), 1200);
      return;
    }
    $("run").disabled = false;
    $("run").textContent = "Delegate this task";
    if (state.status === "failed") {
      showError(`The run failed (${state.error.kind}): ${state.error.message} ` +
        "Nothing was filed. Check the route, then run it again.");
      return;
    }
    if (state.draft) fillReceipt(state.draft, state.receipt || null);
    loadLedger();
  } catch (err) {
    showError(err.message);
    $("run").disabled = false;
  }
}

async function startRun(body) {
  showError("");
  $("run").disabled = true;
  $("run").textContent = "Agent is working";
  $("run-log").innerHTML = '<li class="log-empty">Starting the run.</li>';
  try {
    const data = await api("/api/runs", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    currentRun = data.run_id;
    pollRun(currentRun);
  } catch (err) {
    showError(err.message);
    $("run").disabled = false;
    $("run").textContent = "Delegate this task";
  }
}

async function decide(decision) {
  if (!currentRun) return;
  $("approve").disabled = $("reject").disabled = true;
  try {
    const receipt = await api(`/api/runs/${currentRun}/decision`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ decision }),
    });
    const state = await api(`/api/runs/${currentRun}`);
    fillReceipt(state.draft, receipt);
    loadLedger();
  } catch (err) {
    showError(err.message);
  } finally {
    $("approve").disabled = $("reject").disabled = false;
  }
}

async function loadLedger() {
  const q = encodeURIComponent($("ledger-search").value.trim());
  const decision = encodeURIComponent($("ledger-filter").value);
  try {
    const data = await api(`/api/ledger?q=${q}&decision=${decision}`);
    const chain = data.chain;
    $("chain-status").textContent = chain.ok
      ? `Chain verified: ${chain.checked} receipt(s), no broken links.`
      : `Chain broken at ${chain.broken_at}: ${chain.reason}`;
    $("chain-status").classList.toggle("broken", !chain.ok);
    $("chain-fact").textContent = chain.ok ? `${chain.checked} filed, verified` : "broken";
    $("ledger-empty").hidden = data.receipts.length > 0;
    $("ledger-body").innerHTML = data.receipts.map((r) => `<tr>
      <td class="mono">${esc(r.id)}${r.replay_of ? `<br><span class="hint">replay of ${esc(r.replay_of)}</span>` : ""}</td>
      <td class="task-cell">${esc(r.task.slice(0, 140))}</td>
      <td>${esc(r.brief.verdict)}<br><span class="hint">${esc(r.brief.priority)}</span></td>
      <td class="decision-${esc(r.decision)}">${esc(r.decision)}</td>
      <td class="mono">${esc(r.model)}</td>
      <td class="mono">${esc(r.proof_hash.slice(0, 16))}...</td>
      <td><button type="button" class="view-button" data-view="${esc(r.id)}">View</button></td>
    </tr>`).join("");
    document.querySelectorAll("[data-view]").forEach((btn) =>
      btn.addEventListener("click", () => viewReceipt(btn.dataset.view)));
  } catch (err) {
    showError(err.message);
  }
}

async function viewReceipt(id) {
  try {
    const r = await api(`/api/receipts/${id}`);
    fillReceipt({ ...r, seconds: r.stats.seconds }, r);
    $("receipt").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (err) { showError(err.message); }
}

$("route").addEventListener("change", updateRouteNote);
$("sample").addEventListener("click", () => {
  $("task").value = sampleTask;
  $("task").dispatchEvent(new Event("input"));
  $("task").focus();
});
$("task").addEventListener("input", () => {
  $("char-count").textContent = `${$("task").value.length} / 4000`;
});
$("run").addEventListener("click", () => startRun({
  task: $("task").value.trim(),
  route: $("route").value,
  typed_output: $("opt-typed").checked,
  subagent_review: $("opt-subagent").checked,
  session_id: $("opt-session").checked ? sessionId : "",
}));
$("approve").addEventListener("click", () => decide("approved"));
$("reject").addEventListener("click", () => decide("rejected"));
$("replay").addEventListener("click", async () => {
  if (!currentReceipt) return;
  showError("");
  $("run").disabled = true;
  $("run").textContent = "Replaying";
  try {
    const data = await api(`/api/receipts/${currentReceipt.id}/replay`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ route: $("route").value }),
    });
    currentRun = data.run_id;
    pollRun(currentRun);
  } catch (err) {
    showError(err.message);
    $("run").disabled = false;
    $("run").textContent = "Delegate this task";
  }
});
let searchTimer = null;
$("ledger-search").addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(loadLedger, 300);
});
$("ledger-filter").addEventListener("change", loadLedger);

loadRoutes().catch((err) => showError(err.message));
loadLedger();

// Deep links: ?run=<id> restores a run in progress or awaiting decision,
// ?receipt=<id> opens a filed receipt. Used for sharing and demo capture.
const params = new URLSearchParams(location.search);
if (params.get("run")) {
  currentRun = params.get("run");
  pollRun(currentRun);
} else if (params.get("receipt")) {
  viewReceipt(params.get("receipt"));
}
