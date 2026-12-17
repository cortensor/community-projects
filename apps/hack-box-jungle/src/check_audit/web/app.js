import { lookAt, namesOf } from "/look.js";
import { TEXT } from "/text.js";

const $ = (selector, root = document) => root.querySelector(selector);
const h = (tag, props, ...kids) => {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props ?? {})) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key in node) node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...kids.flat(3).filter((kid) => kid !== null && kid !== undefined && kid !== false));
  return node;
};
const store = {
  get: (key, fallback) => { try { return JSON.parse(sessionStorage.getItem(key) ?? localStorage.getItem(key)) ?? fallback; } catch { return fallback; } },
  set: (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* private window */ } },
};
const img = (name, className, more = {}) => h("img", { src: `/img/${name}.webp`, alt: "", className: className ?? "", ...more });
const bold = (text) => h("b", {}, text);
const plain = (text) => text.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, ""); // to search without accents

const ANIMAL = { secrets: "macaws", code: "python", deps: "toucan-perched", devops: "panther", runs: "frog", outside: "caiman" };
const BOXES = [["white", ["secrets", "code", "deps", "devops"]], ["black", ["runs", "outside"]]];
const SERIOUS = new Set(["critical", "high"]);
const REPO = /^https:\/\/github\.com\/[A-Za-z0-9][A-Za-z0-9-]{0,38}\/(?!\.{1,2}\/?$)[A-Za-z0-9._-]{1,100}\/?$/;
const main = $("#main");
let lang = store.get("lang", navigator.language?.startsWith("es") ? "es" : "en");
let t = TEXT[lang];
let link = store.get("link", "");
let packs = [];
const chosen = new Set(); // blades
let look = null; // what the project is made of
let lookedAt = "";
const use = (goal) => look?.useful?.[goal] ?? "yes";
const fits = (pack) => pack.goals.filter((goal) => use(goal.id) === "yes").flatMap((goal) => goal.blades);
let mine = { jobs: [], in_line: 0 };
let me = null; // only where people can enter with GitHub
let timer;
let drawn = "";

const active = (job) => job.state === "waiting" || job.state === "running";
const short = (url) => url.replace(/^https:\/\/github\.com\//, "").replace(/(\.git)?\/?$/, "");
const page = (scene, ...kids) => { document.body.className = scene; main.replaceChildren(...kids.filter(Boolean)); };
const button = (text, href, more = "") => h("a", { className: `btn ${more}`, href }, text);

/* 1. The cover: everybody looks at the link. */
const CAST = [
  ["macaw-fly", "a1", 26], ["toucan", "a2", 16], ["panther", "a3", 11],
  ["macaws", "b1", 18], ["jaguar", "b2", 12], ["morpho", "b4", 34],
];
/* Copying can fail: an old browser, a page opened inside another app, a phone that asks first.
   So the button is only a shortcut. The words are always on the page too, big and ready to select by hand. */
async function toClipboard(text, field) {
  try { await navigator.clipboard.writeText(text); return true; } catch { /* the older way, below */ }
  try { field.focus(); field.select(); field.setSelectionRange(0, text.length); return document.execCommand("copy"); } catch { return false; }
}
function copySheet({ title, lead, steps, text, face = "explorer", tryNow = false }) {
  const field = h("textarea", { className: "words-box", readOnly: true, spellcheck: false, rows: Math.min(11, Math.max(3, Math.ceil(text.length / 46))), value: text, "aria-label": title, onfocus: () => { field.select(); field.scrollTop = 0; } });
  const said = h("p", { className: "said", role: "status" });
  const press = async (quiet) => {
    const done = await toClipboard(text, field);
    if (!done && quiet === true) return;
    said.textContent = done ? t.copyDone : t.copyByHand;
    said.className = `said ${done ? "ok" : "hand"}`;
    again.textContent = done ? t.copied : t.copyThis;
    if (!done) { field.focus(); field.select(); }
  };
  const again = h("button", { type: "button", className: "btn", onclick: press }, t.copyThis);
  const sheet = h("dialog", { className: "tools paste", "aria-label": title, onclick: (event) => { if (event.target === sheet) sheet.close(); }, onclose: () => sheet.remove() },
    h("header", {}, img(face), h("h2", {}, title)),
    h("div", { className: "inside" }, lead ? h("p", {}, lead) : null, h("ol", { className: "how-to" }, steps.map((step) => h("li", {}, step))), field, said),
    h("footer", {}, h("button", { type: "button", className: "btn stone", onclick: () => sheet.close() }, t.close), again));
  document.body.append(sheet);
  sheet.showModal();
  field.style.height = `${Math.min(field.scrollHeight + 8, innerHeight * 0.42)}px`; // all the words in sight, when they fit
  again.focus();
  field.scrollTop = 0;
  if (tryNow) press(true);
}
/* Most people already work with an AI: one message, and it does the rest. */
function forYourAi() {
  return h("button", { type: "button", className: "for-ai", "aria-haspopup": "dialog", onclick: () => {
    const typed = $("#repo")?.value.trim() ?? "";
    const project = REPO.test(typed) ? typed : REPO.test(link) ? link : "";
    copySheet({ title: t.askTitle, lead: project ? t.askLead : `${t.askLead} ${t.askTip}`, steps: t.askSteps, text: project ? t.askAi(location.origin, project) : t.askAiHere(location.origin) });
  } }, t.askButton);
}
function home() {
  const error = h("p", { className: "error", role: "alert", hidden: true });
  const repo = h("input", { type: "url", id: "repo", inputMode: "url", autocapitalize: "off", placeholder: "https://github.com/you/project", autocomplete: "off", spellcheck: false, value: $("#repo")?.value || link, oninput: () => { error.hidden = true; } });
  const form = h("form", {
    className: "nest", noValidate: true,
    onsubmit: (event) => {
      event.preventDefault();
      const value = repo.value.trim();
      if (!REPO.test(value)) { error.textContent = t.noRepo; error.hidden = false; repo.focus(); return; }
      link = value; store.set("link", link);
      go("/choose");
    },
  }, h("label", { className: "hide", htmlFor: "repo" }, t.repo), repo, h("button", { className: "btn", type: "submit" }, t.next));
  page("home",
    h("section", { className: "cover" },
      h("div", { className: "sky" }), CAST.map(([name, spot, depth]) => img(name, `cast ${spot}`, { "data-depth": depth })),
      h("div", { className: "words" }, h("h1", {}, t.title), h("p", {}, t.lead)),
      h("div", { className: "stage" }, img("explorer", "explorer"), form, error, h("div", { className: "ways" }, forYourAi(), me ? h("a", { className: "for-ai", href: "/private" }, me.login ? `${t.privateTitle}: ${me.login}` : t.privateTitle) : null)),
      img("leaf-a", "leaf l1", { "data-depth": 46 }), img("leaf-b", "leaf l2", { "data-depth": 52 }), img("leaf-b", "leaf l3", { "data-depth": 40 }), img("leaf-a", "leaf l4", { "data-depth": 26 }),
      h("a", { className: "down", href: "#how" , onclick: (event) => { event.preventDefault(); $("#how").scrollIntoView({ behavior: "smooth" }); } }, t.howLink)),
    h("section", { className: "after", id: "how" },
      h("h2", {}, t.howHead),
      h("ol", { className: "path" }, t.howSteps.map(([title, text], n) => h("li", {}, img(HOW[n], "sticker"), h("b", { "aria-hidden": "true" }, String(n + 1)), h("h3", {}, title), h("p", {}, text)))),
      h("div", { className: "facts" },
        h("article", {}, h("h3", {}, t.toolsHead), h("p", {}, t.toolsText), h("ul", { className: "ran" }, TOOLS.map((name) => h("li", {}, bold(name))))),
        h("article", {}, h("h3", {}, t.aiHead), h("p", {}, t.aiLong), h("p", {}, h("a", { href: "/rules" }, t.rulesLink))))));
}
const HOW = ["macaw-blue", "python", "frog", "jaguar"];
const TOOLS = ["Gitleaks", "Trivy", "Bandit", "Semgrep", "OSV-Scanner", "Hadolint", "ShellCheck", "Zizmor", "Feroxbuster", "Wapiti"];

/* The rules: what we take, what we keep and what we promise. Short, so that people read them. */
function rules() {
  page("choose rules",
    h("div", { className: "panel-head" }, h("h1", {}, t.rulesTitle), h("p", {}, t.rulesLead)),
    h("div", { className: "private" }, t.rules.map(([title, rows]) => h("section", { className: "sheet" }, h("h2", {}, title), h("ul", {}, rows.map((row) => h("li", {}, row))))),
      h("section", { className: "sheet" }, h("h2", {}, t.rulesAsk), h("p", {}, t.rulesAskText, " ", h("a", { href: `${SOURCE}/issues`, rel: "noopener" }, "GitHub"), ". ", t.rulesHole, " ", h("a", { href: `${SOURCE}/blob/main/SECURITY.md`, rel: "noopener" }, "SECURITY.md"), "."))));
}
const SOURCE = "https://github.com/nadevrix/hack-box-jungle";

/* First a look at the names of the files, so the panel fits this project. */
async function lookInside() {
  const url = link;
  page("choose", h("div", { className: "panel-head" }, h("h1", {}, t.chooseTitle), h("p", { role: "status" }, t.looking)), h("div", { className: "nothing" }, img("explorer"), h("h2", {}, short(url))));
  const reply = await fetch(`/api/look?repo=${encodeURIComponent(url)}`).catch(() => null);
  const data = reply ? await reply.json().catch(() => null) : null;
  if (location.pathname !== "/choose" || link !== url) return;
  if (reply?.status === 422 || reply?.status === 429) { const why = data?.detail ?? ""; return message(t.refusedTitle, t.why[why] ?? why, "explorer", short(url)); }
  look = reply?.ok ? data : null;
  if (look?.files) {
    const files = Array.isArray(look.files) ? look.files : await namesOf(short(url));
    if (location.pathname !== "/choose" || link !== url) return;
    if (files === "empty") return message(t.refusedTitle, t.why["That repo is empty."] ?? "That repo is empty.", "explorer", short(url));
    if (files === "missing") return message(t.refusedTitle, me?.login ? t.privateNot : t.privateAsk, "explorer", short(url), h("a", { className: "btn", href: "/private" }, t.privateTitle));
    look = files ? lookAt(files, packs) : null;
  }
  lookedAt = url;
  chosen.clear();
  packs.flatMap(fits).forEach((id) => chosen.add(id));
  choose();
}

/* 2. The panel: a question in plain words outside, the tools inside. */
function choose() {
  if (!REPO.test(link)) return go("/", true);
  if (!packs.length) return message(t.offlineTitle, t.offline, "explorer", "", h("button", { type: "button", className: "btn", onclick: () => location.reload() }, t.retry));
  if (lookedAt !== link) return lookInside();
  const list = h("ul", { className: "order" });
  const error = h("p", { className: "error", role: "alert", hidden: true });
  const send = h("button", { className: "btn wide", type: "button", onclick: submit }, t.send);
  const every = packs.flatMap(fits);
  const all = h("button", { className: "btn stone", type: "button", onclick: () => {
    const full = every.every((id) => chosen.has(id));
    every.forEach((id) => full ? chosen.delete(id) : chosen.add(id));
    sync();
  } });
  const paints = [];
  function sync() {
    paints.forEach((paint) => paint());
    const on = packs.map((pack) => [pack, fits(pack).filter((id) => chosen.has(id)).length]).filter(([, n]) => n);
    list.replaceChildren(...(on.length ? on.map(([pack, n]) => h("li", {}, img(ANIMAL[pack.id]), h("span", {}, bold(t.packs[pack.id][0]), n === fits(pack).length ? t.tools(n) : t.someTools(n, fits(pack).length))))
      : [h("li", { className: "nobody" }, t.chosenNone)]));
    send.disabled = !on.length;
    all.textContent = every.every((id) => chosen.has(id)) ? t.none : t.all;
  }
  async function submit() {
    error.hidden = true; send.disabled = true;
    const body = new FormData();
    body.set("repo", link);
    chosen.forEach((id) => body.append("goals", id));
    try {
      const reply = await fetch("/api/audits", { method: "POST", body });
      const data = await reply.json().catch(() => ({}));
      if (!reply.ok) throw new Error(typeof data.detail === "string" ? t.why[data.detail] ?? data.detail : t.offline);
      link = ""; store.set("link", "");
      go("/line");
    } catch (problem) {
      error.textContent = problem instanceof TypeError ? t.offline : problem.message; error.hidden = false; send.disabled = false;
    }
  }
  const tile = (pack) => {
    const ids = fits(pack);
    const [title, text, gives] = t.packs[pack.id];
    const pick = h("button", { type: "button", className: "tag", onclick: () => {
      const some = ids.some((id) => chosen.has(id));
      ids.forEach((id) => some ? chosen.delete(id) : chosen.add(id));
      sync();
    } });
    /* One tool is a knife; each thing it knows how to look for is a blade. */
    const knives = new Map();
    pack.goals.forEach((goal) => knives.set(goal.tool, [...(knives.get(goal.tool) ?? []), goal]));
    const blade = (id, name, about) => {
      const box = h("input", { type: "checkbox", value: id, onchange: () => { box.checked ? chosen.add(id) : chosen.delete(id); sync(); } });
      paints.push(() => { box.checked = chosen.has(id); });
      return h("label", {}, box, h("i", { "aria-hidden": "true" }), h("span", {}, bold(name), about ? h("small", {}, about) : null));
    };
    /* The window never makes the page longer, with five tools or with a hundred. */
    const many = knives.size > 4;
    const rows = [...knives].map(([tool, goals]) => {
      const able = use(goals[0].id) === "yes";
      const own = goals.flatMap((goal) => goal.blades);
      const about = t.forWhat[goals[0].id] ?? "";
      const whole = h("button", { type: "button", className: "tag wood", onclick: (event) => {
        event.preventDefault(); // it sits on the line that opens the tool
        const full = own.every((id) => chosen.has(id));
        own.forEach((id) => full ? chosen.delete(id) : chosen.add(id));
        sync();
      } });
      const some = h("span", { className: "some" });
      paints.push(() => {
        const n = own.filter((id) => chosen.has(id)).length;
        whole.textContent = n === own.length ? t.none : t.wholeTool;
        some.textContent = `${n}/${own.length}`;
      });
      const alone = goals.length === 1;
      const names = [];
      const name = (text) => { names.push(text); return text; };
      const what = (goal) => t.goals[goal.id] ?? [goal.tool, ""];
      const node = h("details", { className: `knife ${able ? "yes" : "no"}`, open: able && !many },
        h("summary", {}, h("h4", {}, tool), h("span", { className: "for" }, about), able ? [some, whole] : h("span", { className: "stamp" }, t.noUse)),
        alone ? h("p", {}, what(goals[0])[1]) : null,
        able ? h("div", { className: "blades" }, goals.flatMap((goal) => goal.blades.length > 1 ? goal.blades.map((id) => blade(id, name(t.blades[id] ?? id))) : [blade(goal.blades[0], name(what(goal)[0]), alone ? "" : what(goal)[1])])) : null);
      return { node, able, words: plain([tool, about, ...names].join(" ")) };
    });
    const idleRows = rows.filter((row) => !row.able);
    const idleBox = idleRows.length ? h("details", { className: "idle-tools" }, h("summary", {}, t.idleTools(idleRows.length)), idleRows.map((row) => row.node)) : null;
    const none = h("p", { className: "none-found", hidden: true, role: "status" }, t.notFound);
    const find = many ? h("input", { type: "search", className: "find", placeholder: t.findTool, "aria-label": t.findTool, oninput: () => {
      const wanted = plain(find.value.trim());
      rows.forEach((row) => { row.node.hidden = !row.words.includes(wanted); });
      if (idleBox) { idleBox.hidden = idleRows.every((row) => row.node.hidden); idleBox.open = Boolean(wanted); }
      none.hidden = rows.some((row) => !row.node.hidden);
    } }) : null;
    const total = h("span", { className: "count" });
    const shut = h("button", { type: "button", className: "btn", onclick: () => sheet.close() }, t.ready);
    const sheet = h("dialog", { className: "tools", "aria-label": title, onclick: (event) => { if (event.target === sheet) sheet.close(); } },
      h("header", {}, img(ANIMAL[pack.id]), h("h2", {}, title), find),
      h("div", { className: "inside" }, rows.filter((row) => row.able).map((row) => row.node), none, idleBox),
      h("footer", {}, total, shut));
    const edit = h("button", { type: "button", className: "tag wood", "aria-haspopup": "dialog", onclick: () => sheet.showModal() }, t.edit);
    const count = h("span", { className: "count" });
    const idle = !ids.length;
    const node = h("article", { className: `tile pack ${pack.id}${idle ? " soon" : ""}` },
      h("h3", {}, title), h("p", {}, text), h("p", { className: "gives" }, bold(`${t.gives}: `), gives),
      h("div", { className: "acts" }, idle ? h("span", { className: "stamp" }, pack.goals.some((goal) => use(goal.id) === "later") ? t.packLater : t.packNo) : [pick, edit, count]), sheet, img(ANIMAL[pack.id], "sticker"));
    paints.push(() => {
      const n = ids.filter((id) => chosen.has(id)).length;
      node.classList.toggle("on", n > 0);
      pick.textContent = n ? t.picked : t.pick; pick.setAttribute("aria-pressed", n > 0);
      count.textContent = n && n < ids.length ? t.someTools(n, ids.length) : t.tools(ids.length);
      total.textContent = t.someTools(n, ids.length);
    });
    return node;
  };
  page("choose",
    h("div", { className: "panel-head" }, h("h1", {}, t.chooseTitle), h("p", {}, look ? t.chooseLead : t.lookFail),
      look && Object.keys(look.languages).length ? h("ul", { className: "made" }, h("li", {}, t.made), Object.entries(look.languages).slice(0, 7).map(([name, n]) => h("li", { className: name in look.unread ? "blind" : "", title: name in look.unread ? t.unread(n, name) : "" }, bold(name), ` ${n}`))) : null),
    h("div", { className: "workbench" },
      h("div", {}, look ? unseen(look, t.willMiss) : null, BOXES.map(([box, ids]) => h("section", { className: `box ${box}` },
        h("header", {}, h("h2", {}, t[box]), h("p", {}, t[`${box}Text`])), h("div", { className: "tiles" }, packs.filter((pack) => ids.includes(pack.id)).map(tile))))),
      h("aside", { className: "map" }, h("h2", {}, t.details), h("p", { className: "repo" }, bold(short(link)), h("a", { href: "/" }, t.change)), list, all, send, error, h("small", {}, t.slow))));
  sync();
}

/* 3. The line. */
function nothing(text, animal) {
  return h("div", { className: "nothing" }, img(animal), h("div", {}, h("h2", {}, text), button(t.goPut, "/")));
}
const order = (job) => packs.filter((pack) => pack.goals.some((goal) => goal.blades.some((id) => job.goals.includes(id)))).map((pack) => pack.id);
function doing(job) {
  const [where, detail = ""] = (job.step ?? "").split("|");
  if (where === "judge") { const [, n, all, file] = detail.match(/^(\d+)\/(\d+) (.*)$/) ?? []; return t.case(n, all, file); }
  if (t.stepsAi[where]) return t.stepsAi[where];
  return t.packs[where] ? `${t.packs[where][0]} ${detail}` : t.opening;
}
/* Few animals at a time: the rest are a number, so the line never grows sideways. */
function herd(ids) {
  return h("div", { className: "herd" }, ids.slice(0, 3).map((id) => img(ANIMAL[id], "", { title: t.packs[id][0] })), ids.length > 3 ? h("b", {}, `+${ids.length - 3}`) : null);
}
function steps(job) {
  const where = (job.step ?? "").split("|")[0];
  const thinking = Boolean(t.stepsAi[where]);
  const row = (photo, name, text, state, label) => h("li", { className: state }, img(photo), h("div", {}, bold(name), h("small", {}, text)), h("span", { className: `stamp ${state === "now" ? "pass" : state}` }, label));
  return h("ol", { className: "steps" }, order(job).map((id) => {
    const done = job.results.find((r) => r.check === id);
    const now = !done && where === id;
    const tools = packs.find((pack) => pack.id === id).goals.filter((goal) => goal.blades.some((id) => job.goals.includes(id))).map((goal) => goal.tool);
    return row(ANIMAL[id], t.packs[id][0], now ? job.step.split("|")[1] : [...new Set(tools)].join(", "), done ? done.outcome : now ? "now" : "later", done ? t[done.outcome] : now ? t.working : t.waitingWord);
  }), row("explorer", t.aiWork, thinking ? doing(job) : t.aiText, thinking ? "now" : "later", thinking ? t.working : t.waitingWord));
}
const opened = new Set();
const watching = new Set(); // the projects on the screen of the line
function showLine() {
  const jobs = mine.jobs.filter(active).reverse();
  const key = JSON.stringify([lang, "line", mine.awake, mine.in_line, jobs.map((j) => [j.id, j.state, j.ahead, j.step, j.results.length])]);
  if (key === drawn) return;
  drawn = key;
  if (jobs.length === 1) opened.add(jobs[0].id);
  page("line",
    h("div", { className: "panel-head" }, h("h1", {}, t.lineTitle), h("p", { role: "status" }, t.lineLead(mine.in_line))),
    mine.awake === false ? h("section", { className: "note unseen rest", role: "status" }, h("h3", {}, t.restTitle), h("p", {}, t.restText)) : null,
    jobs.length ? h("div", { className: "trail" }, jobs.map((job) => {
      const box = h("details", { className: `sign ${job.state}`, open: opened.has(job.id) },
        h("summary", {}, h("strong", { className: "place" }, job.state === "running" ? "1" : String(job.ahead + 1)),
          h("div", {}, h("h2", {}, job.name), h("p", {}, mine.awake === false ? t.restPlace(job.ahead + 1) : job.state === "running" ? `${t.now}. ${doing(job)}` : job.ahead ? t.ahead(job.ahead) : t.nextUp)),
          herd(order(job)), h("i", { title: t.more })),
        steps(job));
      box.addEventListener("toggle", () => { box.open ? opened.add(job.id) : opened.delete(job.id); });
      return box;
    })) : nothing(t.lineEmpty, "macaws-fly"));
}

/* 4. The answers. */
const reviews = (job) => job.results.flatMap((r) => r.items.map((i) => i.review));
const serious = (job) => job.counts?.serious ?? reviews(job).filter((r) => r.verdict !== "false_alarm" && SERIOUS.has(r.severity)).length;
function outcome(job) {
  if (job.state !== "done") return "none_";
  const states = job.results.map((r) => r.outcome);
  if (serious(job)) return "fail";
  if (states.every((s) => s === "not_checked" || s === "not_needed")) return "none_";
  return states.every((s) => s === "pass" || s === "not_needed") ? "pass" : "review";
}
const FACE = { fail: "jaguar", review: "panther", pass: "morpho", none_: "explorer" };
const open_ = (job) => job.counts?.open ?? reviews(job).filter((r) => r.verdict !== "false_alarm").length;
let wanted = "", onlyDanger = false, shown = 10;
const when = (job) => new Date(job.created * 1000).toLocaleString(lang, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
/* The newest report of each project is a line. The older ones of the same project wait behind it. */
function showAnswers() {
  const jobs = mine.jobs.filter((job) => !active(job));
  const key = JSON.stringify([lang, "answers", jobs.map((j) => [j.id, j.joined])]);
  if (key === drawn) return;
  drawn = key;
  const projects = new Map();
  jobs.forEach((job) => projects.set(job.name, [...(projects.get(job.name) ?? []), job]));
  const groups = [...projects.values()];
  const list = h("ul", { className: "reports" });
  const more = h("button", { type: "button", className: "btn stone", onclick: () => { shown += 20; fill(); } });
  const find = h("input", { type: "search", className: "find", value: wanted, placeholder: t.findReport, "aria-label": t.findReport, oninput: () => { wanted = find.value; shown = 10; fill(); } });
  const danger = h("button", { type: "button", className: "tag wood", onclick: () => { onlyDanger = !onlyDanger; shown = 10; fill(); } }, t.onlyDanger);
  const line = (job, old) => {
    const kind = outcome(job);
    return h("a", { className: `report ${kind}${old ? " old" : ""}`, href: `/r/${job.id}` },
      old ? null : img(FACE[kind]), h("div", {}, old ? null : h("h3", {}, job.name.split("/")[0], "/", h("wbr"), job.name.split("/")[1] ?? ""), h("p", {}, when(job), job.private ? ` · ${t.privateWord}` : "")),
      h("span", { className: "open" }, job.state === "done" && open_(job) ? t.fixN(open_(job)) : ""), h("span", { className: `stamp ${kind}` }, t[kind]));
  };
  function fill() {
    const word = plain(wanted.trim());
    const fit = groups.filter(([job]) => plain(job.name).includes(word) && (!onlyDanger || outcome(job) === "fail"));
    danger.setAttribute("aria-pressed", onlyDanger); danger.classList.toggle("wood", !onlyDanger);
    list.replaceChildren(...(fit.length ? fit.slice(0, shown).map(([job, ...before]) => h("li", {}, line(job), before.length ? h("details", {}, h("summary", {}, t.before_(before.length)), before.map((old) => line(old, true))) : null)) : [h("li", { className: "none-found" }, t.notFound)]));
    more.hidden = fit.length <= shown; more.textContent = t.moreReports(fit.length - shown);
  }
  page("answers",
    h("div", { className: "panel-head" }, h("h1", {}, t.answersTitle), h("p", {}, t.answersLead)),
    jobs.length ? h("div", { className: "shelf" }, groups.length > 5 ? h("div", { className: "search" }, find, danger) : null, list, more) : nothing(t.answersEmpty, "macaw-blue"));
  if (jobs.length) fill();
}

function found({ finding: f, review: v, lines, also, joined }, check) {
  const judged = ![f.tool, "nobody"].includes(v.reviewed_by);
  const danger = v.verdict !== "false_alarm" && SERIOUS.has(v.severity);
  const tone = danger ? "fail" : v.verdict === "false_alarm" ? "pass" : "review";
  const at = lines?.length ? lines : [f.line];
  /* What is serious is open. The rest is one line until someone wants it. */
  return h("details", { className: `note ${v.verdict}${danger ? " danger" : ""}`, open: danger },
    h("summary", { className: "where" }, bold(check === "outside" ? f.file : `${f.file}, ${at.length > 1 ? t.linesWord : t.lineWord} ${at.slice(0, 8).join(", ")}${at.length > 8 ? "…" : ""}`), h("span", { className: `stamp ${tone}` }, judged ? `${t[v.verdict]}, ${t[v.severity]}` : t[v.severity]), h("h3", {}, joined || f.title)), v.reason ? h("p", {}, v.reason) : null, v.fix && v.verdict !== "false_alarm" ? h("p", {}, bold(`${t.fix} `), v.fix) : null,
    also?.length ? h("ul", { className: "also" }, joined ? h("li", {}, bold(`${t.foundBy} ${f.tool} (${f.rule}): `), f.title) : null, also.map((o) => h("li", {}, bold(`${t.alsoBy} ${o.tool} (${o.rule}): `), o.title, o.fix && o.fix !== v.fix ? h("span", {}, " ", bold(`${t.fix} `), o.fix) : null))) : null,
    joined ? null : h("small", {}, `${t.foundBy} ${f.tool} (${f.rule})${v.reviewed_by !== f.tool && v.reviewed_by !== "nobody" ? `. ${t.by} ${v.reviewed_by}` : ""}`));
}
/* Who reads this knows security, or gives it to an AI that can fix it. */
function copyButton(job) {
  const node = h("button", { type: "button", className: "btn wide", "aria-haspopup": "dialog", onclick: async () => {
    node.disabled = true;
    const reply = await fetch(`/api/audits/${job.id}/report.md`).catch(() => null);
    const text = reply?.ok ? await reply.text() : "";
    node.disabled = false;
    if (!text) { node.textContent = t.offline; setTimeout(() => { node.textContent = t.copy; }, 3500); return; }
    copySheet({ title: t.reportTitle, steps: t.reportSteps, text: `${t.forAi}\n\n${text}`, face: FACE[outcome(job)], tryNow: true });
  } }, t.copy);
  return node;
}
/* A few at a time: the most serious are first. */
const FIRST = 8;
function firstOnes(items, draw) {
  if (items.length <= FIRST + 2) return items.map(draw);
  const rest = h("button", { type: "button", className: "btn stone rest-button", onclick: () => rest.replaceWith(...items.slice(FIRST).map(draw)) }, t.seeRest(items.length - FIRST));
  return [...items.slice(0, FIRST).map(draw), rest];
}
function unseen(job, title = t.unreadTitle) {
  const rows = Object.entries(job.unread ?? {});
  return rows.length ? h("section", { className: "note unseen" }, h("h3", {}, title), rows.map(([name, n]) => h("p", {}, t.unread(n, name)))) : null;
}
function message(title, text, face, name, more) {
  page("answer none_", h("section", { className: "reveal none_" }, img(face), h("div", {}, name ? h("p", { className: "name" }, name) : null, h("h1", {}, title), h("p", {}, text), more, button(t.again, "/", more ? "stone" : ""))));
}
function showReport(job) {
  const key = JSON.stringify([lang, job.id, job.state, job.joined, job.tired, job.results?.flatMap((r) => r.items).length]);
  if (key === drawn) return;
  drawn = key;
  if (job.state === "gone") return message(t.goneTitle, t.goneText, "explorer");
  if (job.state === "refused") return message(t.refusedTitle, t.why[job.message] ?? job.message, "explorer", job.name);
  if (job.state === "broken") return message(t.brokenTitle, t.brokenText, "explorer", job.name);
  const kind = outcome(job);
  const all = reviews(job);
  const count = (...levels) => all.filter((r) => levels.includes(r.severity)).length;
  const title = { fail: t.failTitle(serious(job)), review: t.reviewTitle, pass: t.passTitle, none_: t.noneTitle }[kind];
  const text = { fail: t.failText, review: t.reviewText, pass: t.passText, none_: t.noneText }[kind];
  document.title = `${job.name} · Hack Box Jungle`;
  page(`answer ${kind}`,
    h("section", { className: `reveal ${kind}` }, img(FACE[kind]), h("div", {}, h("p", { className: "name" }, job.name), h("h1", {}, title), h("p", {}, text))),
    h("div", { className: "workbench" },
      h("div", {}, job.joined === false ? h("section", { className: "note unseen", role: "status" }, h("h3", {}, job.tired ? t.tiredTitle : t.lateTitle), h("p", {}, job.tired ? t.tiredText : t.lateText)) : null, unseen(job), job.results.map((r) => h("section", { className: "box" },
        h("header", {}, img(ANIMAL[r.check]), h("h2", {}, t.packs[r.check][0]), h("span", { className: `stamp ${r.outcome}` }, t[r.outcome])),
        h("ul", { className: "ran" }, r.goals.map((g) => h("li", { className: g.state, title: g.note }, bold(g.tool), ` ${t.goals[g.goal][0]}: ${g.state === "ran" ? g.found : t[g.state === "failed" ? "not_checked" : "not_needed"]}`))),
        firstOnes(r.items, (item) => found(item, r.check)),
        // What a tool could not look at is said with or without findings: it must never hide behind them.
        r.summary ? h("p", { className: "note unseen" }, t.why[r.summary] ?? r.summary) : r.items.length ? null : r.outcome === "pass" ? h("p", { className: "note" }, t.empty) : null,
        r.facts?.requests ? h("p", { className: "note" }, t.load(r.facts.requests, r.facts.failed, r.facts.p95_ms)) : null))),
      h("aside", { className: "map" }, h("h2", {}, t.summary),
        h("dl", {}, [[t.heavyCount, count("critical", "high")], [t.mediumCount, count("medium")], [t.lowCount, count("low")]].map(([a, b]) => h("div", {}, h("dt", {}, a), h("dd", {}, String(b))))),
        copyButton(job), button(t.download, `/api/audits/${job.id}/report.md`, "stone wide"), button(t.again, "/", "stone wide"))));
}

/* 5. Private projects: GitHub gives the permission, and a key lets the person's AI use it. */
const send = (path, method = "POST") => fetch(path, { method }).then(async (reply) => ({ ok: reply.ok, ...(await reply.json().catch(() => ({}))) })).catch(() => ({ ok: false, detail: t.offline }));
async function copy(node, text, again) {
  const field = h("textarea", { className: "hide", value: text });
  node.after(field);
  node.textContent = (await toClipboard(text, field)) ? t.copied : t.notCopied;
  field.remove();
  setTimeout(() => { node.textContent = again; }, 2500);
}
function showPrivate() {
  if (!me) return go("/", true);
  const box = h("div", { className: "private" });
  page("choose", h("div", { className: "panel-head" }, h("h1", {}, t.privateTitle), h("p", {}, t.privateLead)), box);
  me.login ? signedIn(box) : signIn(box);
}
function signIn(box) {
  const error = h("p", { className: "error", role: "alert", hidden: true });
  const enter = h("button", { type: "button", className: "btn", onclick: start }, t.enter);
  box.replaceChildren(h("section", { className: "sheet" }, h("h2", {}, t.beforeTitle), h("ul", {}, t.before.map((row) => h("li", {}, row))), enter, error));
  async function start() {
    enter.disabled = true;
    const said = await send("/api/login");
    enter.disabled = false;
    if (!said.ok) { error.textContent = t.why[said.detail] ?? said.detail; error.hidden = false; return; }
    const wait = h("p", { role: "status" }, t.codeWait);
    const copier = h("button", { type: "button", className: "btn stone", onclick: () => copy(copier, said.code, t.codeCopy) }, t.codeCopy);
    box.replaceChildren(h("section", { className: "sheet" }, h("h2", {}, t.codeTitle), h("p", { className: "ticket" }, said.code),
      h("div", { className: "acts" }, copier, h("a", { className: "btn", href: said.address, target: "_blank", rel: "noopener" }, t.codeOpen)), wait, h("p", {}, h("small", {}, t.codeWarn))));
    let every = said.every;
    while (box.isConnected) {
      await new Promise((next) => setTimeout(next, every * 1000));
      if (!box.isConnected) return;
      const { state } = await send("/api/login/done");
      if (state === "in") { me = await (await fetch("/api/me")).json(); lookedAt = ""; return showPrivate(); }
      if (state === "slow") every += 5;
      if (state === "expired") { wait.textContent = t.codeOld; return; }
    }
  }
}
async function signedIn(box) {
  const list = h("div", { role: "status" }, t.reposWait);
  const place = h("div", {});
  const edit = h("div", {});
  const install = `https://github.com/apps/${me.app}/installations/new`;
  const pick = h("a", { className: "btn", href: install, target: "_blank", rel: "noopener" }, t.reposPick);
  const fail = h("p", { className: "error", role: "alert", hidden: true });
  const failed = (said) => { fail.textContent = t.why[said.detail] ?? said.detail ?? t.offline; fail.hidden = false; };
  let again = () => {};
  const leave = h("button", { type: "button", className: "btn stone", onclick: async () => {
    if (!confirm(t.leaveAsk)) return;
    const said = await send("/api/me", "DELETE");
    if (said.ok) { me = { ...me, login: "", key: false }; showPrivate(); } else failed(said);
  } }, t.leave);
  const makeKey = h("button", { type: "button", className: "btn", onclick: async () => {
    if (me.key && !confirm(t.keyAgain)) return;
    fail.hidden = true;
    const said = await send("/api/key");
    if (!said.ok) return failed(said);
    me.key = true;
    const words = t.askPrivate(location.origin, said.key);
    const copier = h("button", { type: "button", className: "btn", "aria-haspopup": "dialog", onclick: () => copySheet({ title: t.keySheet, steps: t.keySteps, text: words }) }, t.keyCopy);
    place.replaceChildren(h("p", { className: "ticket key" }, said.key), h("p", {}, t.keyOnce), copier);
  } }, me.key ? t.keyNew : t.keyMake);
  const dropKey = me.key ? h("button", { type: "button", className: "btn stone", onclick: async () => { const said = await send("/api/key", "DELETE"); if (said.ok) { me.key = false; showPrivate(); } else failed(said); } }, t.keyDrop) : null;
  box.replaceChildren(
    h("section", { className: "sheet" }, h("h2", {}, `${t.hello} ${me.login}`), list, edit, h("div", { className: "acts" }, pick, h("button", { type: "button", className: "btn stone", onclick: () => again() }, t.reposAgain))),
    h("section", { className: "sheet" }, h("h2", {}, t.keyTitle), h("p", {}, t.keyText), h("div", { className: "acts" }, makeKey, dropKey), place, fail),
    h("section", { className: "sheet" }, h("h2", {}, t.leaveTitle), h("p", {}, t.leaveText), leave));
  const how = h("details", { open: true }, h("summary", {}, bold(t.howTitle)), h("ol", {}, t.how.map((row) => h("li", {}, row))));
  list.after(how);
  async function ask() {
    const reply = await fetch("/api/repos").catch(() => null);
    const data = await reply?.json().catch(() => null);
    if (!box.isConnected) return;
    if (reply?.status === 401) { me.login = ""; showPrivate(); return; }
    if (!reply?.ok) { list.replaceChildren(h("p", {}, t.offline)); return; }
    const repos = data.repos;
    const places = data.places ?? [];
    if (repos.length) how.open = false;
    how.hidden = places.length > 0;
    pick.textContent = places.length ? t.reposOther : t.reposPick;
    pick.classList.toggle("stone", places.length > 0);
    edit.replaceChildren(...(places.length ? [h("p", {}, places.some((p) => p.all) ? t.reposAll : t.reposEdit), h("div", { className: "acts" }, places.map((p) => h("a", { className: "btn", href: p.address, target: "_blank", rel: "noopener" }, places.length > 1 ? `${t.reposChange}: ${p.login}` : t.reposChange)))] : []));
    list.replaceChildren(...(repos.length ? [h("p", {}, t.reposTap), h("ul", { className: "repos" }, repos.map((repo) => h("li", {}, h("button", { type: "button", onclick: () => { link = `https://github.com/${repo.name}`; store.set("link", link); go("/choose"); } }, bold(repo.name), h("span", { className: `stamp ${repo.private ? "review" : ""}` }, repo.private ? t.privateWord : t.publicWord)))))] : [h("p", {}, t.reposNone)]));
  }
  // The person goes to GitHub in another tab: when they come back, the list is already new.
  again = ask;
  const back = () => { if (!box.isConnected) document.removeEventListener("visibilitychange", back); else if (!document.hidden) ask(); };
  document.addEventListener("visibilitychange", back);
  await ask();
}

/* Moving around */
async function refresh() {
  try {
    const reply = await fetch("/api/mine");
    const data = await reply.json();
    if (reply.ok && Array.isArray(data.jobs)) mine = data; // an error page is not a list: keep the last one
  } catch { /* offline for a moment: keep the last one */ }
  const set = (id, n) => { $(id).textContent = n; $(id).hidden = !n; };
  set("#n-line", mine.jobs.filter(active).length);
  set("#n-answers", mine.jobs.filter((job) => !active(job)).length);
}
async function tick() {
  clearTimeout(timer);
  const path = location.pathname;
  await refresh();
  if (path !== location.pathname) return;
  if (path === "/line") {
    const ready = mine.jobs.find((job) => watching.has(job.id) && !active(job));
    watching.clear();
    mine.jobs.filter(active).forEach((job) => watching.add(job.id));
    if (ready) return go(`/r/${ready.id}`, true);
    showLine();
  } else watching.clear();
  if (path === "/answers") showAnswers();
  const id = path.match(/^\/r\/([\w-]+)$/)?.[1];
  if (id) {
    const reply = await fetch(`/api/audits/${id}`).catch(() => null);
    const job = reply?.ok ? await reply.json().catch(() => null) : reply?.status === 404 ? { state: "gone" } : null;
    if (path !== location.pathname) return;
    if (!job) { // the network failed, which says nothing about the report: ask again
      if (!drawn) message(t.offlineTitle, t.offline, "explorer");
      timer = setTimeout(tick, 8000);
      return;
    }
    if (active(job)) return go("/line", true);
    showReport(job);
    if (job.joined === false && !job.tired) timer = setTimeout(tick, 30000);
  }
  // Quick only while something moves. A resting jungle or a hidden tab does not need a question every two seconds.
  const pace = document.hidden ? 0 : mine.jobs.some((job) => job.state === "running") ? 2500 : mine.awake === false ? 30000 : mine.jobs.some(active) ? 6000 : path === "/line" ? 15000 : 0;
  if (pace) clearTimeout(timer), timer = setTimeout(tick, pace);
}
/* The words around the page: the menu and the foot. */
function frame() {
  t = TEXT[lang];
  document.documentElement.lang = lang;
  for (const node of document.querySelectorAll("[data-t]")) node.textContent = t[node.dataset.t];
  $("#lang").textContent = t.other;
  $("#lang").setAttribute("aria-label", t.otherLabel);
}
function route() {
  clearTimeout(timer);
  drawn = "";
  frame();
  const path = location.pathname;
  const name = { "/choose": t.chooseTitle, "/line": t.lineTitle, "/answers": t.answersTitle, "/rules": t.rulesTitle, "/private": t.privateTitle }[path];
  document.title = name ? `${name} · Hack Box Jungle` : "Hack Box Jungle";
  const here = path === "/line" ? "line" : path === "/answers" || path.startsWith("/r/") ? "answers" : path === "/rules" ? "rules" : "home";
  for (const node of document.querySelectorAll("[data-nav]")) node.dataset.nav === here ? node.setAttribute("aria-current", "page") : node.removeAttribute("aria-current");
  if (path === "/choose") choose(); else if (path === "/private") showPrivate(); else if (path === "/rules") rules(); else if (here === "home") home();
  tick();
}
function go(path, instead = false) { history[instead ? "replaceState" : "pushState"]({}, "", path); route(); scrollTo(0, 0); }

$("#lang").addEventListener("click", () => {
  lang = lang === "en" ? "es" : "en"; store.set("lang", lang);
  // A key or a code that is shown only once stays on the screen: only the frame changes until the person moves on.
  if ($(".ticket")) frame(); else route();
});
document.addEventListener("visibilitychange", () => { if (!document.hidden) tick(); });
document.addEventListener("click", (event) => {
  const a = event.target.closest("a[href^='/']");
  if (!a || event.metaKey || event.ctrlKey || /^\/(api|credits|llms)/.test(a.getAttribute("href"))) return;
  event.preventDefault();
  go(a.getAttribute("href"));
});
addEventListener("popstate", route);
if (matchMedia("(hover: hover) and (prefers-reduced-motion: no-preference)").matches) {
  addEventListener("pointermove", (event) => {
    const x = event.clientX / innerWidth - 0.5, y = event.clientY / innerHeight - 0.5;
    for (const node of document.querySelectorAll("[data-depth]")) node.style.translate = `${-x * node.dataset.depth}px ${-y * node.dataset.depth * 0.6}px`;
  }, { passive: true });
}
/* The cover needs nothing from the server, so it is there at once. The rest waits for the list of tools. */
const first = location.pathname;
if (first === "/" || first === "/rules") route();
await Promise.all([
  fetch("/api/me").then(async (reply) => { if (reply.ok) me = await reply.json(); }).catch(() => { /* this server has no accounts */ }),
  fetch("/api/packs").then(async (reply) => { packs = (await reply.json()).filter((pack) => pack.id in ANIMAL); }).catch(() => { packs = []; }),
]);
lookedAt = "";
route();
