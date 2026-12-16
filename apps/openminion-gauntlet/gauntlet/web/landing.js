/* Gauntlet landing: live data from /api/summary, Lenis + GSAP motion, canvas hero. */
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const fine = matchMedia("(pointer: fine)").matches;
  const ISSUE = (n) => `https://github.com/openminion/openminion/issues/${n}`;
  const COLORS = { pass: "#6ee7a8", fail: "#fb7185", error: "#fbbf24", skip: "#5d5870" };
  const hasGsap = () => typeof window.gsap !== "undefined" && typeof window.ScrollTrigger !== "undefined";

  /* ---------- intro ---------- */
  const start = () => setTimeout(() => document.body.classList.add("ready"), 30);
  if (document.readyState === "complete") start(); else addEventListener("load", start);
  setTimeout(start, 1200); // never hold the page behind the curtain

  /* ---------- smooth scroll ---------- */
  let lenis = null;
  if (!reduced && window.Lenis) {
    lenis = new Lenis({ duration: 1.15, easing: (t) => Math.min(1, 1.001 - Math.pow(2, -10 * t)), smoothWheel: true });
    if (hasGsap()) {
      lenis.on("scroll", ScrollTrigger.update);
      gsap.ticker.add((t) => lenis.raf(t * 1000));
      gsap.ticker.lagSmoothing(0);
    } else {
      const raf = (t) => { lenis.raf(t); requestAnimationFrame(raf); };
      requestAnimationFrame(raf);
    }
  }
  const scrollTo = (target) => {
    const el = typeof target === "string" ? $(target) : target;
    if (!el) return;
    if (lenis) lenis.scrollTo(el, { offset: el.id === "top" ? 0 : -20, duration: 1.4 });
    else el.scrollIntoView({ behavior: reduced ? "auto" : "smooth" });
  };
  document.addEventListener("click", (e) => {
    const a = e.target.closest("a[data-scroll]");
    if (a) { e.preventDefault(); scrollTo(a.getAttribute("href")); history.replaceState(null, "", a.getAttribute("href")); return; }
    const leave = e.target.closest("a[data-leave]");
    if (leave && !e.metaKey && !e.ctrlKey && !e.shiftKey && e.button === 0) {
      e.preventDefault();
      document.body.classList.add("leaving");
      setTimeout(() => (location.href = leave.href), reduced ? 0 : 380);
    }
  });
  addEventListener("pageshow", (e) => { if (e.persisted) document.body.classList.remove("leaving"); });

  /* ---------- nav: dark after hero, sliding indicator ---------- */
  const nav = $("#nav"), pill = $("#nav-pill"), ind = $("#nav-ind");
  const moveInd = (a) => {
    if (!a || !ind) return;
    ind.style.width = `${a.offsetWidth}px`;
    ind.style.transform = `translateX(${a.offsetLeft}px)`;
    $$("a", pill).forEach((x) => x.classList.toggle("on", x === a));
  };
  let current = "top";
  const spy = () => {
    const y = innerHeight * 0.38;
    let id = "top";
    for (const s of $$("[data-section]")) if (s.getBoundingClientRect().top < y) id = s.dataset.section;
    if (id !== current) { current = id; moveInd($(`a[data-spy="${id}"]`, pill)); }
    nav.classList.toggle("dark", scrollY > innerHeight * 0.72);
  };
  addEventListener("scroll", spy, { passive: true });
  addEventListener("resize", () => moveInd($("a.on", pill)));
  requestAnimationFrame(() => { moveInd($('a[data-spy="top"]', pill)); spy(); });
  $$("a", pill).forEach((a) => {
    a.addEventListener("mouseenter", () => { ind.style.width = `${a.offsetWidth}px`; ind.style.transform = `translateX(${a.offsetLeft}px)`; });
  });
  pill.addEventListener("mouseleave", () => moveInd($("a.on", pill)));

  /* ---------- pointer: glow, magnetic, spotlight, tilt ---------- */
  const glow = $("#cursor-glow");
  if (fine && !reduced) {
    document.body.classList.add("has-pointer");
    let gx = innerWidth / 2, gy = innerHeight / 2, tx = gx, ty = gy;
    addEventListener("pointermove", (e) => { tx = e.clientX; ty = e.clientY; }, { passive: true });
    const loop = () => { gx += (tx - gx) * 0.12; gy += (ty - gy) * 0.12; glow.style.transform = `translate(${gx}px, ${gy}px)`; requestAnimationFrame(loop); };
    loop();
  }
  const bindPointer = (root = document) => {
    if (!fine || reduced) return;
    $$(".magnetic", root).forEach((b) => {
      if (b.dataset.mag) return; b.dataset.mag = 1;
      b.addEventListener("pointermove", (e) => {
        const r = b.getBoundingClientRect();
        b.style.transform = `translate(${(e.clientX - r.left - r.width / 2) * 0.25}px, ${(e.clientY - r.top - r.height / 2) * 0.35}px)`;
      });
      b.addEventListener("pointerleave", () => (b.style.transform = ""));
    });
    $$(".tcard, .fcard", root).forEach((c) => {
      if (c.dataset.spot) return; c.dataset.spot = 1;
      c.addEventListener("pointermove", (e) => {
        const r = c.getBoundingClientRect();
        c.style.setProperty("--mx", `${e.clientX - r.left}px`); c.style.setProperty("--my", `${e.clientY - r.top}px`);
      });
    });
    $$(".tilt", root).forEach((c) => {
      if (c.dataset.tilt) return; c.dataset.tilt = 1;
      c.addEventListener("pointermove", (e) => {
        const r = c.getBoundingClientRect();
        const x = (e.clientX - r.left) / r.width - 0.5, y = (e.clientY - r.top) / r.height - 0.5;
        c.style.transform = `rotateY(${x * 7}deg) rotateX(${-y * 7}deg) translateZ(0)`;
      });
      c.addEventListener("pointerleave", () => (c.style.transform = ""));
    });
  };
  bindPointer();

  // trio: highlighted card follows the pointer, like a segmented control
  const trio = $$("#trio .tcard");
  trio.forEach((c) => c.addEventListener("mouseenter", () => trio.forEach((x) => x.classList.toggle("on", x === c))));
  $("#trio")?.addEventListener("mouseleave", () => trio.forEach((x, i) => x.classList.toggle("on", i === 1)));

  /* ---------- reveal ---------- */
  const io = new IntersectionObserver((entries) => {
    for (const e of entries) {
      if (!e.isIntersecting) continue;
      e.target.classList.add("in");
      e.target.dispatchEvent(new CustomEvent("reveal"));
      io.unobserve(e.target);
    }
  }, { threshold: 0.14, rootMargin: "0px 0px -6% 0px" });
  const observe = (root = document) => {
    const groups = new Map();
    $$("[data-reveal]:not(.in)", root).forEach((el) => {
      const p = el.parentElement;
      const i = groups.get(p) || 0; groups.set(p, i + 1);
      if (!el.style.getPropertyValue("--d")) el.style.setProperty("--d", `${Math.min(i, 6) * 0.08}s`);
      io.observe(el);
    });
  };
  observe();
  const onReveal = (el, fn) => { if (!el) return; if (el.classList.contains("in")) fn(); else el.addEventListener("reveal", fn, { once: true }); };

  /* ---------- text scramble (dot-matrix boot) ---------- */
  const GLYPHS = "01#$%&*+=<>?/\\|8SX";
  function scramble(el, text, ms = 900) {
    if (reduced) { el.textContent = text; return; }
    const from = el.textContent, len = Math.max(from.length, text.length), t0 = performance.now();
    const step = (t) => {
      const p = Math.min(1, (t - t0) / ms);
      let out = "";
      for (let i = 0; i < len; i++) {
        const settle = (i / len) * 0.7 + 0.3;
        if (p >= settle) out += text[i] ?? "";
        else if (p > settle - 0.35) out += text[i] === " " ? " " : GLYPHS[(Math.random() * GLYPHS.length) | 0];
        else out += from[i] ?? "";
      }
      el.textContent = out;
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }
  $$("[data-scramble]").forEach((el) => { const t = el.textContent; el.textContent = t.replace(/\S/g, " "); setTimeout(() => scramble(el, t, 1100), 250); });
  const words = ["Cortensor?", "Groq?", "Gemini?", "Gemma 4?", "a free tier?"];
  const rot = $("#rotator");
  if (rot) {
    const t = rot.textContent; rot.textContent = t.replace(/\S/g, " "); setTimeout(() => scramble(rot, t, 900), 650);
    let wi = 0;
    if (!reduced) setInterval(() => { wi = (wi + 1) % words.length; scramble(rot, words[wi], 700); }, 3000);
  }

  /* ---------- hero ASCII field ---------- */
  const canvas = $("#ascii");
  if (canvas) {
    const ctx = canvas.getContext("2d");
    const SET = "0 8 $ S # 0 0 8 $ S % & 0 X 8 # $ 0 S".split(" ");
    let W = 0, H = 0, cols = 0, rows = 0, cw = 15, ch = 20, cells = [], dpr = 1;
    const mouse = { x: -999, y: -999 };
    let visible = true;
    const resize = () => {
      dpr = Math.min(devicePixelRatio || 1, 1.6);
      W = canvas.clientWidth; H = canvas.clientHeight;
      canvas.width = W * dpr; canvas.height = H * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      cw = W < 700 ? 12 : 15; ch = cw * 1.35;
      cols = Math.ceil(W / cw); rows = Math.ceil((H * 0.62) / ch);
      cells = Array.from({ length: cols * rows }, (_, i) => {
        const r = (i / cols) | 0;
        const density = 1 - r / rows; // fewer glyphs lower down
        return { c: SET[(Math.random() * SET.length) | 0], on: Math.random() < 0.18 + density * 0.55, a: Math.random(), drift: Math.random() };
      });
    };
    resize(); addEventListener("resize", resize);
    canvas.parentElement.addEventListener("pointermove", (e) => { const r = canvas.getBoundingClientRect(); mouse.x = e.clientX - r.left; mouse.y = e.clientY - r.top; }, { passive: true });
    canvas.parentElement.addEventListener("pointerleave", () => { mouse.x = mouse.y = -999; });
    new IntersectionObserver(([e]) => (visible = e.isIntersecting)).observe(canvas);
    let frame = 0;
    const draw = () => {
      requestAnimationFrame(draw);
      if (!visible) return;
      frame++;
      if (reduced && frame > 1) return;
      ctx.clearRect(0, 0, W, H);
      ctx.font = `600 ${cw * 0.95}px "JetBrains Mono", monospace`;
      ctx.textBaseline = "top";
      const t = frame * 0.012;
      for (let r = 0; r < rows; r++) {
        const fade = Math.pow(1 - r / rows, 1.2);
        for (let c = 0; c < cols; c++) {
          const cell = cells[r * cols + c];
          const x = c * cw, y = r * ch;
          const dx = x - mouse.x, dy = y - mouse.y, d = Math.sqrt(dx * dx + dy * dy);
          const near = d < 150 ? 1 - d / 150 : 0;
          if (Math.random() < 0.004 + near * 0.08) cell.c = SET[(Math.random() * SET.length) | 0];
          if (!cell.on && near < 0.25) continue;
          const wave = 0.5 + 0.5 * Math.sin(t * 2 + c * 0.18 + r * 0.32 + cell.drift * 6);
          const alpha = Math.min(1, (0.22 + wave * 0.45) * fade + near * 0.9);
          ctx.fillStyle = near > 0.05 ? `rgba(255,255,255,${alpha})` : `rgba(255,255,255,${alpha * 0.82})`;
          ctx.fillText(near > 0.55 && cell.drift > 0.6 ? (cell.drift > 0.8 ? "✓" : "×") : cell.c, x + (near ? -dx * near * 0.08 : 0), y + (near ? -dy * near * 0.08 : 0));
        }
      }
    };
    draw();
  }

  /* ---------- dune parallax ---------- */
  const dune = $("#dune");
  if (dune && fine && !reduced) {
    let px = 0, py = 0, cx = 0, cy = 0;
    $(".hero").addEventListener("pointermove", (e) => { px = (e.clientX / innerWidth - 0.5); py = (e.clientY / innerHeight - 0.5); }, { passive: true });
    const loop = () => {
      cx += (px - cx) * 0.05; cy += (py - cy) * 0.05;
      const s = Math.min(scrollY, innerHeight);
      dune.style.transform = `translate(calc(-50% + ${cx * -30}px), calc(-50% + ${cy * -18 + s * 0.25}px)) scale(${1 + s / innerHeight * 0.12})`;
      requestAnimationFrame(loop);
    };
    loop();
  }

  /* ---------- scroll-linked motion (GSAP) ---------- */
  const initScroll = () => {
    if (!hasGsap() || reduced) {
      $$(".beam").forEach((b) => (b.style.strokeDashoffset = 0));
      $("#pipe-fill") && ($("#pipe-fill").style.strokeDashoffset = 0);
      $$(".node").forEach((n) => n.classList.add("lit"));
      return;
    }
    gsap.registerPlugin(ScrollTrigger);
    gsap.to(".hero-inner", { yPercent: -18, opacity: 0.15, ease: "none", scrollTrigger: { trigger: ".hero", start: "top top", end: "bottom top", scrub: true } });
    gsap.to(".hero-stats", { y: -40, opacity: 0, ease: "none", scrollTrigger: { trigger: ".hero", start: "60% top", end: "bottom top", scrub: true } });
    gsap.to(".beam", { strokeDashoffset: 0, ease: "none", stagger: 0.08, scrollTrigger: { trigger: ".meet", start: "top 85%", end: "top 10%", scrub: 1 } });
    gsap.fromTo("#emblem", { scale: 0.7, opacity: 0, rotate: -12 }, { scale: 1, opacity: 1, rotate: 0, ease: "power3.out", scrollTrigger: { trigger: ".meet", start: "top 75%", end: "top 25%", scrub: 1 } });
    gsap.fromTo("#term-card", { rotateX: 14, y: 60 }, { rotateX: 0, y: 0, ease: "none", scrollTrigger: { trigger: "#stage", start: "top bottom", end: "center center", scrub: 1 } });
    gsap.fromTo(".f1", { y: 60 }, { y: -30, ease: "none", scrollTrigger: { trigger: "#stage", start: "top bottom", end: "bottom top", scrub: true } });
    gsap.fromTo(".f2", { y: -20 }, { y: 50, ease: "none", scrollTrigger: { trigger: "#stage", start: "top bottom", end: "bottom top", scrub: true } });
    const nodes = $$(".node");
    ScrollTrigger.create({
      trigger: "#pipe", start: "top 75%", end: "bottom 45%", scrub: 0.6,
      onUpdate: (st) => {
        $("#pipe-fill").style.strokeDashoffset = String(1000 - st.progress * 1000);
        nodes.forEach((n, i) => n.classList.toggle("lit", st.progress >= i / nodes.length + 0.02));
      },
    });
    gsap.fromTo(".vbeams i.l", { rotate: 4, opacity: 0 }, { rotate: 24, opacity: 1, ease: "none", scrollTrigger: { trigger: ".cta", start: "top 90%", end: "center 60%", scrub: 1 } });
    gsap.fromTo(".vbeams i.r", { rotate: -4, opacity: 0 }, { rotate: -24, opacity: 1, ease: "none", scrollTrigger: { trigger: ".cta", start: "top 90%", end: "center 60%", scrub: 1 } });
  };
  if (document.readyState === "complete") initScroll(); else addEventListener("load", initScroll);

  /* ---------- count up ---------- */
  function countUp(el, to, ms = 1400, fmt = (v) => Math.round(v).toLocaleString()) {
    to = Number(to) || 0;
    if (reduced) { el.textContent = fmt(to); return; }
    const t0 = performance.now();
    const tick = (t) => {
      const p = Math.min(1, (t - t0) / ms), e = 1 - Math.pow(1 - p, 4);
      el.textContent = fmt(to * e);
      if (p < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }

  /* ---------- data ---------- */
  const FALLBACK_TERM = [
    ["execution.basic_turn", "pass", "Turn completed", 1840],
    ["execution.turn_deadline", "pass", "TurnTimeoutError after 4.1s", 4100],
    ["models.exact_instruction", "pass", "Canary returned exactly", 8700],
    ["models.clean_text", "fail", "Text starts with 'openminion: '", 6200],
    ["tools.forced_typo_signal", "fail", "forced_tools=['lookpu'] ran with no warning", 210],
    ["tools.min_scope_validation", "fail", "min_scope='READ_0NLY' accepted silently", 40],
    ["memory.bundle_rejects_malformed", "fail", "Malformed bundle loaded without an error", 30],
    ["execution.prompt_budget", "fail", "No-tool turn: 44,797 bytes (8 tools)", 8000],
  ];

  fetch("/api/summary").then((r) => (r.ok ? r.json() : Promise.reject(r.status))).then(render).catch(() => render(null));

  function render(s) {
    const targets = s?.targets || [];
    const withRuns = targets.filter((t) => t.latest);
    const done = (t) => (t.latest.counts.pass || 0) + (t.latest.counts.fail || 0);
    const real = withRuns.find((t) => t.id === "cortensor-portal") || withRuns.filter((t) => t.network !== "offline").sort((a, b) => done(b) - done(a))[0] || withRuns[0];
    const stats = {
      probe_count: s?.probe_count ?? 36,
      blocks: s?.blocks?.length ?? 10,
      known_issue_count: s?.known_issue_count ?? 352,
      models: targets.filter((t) => t.network !== "offline").length || 6,
    };
    $$("[data-count]").forEach((el) => {
      const v = stats[el.dataset.count];
      if (el.closest(".hero-stats")) setTimeout(() => countUp(el, v, 1600), 900); else el.textContent = v;
    });
    if (real?.latest) {
      onReveal($("#stage"), () => countUp($("#fc-rate-v"), real.latest.pass_rate, 1400, (v) => `${Math.round(v)}%`));
      $("#fc-rate-s").textContent = `${real.label} · ${real.model}`;
    }
    const known = (s?.findings || []).find((f) => f.classification === "known_issue" && f.duplicate_of);
    if (known) { $("#fc-verdict").textContent = `known_issue → #${known.duplicate_of}`; $("#bs-c").textContent = known.duplicate_of; }
    buildStrip(targets);
    runTerminal(real);
    buildTabs(s);
    buildFindings(s);
    buildBudget(s);
    buildRings(targets);
    observe();
    bindPointer();
  }

  function buildStrip(targets) {
    const names = targets.length ? targets.map((t) => [t.label, t.model]) : [["Cortensor Portal", "oss-20b"], ["Groq", "gpt-oss-20b"], ["Gemini", "3.5 Flash-Lite"], ["Gemma 4", "31B"]];
    const dots = ["#c4b5fd", "#f0abfc", "#f6a07a", "#6ee7a8", "#7dd3fc", "#fbbf24", "#a3a3a3"];
    const html = names.map(([l, m], i) => `<span><i style="background:${dots[i % dots.length]}"></i>${esc(l)} <small style="color:#5d5870;font-weight:500;font-family:var(--mono);font-size:13px">${esc(m)}</small></span>`).join("");
    $("#strip").innerHTML = html + html + html;
  }

  /* ---------- terminal replay ---------- */
  function runTerminal(target) {
    const term = $("#term");
    const rows = target?.latest?.results?.filter((r) => r.status !== "skip").map((r) => [r.probe_id, r.status, r.detail, r.latency_ms]) || FALLBACK_TERM;
    const label = target ? `gauntlet run --target ${target.id}` : "gauntlet run --target groq";
    $("#term-title").textContent = label;
    const counts = { pass: 0, fail: 0, error: 0 };
    let i = 0, timer = null, running = false;
    const line = (html) => {
      const d = document.createElement("div"); d.className = "ln"; d.innerHTML = html;
      term.appendChild(d);
      while (term.children.length > 17) term.removeChild(term.firstChild);
    };
    const caret = () => { $$(".caret", term).forEach((c) => c.remove()); term.lastChild?.insertAdjacentHTML("beforeend", ' <span class="caret"></span>'); };
    const update = () => {
      $("#term-counts").innerHTML = `<b class="p">${counts.pass}</b> pass <b class="f">${counts.fail}</b> fail <b class="e">${counts.error}</b> error`;
      $("#term-bar").style.width = `${(i / rows.length) * 100}%`;
    };
    const reset = () => {
      term.innerHTML = ""; i = 0; counts.pass = counts.fail = counts.error = 0;
      line(`<span class="dim">$</span> ${esc(label)}`);
      line(`<span class="dim">openminion ${esc(target?.latest?.openminion_version || "0.1.26")} · ${esc(target?.model || "openai/gpt-oss-20b")} · ${rows.length} probes</span>`);
      update();
    };
    const tag = { pass: '<span class="ok">PASS </span>', fail: '<span class="bad">FAIL </span>', error: '<span class="warn">ERROR</span>' };
    const step = () => {
      if (!running) return;
      if (i >= rows.length) {
        line(`<span class="acc">run done:</span> ${counts.pass} pass, ${counts.fail} fail, ${counts.error} error <span class="dim">· triage queued</span>`);
        caret(); update();
        timer = setTimeout(() => { reset(); timer = setTimeout(step, 700); }, 5200);
        return;
      }
      const [id, status, detail, ms] = rows[i++];
      counts[status] = (counts[status] || 0) + 1;
      const secs = ms ? `${(ms / 1000).toFixed(1)}s`.padStart(6, " ") : "";
      line(`${tag[status] || tag.error} <span>${esc(id.padEnd(32, " "))}</span><span class="dim">${esc(secs)}</span>  <span class="dim">${esc(String(detail || "").slice(0, 52))}</span>`);
      caret(); update();
      timer = setTimeout(step, 420 + Math.random() * 380);
    };
    reset();
    if (reduced) { running = true; while (i < rows.length) step(); return; }
    new IntersectionObserver(([e]) => {
      if (e.isIntersecting && !running) { running = true; timer = setTimeout(step, 400); }
      else if (!e.isIntersecting && running) { running = false; clearTimeout(timer); }
    }, { threshold: 0.2 }).observe(term);
  }

  /* ---------- block tabs ---------- */
  function buildTabs(s) {
    const tabs = $("#block-tabs"), panel = $("#block-panel"), tind = $("#tab-ind");
    const probes = s?.probes || [];
    if (!probes.length) { panel.innerHTML = `<div class="prow"><div><h4>Probe list loads from the dashboard data.</h4><div class="pid">Run gauntlet serve, or open the live site.</div></div></div>`; return; }
    const byBlock = {};
    probes.forEach((p) => (byBlock[p.block] ||= []).push(p));
    const statusFor = {};
    for (const t of s.targets) for (const r of t.latest?.results || []) (statusFor[r.probe_id] ||= []).push({ t: t.label, status: r.status });
    tabs.insertAdjacentHTML("beforeend", s.blocks.map((b, i) => `<button class="tab${i ? "" : " on"}" role="tab" data-b="${esc(b)}">${esc(b)} <span class="tc">${(byBlock[b] || []).length}</span></button>`).join(""));
    const place = (btn) => {
      tind.style.width = `${btn.offsetWidth}px`; tind.style.height = `${btn.offsetHeight}px`;
      tind.style.transform = `translate(${btn.offsetLeft}px, ${btn.offsetTop}px)`;
    };
    const show = (b) => {
      const btn = $(`.tab[data-b="${CSS.escape(b)}"]`, tabs);
      $$(".tab", tabs).forEach((t) => t.classList.toggle("on", t === btn));
      place(btn);
      panel.innerHTML = (byBlock[b] || []).map((p, i) => `
        <div class="prow" style="animation-delay:${i * 70}ms">
          <div><h4>${esc(p.title)}</h4><div class="pid">${esc(p.id)}${p.related_issues?.length ? ` · ${p.related_issues.map((n) => `<a href="${ISSUE(n)}" target="_blank" rel="noopener">#${n}</a>`).join(" ")}` : ""}</div></div>
          <div class="exp">${esc(p.expect)}</div>
          <div class="st">${(statusFor[p.id] || []).filter((x) => x.status !== "skip").map((x) => `<span class="chip ${esc(x.status)}" title="${esc(x.t)}: ${esc(x.status)}">${esc(x.t)}</span>`).join("") || `<span class="chip skip">${p.needs_model ? "needs a model" : "offline"}</span>`}</div>
        </div>`).join("");
    };
    tabs.addEventListener("click", (e) => { const b = e.target.closest(".tab"); if (b) show(b.dataset.b); });
    addEventListener("resize", () => { const on = $(".tab.on", tabs); if (on) place(on); });
    show(s.blocks[0]);
    onReveal(tabs, () => setTimeout(() => place($(".tab.on", tabs)), 60));
  }

  /* ---------- findings ---------- */
  function buildFindings(s) {
    const seen = new Set(), cards = [];
    const order = (s?.targets || []).slice().sort((a, b) => (a.network === "offline") - (b.network === "offline"));
    for (const t of order) for (const r of t.latest?.results || []) {
      if (r.status !== "fail" || seen.has(r.probe_id)) continue;
      seen.add(r.probe_id); cards.push({ ...r, target: t.label });
    }
    const probes = Object.fromEntries((s?.probes || []).map((p) => [p.id, p]));
    $("#finding-grid").innerHTML = cards.slice(0, 9).map((c) => {
      const p = probes[c.probe_id] || {};
      const issues = (c.related_issues?.length ? c.related_issues : p.related_issues) || [];
      return `<article class="fcard" data-reveal>
        <div class="ftop"><span class="blk">${esc(c.block)}</span><span class="chip fail">fail</span></div>
        <h3>${esc(c.title)}</h3>
        <p>${esc(p.expect || "")}</p>
        <div class="ev" title="${esc(c.detail)}">${esc(c.detail)}</div>
        <div class="flinks"><span>${esc(c.target)}</span>${issues.length ? `<a href="${ISSUE(issues[0])}" target="_blank" rel="noopener">#${issues[0]} →</a>` : `<a href="/app#/probes" data-leave>evidence →</a>`}</div>
      </article>`;
    }).join("");
  }

  function buildBudget(s) {
    let bare = 44797, lean = 11143;
    for (const t of s?.targets || []) for (const r of t.latest?.results || []) {
      if (r.probe_id !== "execution.prompt_budget") continue;
      const m = String(r.detail).match(/([\d,]+) bytes.*?([\d,]+) bytes/);
      if (m) { bare = +m[1].replace(/,/g, ""); lean = +m[2].replace(/,/g, ""); }
    }
    $("#bs-a").textContent = bare.toLocaleString();
    $("#budget-lean-t").textContent = `${lean.toLocaleString()} bytes`;
    $("#bar-bare-l").textContent = `${(bare / 1000).toFixed(1)} KB`;
    $("#bar-lean-l").textContent = `${(lean / 1000).toFixed(1)} KB`;
    onReveal($("#budget"), () => {
      countUp($("#budget-bare"), bare, 1800);
      const max = Math.max(bare, 32000) * 1.05;
      $("#bar-bare").style.width = `${(bare / max) * 100}%`;
      $("#bar-lean").style.width = `${(lean / max) * 100}%`;
      $("#bar-cap").style.width = `${(32000 / max) * 100}%`;
    });
    onReveal($("#big-stats .bs"), () => countUp($("#bs-a"), bare, 1600));
  }

  function ring(pct, color) {
    const r = 46, c = 2 * Math.PI * r;
    return `<svg class="ring-svg" width="124" height="124" viewBox="0 0 120 120">
      <circle cx="60" cy="60" r="${r}" fill="none" stroke="rgba(255,255,255,.07)" stroke-width="10"/>
      ${pct == null ? "" : `<circle class="val" cx="60" cy="60" r="${r}" fill="none" stroke="${color}" stroke-width="10" stroke-linecap="round"
        stroke-dasharray="0 ${c}" data-to="${((pct || 0) / 100) * c} ${c}" transform="rotate(-90 60 60)" style="filter:drop-shadow(0 0 8px ${color}88)"/>`}
      <text x="60" y="67" text-anchor="middle" font-size="22" font-weight="600" fill="#fff" font-family="Inter">${pct == null ? "–" : pct + "%"}</text></svg>`;
  }
  function buildRings(targets) {
    const pick = ["cortensor-portal", "groq", "gemini", "gemma"].map((id) => targets.find((t) => t.id === id)).filter(Boolean);
    const el = $("#rings");
    const list = pick.length ? pick : [{ label: "Cortensor Portal", model: "oss-20b" }, { label: "Groq", model: "openai/gpt-oss-20b" }];
    el.innerHTML = list.map((t, i) => {
      const L = t.latest;
      const sub = L ? `${L.counts.pass || 0} pass · ${L.counts.fail || 0} fail · ${L.counts.error || 0} error` : "waiting for an API key";
      return `<div class="ring-card" data-reveal>${ring(L ? L.pass_rate : null, ["#c4b5fd", "#f0abfc", "#7dd3fc", "#f6a07a"][i % 4])}<h4>${esc(t.label)}</h4><div class="rm">${esc(t.model)}</div><div class="rs">${esc(sub)}</div></div>`;
    }).join("");
    $$(".ring-card", el).forEach((card) => onReveal(card, () => setTimeout(() => { const v = $("circle.val", card); if (v) v.setAttribute("stroke-dasharray", v.dataset.to); }, 200)));
    observe(el);
  }

  /* ---------- approval demo ---------- */
  const res = $("#ask-res");
  $("#ask-yes")?.addEventListener("click", () => { res.textContent = "Allowed once. The draft is saved to reports/drafts/ and shows up under Findings."; });
  $("#ask-no")?.addEventListener("click", () => { res.textContent = "Denied. Nothing is written, and the finding stays pending."; });

  /* ---------- copy ---------- */
  $("#copy-cmd")?.addEventListener("click", async () => {
    const label = $("#copy-label");
    try { await navigator.clipboard.writeText($("#cmd").textContent); label.textContent = "Copied"; label.classList.add("done"); }
    catch { label.textContent = "Select it"; }
    setTimeout(() => { label.textContent = "Copy"; label.classList.remove("done"); }, 1800);
  });
})();
