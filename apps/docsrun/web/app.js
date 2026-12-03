"use strict";
const $v = document.getElementById("view");
const cache = {};
const get = (u) => cache[u] || (cache[u] = fetch(u).then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); }));
const getText = (u) => cache[u] || (cache[u] = fetch(u).then((r) => r.text()));
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (s) => esc(s).replace(/`([^`\n]+)`/g, "<code>$1</code>");
const pick = (o, path) => path.split(".").reduce((a, k) => (a == null ? a : a[k]), o);

const STAMP = {
  ran: ["Ran", "ran"], doc_bug: ["Docs wrong", "bug"], runtime_bug: ["Runtime bug", "bug"],
  model_output: ["Model answer", "other"], depends_on_earlier: ["Needs earlier step", "other"],
  fragment: ["Fragment", "other"], placeholder: ["Placeholder", "other"], needs_service: ["Needs service", "other"],
  needs_terminal: ["Interactive", "other"], unclear: ["Unclear", "other"], unexplained: ["No verdict", "other"],
};
const ABOUT = {
  ran: "Ran to the end with exit code 0, exactly as written.",
  doc_bug: "The agent's call that the docs say something 0.1.25 does not do: a command, flag, API, path or output that is wrong for this release. A call is proven only when its fix runs; each page also shows the author's label.",
  runtime_bug: "The docs look right, but OpenMinion itself crashed or misbehaved.",
  model_output: "Code and docs are fine; the model's answer did not have the shape the example expects.",
  depends_on_earlier: "Fails only because an earlier step on the same page did not happen.",
  fragment: "A partial snippet that uses names or files defined elsewhere. It shows a pattern; it is not meant to run alone.",
  placeholder: "Contains a value the reader is meant to replace, such as <id> or /path/to.",
  needs_service: "Needs a credential, a network service, an optional extra or a binary the sandbox does not have.",
  needs_terminal: "Interactive or long-running by design: needs a terminal, or starts a server or a watcher.",
  unclear: "The agent could not tell why.", unexplained: "No verdict was recorded.",
};
const stamp = (cat, big) => { const [t, c] = STAMP[cat] || [cat, "other"]; return '<span class="stamp ' + c + (big ? " big" : "") + '">' + esc(t) + "</span>"; };
const proven = (big) => '<span class="stamp proven' + (big ? " big" : "") + '">Fix proven</span>';
const where = (it) => esc(it.page).replace(/\//g, "/<wbr>") + ", line " + it.line;

function setNav(name) {
  document.querySelectorAll(".nav a").forEach((a) => {
    const on = a.getAttribute("href") === "#/" + name;
    on ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current");
  });
}
function show(html, title) {
  $v.innerHTML = html;
  document.title = (title ? title + " · " : "") + "docsrun";
  window.scrollTo(0, 0);
}
function fail(e) { const nf = /404|not found/i.test(e.message); show('<h1 style="margin-top:56px">' + (nf ? "No such page." : "Could not load this page.") + '</h1><p class="lead">' + (nf ? 'It is not in this report. <a href="#/">Back to the report</a>.' : esc(e.message) + ". Reload to try again.") + "</p>"); }

async function report() {
  setNav("");
  const [n, r] = await Promise.all([get("/data/numbers.json"), get("/data/report.json")]);
  const max = Math.max(...Object.values(n.by_category));
  const rows = Object.entries(n.by_category).sort((a, b) => b[1] - a[1]).map(([k, v]) =>
    '<tr class="go" data-href="#/c/' + k + '"><td>' + stamp(k) + '</td><td><a href="#/c/' + k + '">' + esc(r.categories[k]) + '</a></td>' +
    '<td class="barcell"><div class="bar' + (STAMP[k] && STAMP[k][1] === "bug" ? "" : " soft") + '" style="width:' + (100 * v / max).toFixed(1) + '%"></div></td><td class="num">' + v + "</td></tr>").join("");
  const d = n.review_finished ? new Date(n.review_finished * 1000).toISOString().slice(0, 10) : "";
  const a = n.agent;
  show(
    '<div class="form" role="group" aria-label="Inspection record">' +
      '<div><span class="k">Subject</span><span class="v">openminion ' + esc(n.subject.version) + ' docs, tag ' + esc(n.subject.tag_commit) + '</span></div>' +
      '<div><span class="k">Examples</span><span class="v">' + n.examples + ' on ' + n.pages + ' pages</span></div>' +
      '<div><span class="k">Method</span><span class="v">Each run as written, fresh sandbox</span></div>' +
      '<div><span class="k">Inspected</span><span class="v">' + d + '</span></div>' +
    "</div>" +
    '<h1><span class="n">' + n.ran_as_written + "</span> of " + n.examples + " examples ran as written.</h1>" +
    '<p class="lead">The other ' + n.failed_as_written + " failed. Rules explained the obvious ones; an OpenMinion agent investigated the rest with the docs, the CLI and the installed source, and proposed fixes. " +
      "A fix counts only when it runs: " + a.fixes_verified + " of " + a.fixes_proposed + " passed the sandbox re‑run.</p>" +
    "<h2>Why " + n.failed_as_written + " examples failed</h2>" +
    '<table><thead><tr><th>Verdict</th><th>Meaning</th><th class="barcell"></th><th style="text-align:right">Count</th></tr></thead><tbody>' + rows + "</tbody></table>" +
    '<p class="note" style="margin-top:14px">Plus <a href="#/c/ran">' + n.ran_as_written + " that ran</a>. Every row opens the examples behind it, and every example shows its run, its verdict and the agent's steps.</p>" +
    '<nav class="next" aria-label="Next">' +
      '<a href="#/c/doc_bug"><span>The agent’s docs-bug calls, with their fix re-runs</span><span>' + (n.by_category.doc_bug || 0) + "</span></a>" +
      '<a href="#/findings"><span>What we learned about OpenMinion</span><span>Findings</span></a>' +
      '<a href="#/method"><span>How it works, and how to reproduce it</span><span>Method</span></a>' +
    "</nav>", "OpenMinion 0.1.25 docs, run as written");
  $v.querySelectorAll("tr.go").forEach((tr) => tr.addEventListener("click", (e) => { if (e.target.tagName !== "A") location.hash = tr.dataset.href; }));
}

async function category(cat) {
  setNav("");
  const r = await get("/data/report.json");
  const list = r.items.filter((i) => (cat === "ran" ? i.ok : i.category === cat));
  list.sort((a, b) => (b.fix_verified - a.fix_verified) || a.page.localeCompare(b.page) || a.line - b.line);
  if (cat !== "ran" && !(cat in r.categories)) throw new Error("404");
  const name = cat === "ran" ? "Ran as written" : r.categories[cat];
  show('<p class="crumb"><a href="#/">Report</a></p><h1>' + esc(name) + '</h1><p class="lead">' + esc(ABOUT[cat] || "") + "</p>" +
    '<p class="muted" style="margin:28px 0 10px">' + list.length + (list.length === 1 ? " example" : " examples") + "</p>" +
    '<ul class="rows">' + list.map((i) => '<li><a href="#/i/' + i.id + '"><span class="where">' + where(i) + "</span><code>" + esc(i.head) + "</code>" +
      '<span class="marks">' + (i.fix_verified ? proven() : "") + stamp(i.ok ? "ran" : i.category) + "</span></a></li>").join("") + "</ul>", name);
}

function traceLine(t) {
  switch (t.event) {
    case "get_case": return "Read the case: the example, how it failed, the rules.";
    case "read_docs": return "Read <code>" + esc(t.path) + "</code> lines " + esc(t.lines) + ".";
    case "cli_help": return "Checked <code>openminion " + esc(t.subcommand) + (t.subcommand ? " " : "") + "--help</code>" + (t.exit_code ? " (exit " + t.exit_code + ")" : "") + ".";
    case "search_source": return "Searched the installed source for <code>" + esc(t.pattern) + "</code>: " + t.hits + " hits.";
    case "approval": return "OpenMinion asked to approve <code>" + esc(String(t.tool).split(".").pop()) + "</code>: " + (t.approved ? "approved (sandbox only)" : "refused") + ".";
    case "run_candidate": return "Ran a candidate fix (" + esc(t.lang) + "): exit " + t.exit_code + (t.timed_out ? ", timed out" : "") + ".<details><summary>Code</summary><pre>" + esc(t.code) + "</pre></details>";
    case "budget": return "Hit the tool budget; told to answer now.";
    case "retry": return "No usable verdict; asked again.";
    case "invalid_output": return "Answer did not match the verdict schema.";
    case "revise": return "Said docs bug, but docsrun's run of the fix did not pass (" + esc(t.reason.split(".")[0]) + "). Shown the result and asked to revise.";
    default: return esc(t.event);
  }
}

const isProven = (fix) => !!(fix && fix.ok && fix.runs_example !== false);
const SKIPS = "The fix ran, but it does not run the example itself, so it is not counted.";
function verdictBlock(v, fix, label) {
  if (!v) return '<p class="muted">No verdict.</p>';
  return '<div class="verdict">' + stamp(v.category, true) + (isProven(fix) ? proven(true) : (v.category === "doc_bug" ? ' <span class="muted">Unproven: no fix that runs.</span>' : "")) + "</div>" +
    '<p style="margin-top:16px">' + fmt(v.explanation) + "</p>" + (v.evidence ? "<blockquote>" + esc(v.evidence) + "</blockquote>" : "") +
    (label ? '<p class="note" style="margin-top:10px">' + label + "</p>" : "");
}
function fixBlock(v, fix) {
  if (!v || !v.fixed_code) return "";
  return "<h3>Proposed fix</h3><pre>" + esc(v.fixed_code) + "</pre>" + (fix ? '<p class="facts">Sandbox re-run: <b>' + (fix.ok ? "passed" : "failed") + "</b> exit " + fix.exit_code + (fix.timed_out ? ", timed out" : "") + " in " + fix.seconds + " s</p>" + (!fix.ok && fix.exit_code === 127 ? '<p class="note">The proposed fix is written as prose, not as code that runs, so the re-run fails on its first word.</p>' : "") + (fix.ok && fix.runs_example === false ? '<p class="note">' + SKIPS + "</p>" : "") +
    (fix.ok ? "" : '<details><summary>Re-run output</summary><pre class="out">' + esc(fix.output) + "</pre></details>") : "");
}
function calls(list) {
  if (!list || !list.length) return "";
  const ids = list.filter((c) => c.request_id).map((c) => esc(c.purpose || "") + " " + esc(c.request_id) + " " + c.seconds + "s");
  return "<details><summary>" + list.length + " model calls, request ids</summary><div class=\"ids\">" + ids.join("<br>") + "</div></details>";
}

async function record(id) {
  setNav("");
  const it = await get("/data/items/" + id + ".json");
  const run = it.run, v = it.verdict, ag = it.agent, one = it.oneshot;
  const by = v ? (v.by === "agent" ? "Decided by the OpenMinion agent." : "Decided by a rule (" + esc(String(v.by).replace("rule:", "")) + "), no model call.") : "";
  let h = '<div class="rec"><p class="crumb"><a href="#/">Report</a> / <a href="#/c/' + (run.ok ? "ran" : (v ? v.category : "unexplained")) + '">' + esc(run.ok ? "Ran" : (STAMP[v && v.category] || ["No verdict"])[0]) + "</a></p>" +
    "<h1>" + where(it) + "</h1>" +
    '<div class="sect"><span class="k">The example</span><div><pre>' + esc(it.code) + "</pre>" +
      ((it.preamble || []).length ? "<details><summary>" + it.preamble.length + " setup line" + (it.preamble.length > 1 ? "s" : "") + " from earlier on the page ran first</summary><pre>" + esc(it.preamble.join("\n")) + "</pre></details>" : "") + "</div></div>" +
    '<div class="sect"><span class="k">Run as written</span><div><p class="facts"><span>Exit <b>' + (run.exit_code ?? "none") + "</b></span><span><b>" + run.seconds + "</b> s</span>" + (run.timed_out ? "<span><b>Timed out</b></span>" : "") + "</p>" +
      (run.ok ? '<div class="verdict">' + stamp("ran", true) + "</div>" : "") +
      '<details' + (run.ok ? "" : " open") + '><summary>Output</summary><pre class="out">' + esc(run.output || "(no output)") + "</pre></details>" +
      (run.tty_run ? '<details><summary>Run again in a pseudo-terminal: ' + (run.tty_run.timed_out ? "still waiting for input when stopped" : "exit " + run.tty_run.exit_code) + '</summary><pre class="out">' + esc(run.tty_run.output || "(no output)") + "</pre></details>" : "") + "</div></div>";
  if (!run.ok) {
    h += '<div class="sect"><span class="k">Verdict</span><div>' + verdictBlock(v, ag && ag.fix_check, by) + fixBlock(ag && ag.verdict, ag && ag.fix_check) + "</div></div>";
    if (it.author_label) h += '<div class="sect"><span class="k">Author\'s label</span><div><p>' + stamp(it.author_label.category) + " " + esc(it.author_label.note || "") + '</p><p class="note">Assigned by hand after reading the output; used only to score the verdicts.</p></div></div>';
    if (ag) {
      h += '<div class="sect"><span class="k">How the agent got there</span><div><ol class="trace">' + (ag.trace || []).map((t) => "<li><span>" + traceLine(t) + "</span></li>").join("") + "</ol>" +
        '<p class="facts" style="margin-top:12px"><span><b>' + ag.seconds + "</b> s</span><span><b>" + (ag.model_calls || []).length + "</b> model calls</span>" + (ag.run_id ? "<span>run <code>" + esc(ag.run_id) + "</code></span>" : "") + "</p>" + calls(ag.model_calls) +
        (ag.first_verdict ? '<p class="note">First verdict: ' + esc((STAMP[ag.first_verdict.category] || [ag.first_verdict.category])[0]) + ". Its fix did not pass docsrun's run, so the agent saw the result and answered again; the verdict above is the second answer.</p>" : "") +
        (ag.error ? '<p class="note">Agent error: ' + esc(ag.error) + "</p>" : "") + "</div></div>";
    }
    if (one) {
      h += '<div class="sect"><span class="k">Baseline: one model call, no tools</span><div>' + verdictBlock(one.verdict, one.fix_check, "Same facts, same model, no tools and no checking." + (one.request_id ? " Request <code>" + esc(one.request_id) + "</code>." : "")) + fixBlock(one.verdict, one.fix_check) + "</div></div>";
    }
  }
  h += '<div class="sect"><span class="k">Run it yourself</span><div><p class="note" style="margin-top:0">Runs this example on its own, now, in a fresh sandbox on this server (the recorded run above ran the page in order). If it fails, the rules and then the agent take over, live. One run at a time; model calls go through a capped relay.</p>' +
    '<button class="act" id="go">Run this example live</button><div id="live"></div></div></div></div>';
  show(h, it.page + ":" + it.line);
  document.getElementById("go").addEventListener("click", () => live(it));
}

async function live(it) {
  const btn = document.getElementById("go"), box = document.getElementById("live");
  btn.disabled = true; btn.textContent = "Running";
  box.innerHTML = '<div class="live" aria-live="polite"><ol id="lv"></ol></div>';
  const lv = document.getElementById("lv");
  const add = (t, html) => { const li = document.createElement("li"); li.innerHTML = '<span class="t">' + t + "s</span>" + html; lv.appendChild(li); };
  let res;
  try {
    res = await fetch("/api/run/" + it.id, { method: "POST" });
  } catch (e) { add(0, "Could not reach the server. The recorded run above still stands."); btn.disabled = false; btn.textContent = "Try again"; return; }
  const body = await res.json();
  if (res.status !== 202) { add(0, esc(body.error) + " The recorded run above still stands."); btn.disabled = false; btn.textContent = "Try again"; return; }
  let since = 0, done = false;
  while (!done) {
    await new Promise((r) => setTimeout(r, 1200));
    let j;
    try { j = await (await fetch("/api/live/" + body.run + "?since=" + since)).json(); } catch { continue; }
    if (j.error) { add("", esc(j.error)); break; }
    for (const e of j.events) {
      if (e.type === "run") add(e.t, "Ran as written: exit <b>" + (e.run.exit_code ?? "none") + "</b> in " + e.run.seconds + " s" + (e.run.ok ? " " + stamp("ran") : "") + '<details><summary>Output</summary><pre class="out">' + esc(e.run.output || "(no output)") + "</pre></details>");
      else if (e.type === "verdict") add(e.t, "Rule verdict " + stamp(e.verdict.category) + ": " + fmt(e.verdict.explanation));
      else if (e.type === "trace") add(e.t, traceLine(e.trace));
      else if (e.type === "agent_result") { const a = e.agent; add(e.t, a.verdict ? "Agent verdict " + stamp(a.verdict.category) + (isProven(a.fix_check) ? " " + proven() : "") + ": " + fmt(a.verdict.explanation) + (a.verdict.fixed_code ? "<pre>" + esc(a.verdict.fixed_code) + "</pre>" + (a.fix_check ? "Sandbox re-run: " + (a.fix_check.ok ? "passed" : "failed") + (a.fix_check.ok && a.fix_check.runs_example === false ? ". " + SKIPS : "") : "") : "") + calls(a.model_calls) : "No verdict: " + esc(a.error || "the agent gave no usable answer")); }
      else add(e.t, esc(e.text));
    }
    since = j.next; done = j.done;
  }
  btn.disabled = false; btn.textContent = "Run it again";
}

async function page(name, title) {
  setNav(name);
  const [n, html] = await Promise.all([get("/data/numbers.json"), getText("/" + name + ".html")]);
  show('<div class="prose" style="margin-top:48px">' + html + "</div>", title);
  $v.querySelectorAll("[data-n]").forEach((el) => { const x = pick(n, el.dataset.n); el.textContent = x == null ? "?" : typeof x === "number" ? x.toLocaleString("en-US") : x; });
}

function route() {
  const h = location.hash.replace(/^#\/?/, "");
  const [a, b] = h.split("/");
  const p = a === "c" ? category(b) : a === "i" ? record(b) : a === "findings" ? page("findings", "Findings") : a === "method" ? page("method", "Method") : report();
  p.catch(fail);
}
window.addEventListener("hashchange", route);
route();
get("/data/numbers.json").then((n) => { document.getElementById("foot-run").textContent = "Recorded run: " + n.model + ", " + (n.agent.model_calls + n.oneshot.asked) + " model calls (agent " + n.agent.model_calls + ", baseline " + n.oneshot.asked + ")."; }).catch(() => {});
