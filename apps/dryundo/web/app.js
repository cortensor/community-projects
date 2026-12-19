const RULE = "never drop a column that still has data";
const FOLLOW_UP = "f07-drop-note-body";

const state = {
  health: null,
  cases: [],
  benchmark: null,
  selected: "f02-drop-email",
  project: null,
  report: null,
  decision: null,
  traces: [],
  busy: false,
  error: "",
};

const main = document.getElementById("main");
const gate = document.getElementById("gate");
const fireBtn = document.getElementById("fireBtn");
const scenarioList = document.getElementById("scenarioList");
const suiteList = document.getElementById("suiteList");
const modeBadge = document.getElementById("modeBadge");

function h(tag, props, kids) {
  const node = document.createElement(tag);
  Object.entries(props || {}).forEach(([key, value]) => {
    if (value == null) return;
    if (key === "class") node.className = value;
    else if (key.startsWith("on") && typeof value === "function") {
      node.addEventListener(key.slice(2).toLowerCase(), value);
    } else node.setAttribute(key, String(value));
  });
  const list = Array.isArray(kids) ? kids : [kids];
  list.forEach((kid) => {
    if (kid == null || kid === false) return;
    node.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  });
  return node;
}

function demoToken() {
  const key = "dryundo-demo";
  let token = sessionStorage.getItem(key);
  if (!token) {
    token = (crypto.randomUUID ? crypto.randomUUID() : String(Date.now())).replace(/-/g, "");
    sessionStorage.setItem(key, token);
  }
  return token;
}

async function api(path, options) {
  const response = await fetch(path, {
    headers: {
      "Content-Type": "application/json",
      "X-DryUndo-Demo": demoToken(),
    },
    ...options,
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(payload.error || response.statusText || "Request failed");
  }
  return payload;
}

function selectedCase() {
  return state.cases.find((item) => item.id === state.selected) || state.cases[0];
}

function badge(text, kind) {
  return h("span", { class: `badge ${kind || text.toLowerCase()}` }, text);
}

function renderScenarios() {
  scenarioList.replaceChildren();
  suiteList.replaceChildren();
  const judge = state.cases.filter((item) => item.group === "judge" && !item.session_followup);
  const suite = state.cases.filter((item) => item.group !== "judge");
  judge.forEach((item) => scenarioList.append(scenarioButton(item)));
  suite.forEach((item) => suiteList.append(scenarioButton(item)));
}

function scenarioButton(item) {
  return h("button", {
    type: "button",
    class: `scenario${item.id === state.selected ? " selected" : ""}`,
    onclick: () => {
      state.selected = item.id;
      state.error = "";
      renderScenarios();
      if (!state.report) render();
    },
  }, [
    h("span", {}, [item.title, h("small", {}, String(item.label || "").replaceAll("_", " "))]),
    badge(item.expected_rollback === "MATCH" ? "MATCH" : item.expected_rollback, item.expected_rollback === "MATCH" ? "match" : "mismatch"),
  ]);
}

function render() {
  fireBtn.disabled = state.busy;
  fireBtn.textContent = state.busy ? "Running on a copy…" : "Fire it for me";
  modeBadge.textContent = modeLabel();
  const current = selectedCase();
  if (!state.report) {
    renderIntro(current);
    gate.hidden = true;
    return;
  }
  renderReport();
  renderGate();
}

function modeLabel() {
  if (!state.health) return "REPLAY";
  if (state.health.mode === "live") return `LIVE · ${state.health.provider || "model"}`;
  return "REPLAY · real SQLite";
}

function mount(nodes) {
  main.replaceChildren(...nodes.filter((node) => node != null && node !== false));
}

function renderIntro(current) {
  const steps = [
    ["1. Copy", "A fresh SQLite backup of the shop database."],
    ["2. Diff", "Rows, dropped columns, and foreign keys on the copy."],
    ["3. Prove", "Up then down on another copy. MATCH or MISMATCH."],
    ["4. Gate", "Approve writes the real file. Deny leaves the bytes alone."],
  ];
  mount([
    h("p", { class: "kicker" }, "Judge path"),
    h("h1", {}, current ? current.title : "Run a migration on a copy"),
    h("p", { class: "lede" }, current ? current.blurb : "Pick a scenario."),
    h("div", { class: "steps" }, steps.map(([title, copy]) => h("div", { class: "step" }, [h("b", {}, title), h("span", {}, copy)]))),
    state.benchmark ? benchCard() : null,
    state.error ? h("p", { class: "error" }, state.error) : null,
  ]);
}

function renderReport() {
  const report = state.report;
  const verdict = report.verdict || {};
  const diff = report.diff || {};
  const rollback = report.rollback || {};
  const blocks = [
    h("p", { class: "kicker" }, report.fixture_id || "Custom SQL"),
    h("div", { class: "banner" }, [
      h("div", {}, [
        h("div", { class: "badges" }, [
          badge(String(verdict.verdict || "unknown").toUpperCase(), verdict.verdict),
          badge(rollback.status || "NO PROOF", rollback.status === "MATCH" ? "match" : "mismatch"),
          badge(state.health && state.health.mode === "live" ? "LIVE MODEL" : "REPLAY AUTHOR", "replay"),
        ]),
        h("p", {}, verdict.summary || ""),
      ]),
    ]),
    state.error ? h("p", { class: "error" }, state.error) : null,
    checksumGrid(report),
    h("section", { class: "card" }, [
      h("h2", {}, "What the copy would change"),
      h("div", { class: "stats" }, [
        stat(diff.rows_losing_data ?? "–", "rows losing data"),
        stat(diff.rows_deleted ?? "–", "rows deleted"),
        stat(diff.rows_changed ?? "–", "rows changed"),
        stat(diff.fk_violations ?? "–", "FK violations"),
      ]),
      sampleTable(diff.samples || []),
    ]),
    h("div", { class: "grid-2" }, [
      h("section", { class: "card" }, [h("h2", {}, "Up migration"), h("pre", { class: "sql" }, report.up_sql || "")]),
      h("section", { class: "card" }, [
        h("h2", {}, "Down migration · replay author"),
        h("pre", { class: "sql" }, report.down_sql || "(none)"),
      ]),
    ]),
    decisionCard(),
    traceCard(),
    h("div", { class: "card" }, [
      h("h2", {}, "Same session"),
      h("p", { class: "lede" }, `Session ${state.project.session_id}. The follow-up migration runs in this project and must cite the rule “${RULE}”.`),
      h("button", { class: "ghost", type: "button", onclick: () => runFixture(FOLLOW_UP, false) }, "Run follow-up migration"),
    ]),
    state.benchmark ? benchCard() : null,
  ];
  mount(blocks);
}

function stat(value, label) {
  return h("div", { class: "stat" }, [h("b", {}, value), h("span", {}, label)]);
}

function checksumGrid(report) {
  const before = report.checksum_before || {};
  const after = report.checksum_after || {};
  const rollback = report.rollback || {};
  const restored = (rollback.checksum_restored || {}).overall;
  return h("div", { class: "grid-2" }, [
    h("section", { class: "card" }, [
      h("h2", {}, "Before the up-migration"),
      h("p", { class: "hash" }, before.overall || "–"),
    ]),
    h("section", { class: "card" }, [
      h("h2", {}, "After the up-migration, on the copy"),
      h("p", { class: "hash" }, after.overall || "up-migration failed"),
    ]),
    h("section", { class: "card" }, [
      h("h2", {}, "Original checksum for the rollback proof"),
      h("p", { class: "hash" }, (rollback.checksum_original || {}).overall || before.overall || "–"),
    ]),
    h("section", { class: "card" }, [
      h("h2", {}, "After up then down, on a fresh copy"),
      h("p", { class: "hash" }, restored || rollback.error || "not restored"),
    ]),
  ]);
}

function sampleTable(samples) {
  if (!samples.length) return h("p", { class: "lede" }, "No sample rows. The copy did not lose or change a stored value.");
  const head = h("tr", {}, ["Kind", "Table", "Key", "Before", "After"].map((label) => h("th", {}, label)));
  const rows = samples.map((sample) => h("tr", {}, [
    h("td", {}, sample.kind || ""),
    h("td", { class: "mono" }, [sample.table, sample.column ? `.${sample.column}` : ""].join("")),
    h("td", { class: "mono" }, JSON.stringify(sample.pk)),
    h("td", { class: "mono" }, formatValue(sample.before)),
    h("td", { class: "mono" }, formatValue(sample.after)),
  ]));
  return h("div", { class: "table-wrap" }, h("table", {}, [h("thead", {}, head), h("tbody", {}, rows)]));
}

function formatValue(value) {
  if (value == null) return "∅";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

function decisionCard() {
  if (!state.decision) return null;
  const same = state.decision.file_unchanged;
  const kind = state.decision.decision === "deny" ? "denied" : state.decision.decision === "approve" ? "applied" : "failed";
  const label = state.decision.decision === "deny" ? "DENIED" : state.decision.decision === "approve" ? "APPLIED" : String(state.decision.decision || "").toUpperCase();
  const receipt = state.decision.receipt || {};
  return h("section", { class: "card" }, [
    h("h2", {}, "Real database"),
    h("div", { class: "badges" }, [badge(label, kind)]),
    h("p", {}, same
      ? "The real database file checksum is unchanged."
      : "The migration was written to the real database file."),
    h("div", { class: "grid-2" }, [
      h("div", {}, [h("p", { class: "kicker" }, "File SHA-256 before"), h("p", { class: "hash" }, state.decision.file_sha256_before || "")]),
      h("div", {}, [h("p", { class: "kicker" }, "File SHA-256 after"), h("p", { class: "hash" }, state.decision.file_sha256_after || "")]),
    ]),
    h("p", { class: "mono" }, `session ${receipt.session_id || ""}`),
    h("p", { class: "mono" }, `run ${receipt.run_id || ""}`),
    h("p", { class: "mono" }, `thread ${receipt.thread_id || ""}`),
    h("p", { class: "lede" }, receipt.openminion_ids
      ? "Those ids came from a real OpenMinion echo turn. Echo does not choose the verdict."
      : "Replay receipt. No model key was used, so these ids are local stand-ins beside the SQLite proof."),
  ]);
}

function traceCard() {
  const events = state.traces || [];
  return h("section", { class: "card" }, [
    h("h2", {}, "Agent trace"),
    events.length
      ? h("div", {}, events.map((event) => h("div", { class: "event" }, [
          h("b", {}, event.kind),
          h("span", { class: "mono" }, JSON.stringify(event.payload)),
        ])))
      : h("p", { class: "lede" }, "No trace events yet."),
  ]);
}

function benchCard() {
  const results = state.benchmark.results || state.benchmark;
  const summary = results.summary || {};
  return h("section", { class: "card" }, [
    h("h2", {}, "Measured on this build"),
    h("div", { class: "bench" }, [
      h("span", {}, ["Verdict accuracy ", h("b", {}, pct(summary.verdict_accuracy))]),
      h("span", {}, ["Checksum proof ", h("b", {}, pct(summary.rollback_detection_rate))]),
      h("span", {}, ["Denial enforcement ", h("b", {}, pct(summary.denial_enforcement))]),
      h("span", {}, ["Median dry-run ", h("b", {}, summary.latency_ms ? `${summary.latency_ms.median} ms` : "–")]),
    ]),
  ]);
}

function pct(value) {
  if (typeof value !== "number") return "–";
  return `${Math.round(value * 1000) / 10}%`;
}

function renderGate() {
  const report = state.report;
  if (!report || !report.dry_run_ok || state.decision) {
    gate.hidden = true;
    gate.replaceChildren();
    return;
  }
  gate.hidden = false;
  gate.replaceChildren(
    h("div", {}, [
      h("p", {}, [h("strong", {}, "Apply this migration to the real database?")]),
      h("p", { class: "lede" }, "OpenMinion's write tool is the gate. Deny leaves the file checksum untouched. Approve writes the up-migration and stores a receipt."),
    ]),
    h("div", { class: "gate-actions" }, [
      h("button", { class: "deny", type: "button", onclick: () => decide("deny") }, "Deny"),
      h("button", { class: "approve", type: "button", onclick: () => decide("approve") }, "Approve"),
    ]),
  );
}

async function runFixture(fixtureId, fresh) {
  if (state.busy) return;
  state.busy = true;
  state.error = "";
  state.selected = fixtureId;
  renderScenarios();
  render();
  try {
    if (fresh || !state.project) {
      state.project = await api("/api/projects", {
        method: "POST",
        body: JSON.stringify({ rules: [RULE] }),
      });
      state.decision = null;
    }
    state.report = await api(`/api/projects/${state.project.project_id}/dry-run`, {
      method: "POST",
      body: JSON.stringify({ fixture_id: fixtureId }),
    });
    state.decision = null;
    await refreshTraces();
  } catch (error) {
    state.error = error.message;
  } finally {
    state.busy = false;
    render();
  }
}

async function decide(decision) {
  if (state.busy || !state.report) return;
  state.busy = true;
  render();
  try {
    const pending = await api(`/api/projects/${state.project.project_id}/apply`, {
      method: "POST",
      body: JSON.stringify({ migration_id: state.report.migration_id }),
    });
    state.decision = await api(`/api/approvals/${pending.approval_id}`, {
      method: "POST",
      body: JSON.stringify({ decision }),
    });
    state.project = await api(`/api/projects/${state.project.project_id}`);
    await refreshTraces();
  } catch (error) {
    state.error = error.message;
  } finally {
    state.busy = false;
    render();
  }
}

async function refreshTraces() {
  if (!state.project) return;
  const payload = await api(`/api/projects/${state.project.project_id}/traces`);
  state.traces = payload.events || [];
}

async function boot() {
  try {
    const [health, fixtures, benchmark] = await Promise.all([
      api("/api/health"),
      api("/api/fixtures"),
      api("/api/benchmark"),
    ]);
    state.health = health;
    state.cases = fixtures.cases || [];
    state.benchmark = benchmark.available ? benchmark : null;
  } catch (error) {
    state.error = error.message;
  }
  renderScenarios();
  render();
  fireBtn.addEventListener("click", () => runFixture(state.selected || "f02-drop-email", true));
}

boot();
