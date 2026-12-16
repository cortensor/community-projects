(() => {
  "use strict";

  const TOKEN =
    (document.querySelector('meta[name="pl-token"]') || {}).content || "";

  const GATE_REASON_TEXT = {
    due_unverified:
      "Proposed due date has no matching calendar/relative expression in the quote.",
    due_unresolvable:
      "Quote contains only a vague timeframe (e.g., Q4/soon) that cannot resolve deterministically.",
    due_contradicts_quote:
      "Proposed due date contradicts the explicit date written inside the quote.",
    quote_not_in_note:
      "Source quote does not appear verbatim in the note text (blocked as ungrounded).",
    quote_too_short:
      "Source quote is too brief (< 3 words or < 15 chars) to anchor safely.",
    due_is_prior_date:
      "Move operation cites the superseded prior date instead of the new target date.",
    new_without_due:
      "Grounding proved the quote exists, but dateless remarks hold for human confirmation.",
    closed_commitment:
      "Target commitment is already closed in the ledger and requires human override.",
    ref_subject_mismatch:
      "Quote keywords do not match the referenced commitment subject.",
    unknown_ref:
      "Referenced commitment ID does not exist in the folded ledger.",
    noop_move:
      "Move proposes the same target date already stored in the ledger.",
    conflicting_ops_in_note:
      "Multiple moves in the same note assign different target dates to this commitment.",
    duplicate_op:
      "Duplicate operation within the same note was skipped.",
    subject_collision:
      "Subject matches an existing open commitment; review whether to move instead of creating new.",
    new_commitment: "Grounded new commitment ready to append.",
    grounded: "Verified verbatim quote and matching date expression.",
    valid_move: "Grounded move validated against current open commitment.",
    valid_restate: "Grounded restatement recorded for drift detection.",
    valid_done: "Grounded completion verified.",
    valid_drop: "Grounded cancellation verified.",
  };

  const state = {
    view: "register",
    mode: "offline",
    asOf: "2026-12-16",
    data: null,
    selectedCid: null,
    activeNoteId: null,
    activeQuote: null,
    evidenceExpanded: false,
    activePending: null,
    renderedApprovalId: null,
    nudgeReceipts: {},
    selectedFixtureId: 1,
    gatePreviewData: null,
    selectedGateIdx: 0,
    handoverData: null,
    attrData: null,
    busy: false,
  };

  const el = {
    ledgerTelemetry: document.getElementById("ledgerTelemetry"),
    chainBadge: document.getElementById("chainBadge"),
    asOfPrevBtn: document.getElementById("asOfPrevBtn"),
    asOfInput: document.getElementById("asOfInput"),
    asOfNextBtn: document.getElementById("asOfNextBtn"),
    modeSelect: document.getElementById("modeSelect"),
    geminiOption: document.getElementById("geminiOption"),
    ingestBtn: document.getElementById("ingestBtn"),
    resetBtn: document.getElementById("resetBtn"),
    themeToggle: document.getElementById("themeToggle"),
    jobStatusPill: document.getElementById("jobStatusPill"),
    errorBanner: document.getElementById("errorBanner"),
    errorBannerText: document.getElementById("errorBannerText"),
    errorDismissBtn: document.getElementById("errorDismissBtn"),
    ingestTraceBar: document.getElementById("ingestTraceBar"),
    ingestTraceSummary: document.getElementById("ingestTraceSummary"),
    ingestTraceItems: document.getElementById("ingestTraceItems"),
    closeIngestTraceBtn: document.getElementById("closeIngestTraceBtn"),
    registerCounts: document.getElementById("registerCounts"),
    registerBody: document.getElementById("registerBody"),
    outboxCount: document.getElementById("outboxCount"),
    outboxList: document.getElementById("outboxList"),
    inspectorPane: document.getElementById("inspectorPane"),
    inspectorEmpty: document.getElementById("inspectorEmpty"),
    inspectorContent: document.getElementById("inspectorContent"),
    inspSeverityBadge: document.getElementById("inspSeverityBadge"),
    inspCid: document.getElementById("inspCid"),
    inspSubject: document.getElementById("inspSubject"),
    inspOwner: document.getElementById("inspOwner"),
    inspStatus: document.getElementById("inspStatus"),
    pendingGateSlot: document.getElementById("pendingGateSlot"),
    inspRedline: document.getElementById("inspRedline"),
    inspTimeline: document.getElementById("inspTimeline"),
    inspEvidence: document.getElementById("inspEvidence"),
    evidenceDisclosureBtn: document.getElementById("evidenceDisclosureBtn"),
    noteIntegrityBadge: document.getElementById("noteIntegrityBadge"),
    sourceNoteMeta: document.getElementById("sourceNoteMeta"),
    sourceNoteLines: document.getElementById("sourceNoteLines"),
    draftNudgeBtn: document.getElementById("draftNudgeBtn"),
    nudgeGateArea: document.getElementById("nudgeGateArea"),
    askForm: document.getElementById("askForm"),
    askInput: document.getElementById("askInput"),
    askBtn: document.getElementById("askBtn"),
    askResultBox: document.getElementById("askResultBox"),
    askModeBadge: document.getElementById("askModeBadge"),
    askTraceCount: document.getElementById("askTraceCount"),
    askTraceChips: document.getElementById("askTraceChips"),
    askAnswerBody: document.getElementById("askAnswerBody"),
    askUnparsedDetails: document.getElementById("askUnparsedDetails"),
    askUnparsedRaw: document.getElementById("askUnparsedRaw"),
    fixtureButtons: document.getElementById("fixtureButtons"),
    gateDatePrevBtn: document.getElementById("gateDatePrevBtn"),
    gateDateInput: document.getElementById("gateDateInput"),
    gateDateNextBtn: document.getElementById("gateDateNextBtn"),
    gateNoteInput: document.getElementById("gateNoteInput"),
    gateOpsInput: document.getElementById("gateOpsInput"),
    runGatePreviewBtn: document.getElementById("runGatePreviewBtn"),
    gateSummaryLine: document.getElementById("gateSummaryLine"),
    gateVerdictBanner: document.getElementById("gateVerdictBanner"),
    gatePlanBody: document.getElementById("gatePlanBody"),
    gateNotePreview: document.getElementById("gateNotePreview"),
    gateLogCount: document.getElementById("gateLogCount"),
    ledgerGateLog: document.getElementById("ledgerGateLog"),
    runHandoverBtn: document.getElementById("runHandoverBtn"),
    handoverStrip: document.getElementById("handoverStrip"),
    injectFaultToggle: document.getElementById("injectFaultToggle"),
    runAttrBtn: document.getElementById("runAttrBtn"),
    attrEmpty: document.getElementById("attrEmpty"),
    attrWrap: document.getElementById("attrWrap"),
    attrMetaLine: document.getElementById("attrMetaLine"),
    attrBody: document.getElementById("attrBody"),
    findingsBody: document.getElementById("findingsBody"),
  };

  function node(tag, cls, text) {
    const elem = document.createElement(tag);
    if (cls) elem.className = cls;
    if (text !== undefined && text !== null) elem.textContent = String(text);
    return elem;
  }

  function clear(elem) {
    while (elem.firstChild) elem.removeChild(elem.firstChild);
  }

  function showError(msg) {
    if (!msg) {
      el.errorBanner.hidden = true;
      el.errorBannerText.textContent = "";
      return;
    }
    el.errorBannerText.textContent = msg;
    el.errorBanner.hidden = false;
  }

  function setJobPill(statusText, tone) {
    el.jobStatusPill.textContent = "job: " + statusText;
    el.jobStatusPill.className = "job-pill mono" + (tone ? " " + tone : "");
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    el.themeToggle.textContent = theme === "dark" ? "Light" : "Dark";
    try {
      window.localStorage.setItem("pl-v2-theme", theme);
    } catch (_) {}
  }

  function initTheme() {
    let saved = "light";
    try {
      const s = window.localStorage.getItem("pl-v2-theme");
      if (s === "dark" || s === "light") saved = s;
    } catch (_) {}
    applyTheme(saved);
  }

  function switchView(name) {
    state.view = name;
    document.querySelectorAll(".view-tab").forEach((btn) => {
      btn.classList.toggle("is-active", btn.dataset.view === name);
    });
    document.querySelectorAll(".view-panel").forEach((panel) => {
      panel.hidden = panel.id !== "view-" + name;
    });
  }

  function parseIsoDate(raw) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(raw || "").trim());
    if (!m) return null;
    const y = Number(m[1]);
    const mo = Number(m[2]);
    const d = Number(m[3]);
    const dt = new Date(Date.UTC(y, mo - 1, d));
    if (
      dt.getUTCFullYear() !== y ||
      dt.getUTCMonth() !== mo - 1 ||
      dt.getUTCDate() !== d
    ) {
      return null;
    }
    return m[0];
  }

  function stepIsoDateStr(raw, deltaDays) {
    const valid = parseIsoDate(raw);
    if (!valid) return null;
    const [y, m, d] = valid.split("-").map(Number);
    const dt = new Date(Date.UTC(y, m - 1, d + deltaDays));
    return dt.toISOString().slice(0, 10);
  }

  function bindIsoDateControl(inputEl, prevBtn, nextBtn, onValidChange) {
    const commit = () => {
      const valid = parseIsoDate(inputEl.value);
      if (!valid) {
        inputEl.classList.add("is-invalid");
        return;
      }
      inputEl.classList.remove("is-invalid");
      inputEl.value = valid;
      if (onValidChange) onValidChange(valid);
    };
    inputEl.addEventListener("blur", commit);
    inputEl.addEventListener("keydown", (evt) => {
      if (evt.key === "Enter") {
        evt.preventDefault();
        commit();
      }
    });
    prevBtn.addEventListener("click", () => {
      const shifted = stepIsoDateStr(inputEl.value, -1);
      if (shifted) {
        inputEl.value = shifted;
        inputEl.classList.remove("is-invalid");
        if (onValidChange) onValidChange(shifted);
      }
    });
    nextBtn.addEventListener("click", () => {
      const shifted = stepIsoDateStr(inputEl.value, 1);
      if (shifted) {
        inputEl.value = shifted;
        inputEl.classList.remove("is-invalid");
        if (onValidChange) onValidChange(shifted);
      }
    });
  }

  async function apiFetch(url, options) {
    const opts = options ? Object.assign({}, options) : {};
    const headers = Object.assign({}, opts.headers || {});
    if (opts.method === "POST") {
      headers["Content-Type"] = "application/json";
      headers["X-PL-Token"] = TOKEN;
    }
    opts.headers = headers;
    const resp = await fetch(url, opts);
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      const errMsg =
        (data && data.error && data.error.message) ||
        "Request failed (" + resp.status + ")";
      throw new Error(errMsg);
    }
    return data;
  }

  function sleep(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
  }

  function setActionButtonsDisabled(disabled) {
    state.busy = disabled;
    el.ingestBtn.disabled = disabled;
    el.resetBtn.disabled = disabled;
    el.draftNudgeBtn.disabled = disabled;
    el.askBtn.disabled = disabled;
    el.runHandoverBtn.disabled = disabled;
    el.runAttrBtn.disabled = disabled;
  }

  async function runJob(kind, params, onProgress) {
    showError("");
    setActionButtonsDisabled(true);
    setJobPill(kind + " running", "is-running");
    try {
      const created = await apiFetch("/api/jobs", {
        method: "POST",
        body: JSON.stringify({ kind: kind, params: params }),
      });
      const jobId = created.job_id;
      let since = 0;
      const events = [];

      while (true) {
        const job = await apiFetch(
          "/api/jobs/" + encodeURIComponent(jobId) + "?since=" + since
        );
        if (job.events && job.events.length) {
          for (const ev of job.events) {
            events.push(ev);
            if (ev.seq > since) since = ev.seq;
          }
        }
        job.all_events = events;
        if (job.status === "awaiting_approval") {
          setJobPill("awaiting approval", "is-waiting");
        } else if (job.status === "running") {
          setJobPill(kind + " running", "is-running");
        }
        if (onProgress) onProgress(job);

        if (job.status === "completed") {
          setJobPill("idle", "");
          return job;
        }
        if (job.status === "failed") {
          const msg = (job.error && job.error.message) || "Job failed.";
          setJobPill("failed", "is-failed");
          throw new Error(msg);
        }
        await sleep(300);
      }
    } finally {
      setActionButtonsDisabled(false);
    }
  }

  function highlightSpanInContainer(container, text, span) {
    clear(container);
    const lines = String(text || "").split("\n");
    let cursor = 0;
    let firstMark = null;
    const sStart = span ? span[0] : -1;
    const sEnd = span ? span[1] : -1;

    for (let i = 0; i < lines.length; i++) {
      const lineText = lines[i];
      const lineStart = cursor;
      const lineEnd = lineStart + lineText.length;
      cursor = lineEnd + 1;

      const row = node("div", "source-line");
      row.appendChild(node("span", "line-num", String(i + 1).padStart(2, "0")));
      const codeCol = node("span", null);

      if (sStart >= 0 && sEnd > sStart && sStart < lineEnd && sEnd > lineStart) {
        const a = Math.max(0, sStart - lineStart);
        const b = Math.min(lineText.length, sEnd - lineStart);
        if (a > 0) codeCol.appendChild(document.createTextNode(lineText.slice(0, a)));
        const mk = node("mark", null, lineText.slice(a, b));
        codeCol.appendChild(mk);
        if (!firstMark) firstMark = mk;
        if (b < lineText.length) {
          codeCol.appendChild(document.createTextNode(lineText.slice(b)));
        }
      } else {
        codeCol.appendChild(document.createTextNode(lineText || " "));
      }
      row.appendChild(codeCol);
      container.appendChild(row);
    }

    if (firstMark && typeof firstMark.scrollIntoView === "function") {
      firstMark.scrollIntoView({ block: "nearest" });
    }
  }

  async function loadNoteIntoViewer(noteId, quote) {
    if (!noteId) return;
    state.activeNoteId = noteId;
    state.activeQuote = quote || null;
    try {
      const url =
        "/api/notes/" +
        encodeURIComponent(noteId) +
        (quote ? "?quote=" + encodeURIComponent(quote) : "");
      const payload = await apiFetch(url);
      el.noteIntegrityBadge.textContent = "on disk: " + payload.on_disk;
      el.noteIntegrityBadge.className =
        "integrity-badge mono integrity-" + payload.on_disk;
      el.sourceNoteMeta.textContent =
        payload.note_id +
        " · date " +
        payload.meeting_date +
        " · sha " +
        payload.sha256.slice(0, 12);
      highlightSpanInContainer(el.sourceNoteLines, payload.text, payload.span);
      renderTimelineAndEvidenceActiveState();
    } catch (err) {
      el.noteIntegrityBadge.textContent = "unavailable";
      el.noteIntegrityBadge.className = "integrity-badge mono";
      showError(err.message);
    }
  }

  function renderTimelineAndEvidenceActiveState() {
    el.inspTimeline.querySelectorAll(".tl-cell").forEach((cell) => {
      cell.classList.toggle("is-active-note", cell.dataset.noteId === state.activeNoteId);
    });
    el.inspEvidence.querySelectorAll(".ev-btn").forEach((btn) => {
      btn.classList.toggle(
        "is-selected",
        btn.dataset.noteId === state.activeNoteId &&
          (!state.activeQuote || btn.dataset.quote === state.activeQuote)
      );
    });
  }

  function selectedRegisterRow() {
    const rows = (state.data && state.data.register) || [];
    if (!rows.length) return null;
    return rows.find((r) => r.cid === state.selectedCid) || rows[0];
  }

  function renderTopbar() {
    const data = state.data;
    if (!data) return;
    const led = data.ledger;
    el.ledgerTelemetry.textContent =
      led.name + " · " + led.event_count + " events · " + led.note_count + " notes";
    el.chainBadge.textContent = led.chain_ok ? "chain verified" : "chain tampered";
    el.chainBadge.className = led.chain_ok
      ? "chain-badge mono"
      : "chain-badge mono is-tampered";

    const live = data.live || {};
    el.geminiOption.disabled = !live.available;
    el.geminiOption.textContent = live.available
      ? "Live · " + live.model
      : "Live · unavailable (no API key)";
    el.geminiOption.title = live.reason || "";
    if (!live.available && state.mode === "gemini") {
      state.mode = "offline";
      el.modeSelect.value = "offline";
    }
  }

  function shortWeek(noteId) {
    return String(noteId || "").replace(/^\d{4}-/, "");
  }

  function renderRegisterTable() {
    const data = state.data;
    if (!data) return;
    const rows = data.register || [];
    const flaggedCount = rows.filter((r) => r.flag).length;
    const openCount = rows.filter((r) => r.status === "open").length;
    const closedCount = rows.length - openCount;
    el.registerCounts.textContent =
      flaggedCount + " flagged · " + openCount + " open · " + closedCount + " closed";

    if (!state.selectedCid && rows.length) {
      state.selectedCid = rows[0].cid;
    }

    clear(el.registerBody);
    for (const row of rows) {
      const tr = document.createElement("tr");
      tr.dataset.cid = row.cid;
      if (row.cid === state.selectedCid) tr.classList.add("is-selected");
      if (row.status !== "open") tr.classList.add("is-closed");

      const flagTd = document.createElement("td");
      const wrap = node("span", "flag-cell sev-" + (row.flag || "NONE"));
      wrap.appendChild(node("span", "sev-bar"));
      const letter = row.flag ? row.flag[0] : row.status === "done" ? "-" : "·";
      wrap.appendChild(node("span", "flag-square", letter));
      if (row.flag) flagTd.title = row.flag;
      flagTd.appendChild(wrap);
      tr.appendChild(flagTd);

      tr.appendChild(node("td", "mono", row.cid));
      const subjTd = node("td", "cell-subject", row.subject);
      subjTd.title = row.subject;
      tr.appendChild(subjTd);

      const ownerTd = node("td", "cell-owner", row.owner_role);
      ownerTd.title = row.owner_role;
      tr.appendChild(ownerTd);

      const dueTd = node("td", "due-cell mono");
      dueTd.appendChild(document.createTextNode(row.due || "none"));
      if (row.overdue_days > 0) {
        dueTd.appendChild(node("span", "late-tag", row.overdue_days + "d late"));
      }
      tr.appendChild(dueTd);

      let slipText = "0d";
      if (row.status !== "open") {
        slipText = row.status;
      } else if (row.slip_days > 0) {
        slipText = "+" + row.slip_days + "d";
      }
      tr.appendChild(node("td", "mono", slipText));
      const seenTd = node("td", "mono muted", shortWeek(row.last_seen));
      seenTd.title = row.last_seen;
      tr.appendChild(seenTd);

      tr.addEventListener("click", () => {
        selectRegisterRow(row.cid);
      });
      el.registerBody.appendChild(tr);
    }
  }

  function selectRegisterRow(cid) {
    state.selectedCid = cid;
    state.evidenceExpanded = false;
    state.renderedApprovalId = null;
    renderRegisterTable();
    renderInspector();
  }

  function buildPendingApprovalCard(p, targetOwner) {
    const card = node("div", "write-req-card");
    const head = node("div", "write-req-head");
    head.appendChild(
      node("span", "sev-badge state-OVERDUE", "WRITE REQUEST · " + p.tool + " · dangerous")
    );
    const expSpan = node("span", "mono muted", "expires " + p.expires_in_s + "s");
    expSpan.id = "pendingExpiresLabel";
    head.appendChild(expSpan);
    card.appendChild(head);

    const kv = node("div", "kv-grid");
    const addKv = (k, v, cls) => {
      kv.appendChild(node("span", "kv-k", k));
      kv.appendChild(node("span", cls || "mono", v));
    };
    addKv("Recipient", p.recipient || targetOwner || "owner", "");
    addKv("Requested by", p.requested_by, "");
    const targetDesc = p.overwrites
      ? p.target_path + " (overwrites " + (p.existing_bytes || 0) + " B)"
      : p.target_path + " (new file)";
    addKv("Target", targetDesc);
    addKv("Jail", p.jail, "");
    addKv("Approval", p.approval_id);
    addKv("Preview", p.preview_bytes + " B · sha256 " + p.preview_sha256.slice(0, 12));
    card.appendChild(kv);

    card.appendChild(node("pre", "preview-body", p.preview_text));

    const btnRow = node("div", "gate-btn-row");
    const denyBtn = node("button", "btn btn-danger btn-sm", "Deny (0 bytes)");
    denyBtn.type = "button";
    const approveBtn = node("button", "btn btn-primary btn-sm", "Approve and write");
    approveBtn.type = "button";

    const submitDecision = async (decision) => {
      denyBtn.disabled = true;
      approveBtn.disabled = true;
      try {
        await apiFetch("/api/approvals/" + encodeURIComponent(p.approval_id), {
          method: "POST",
          body: JSON.stringify({
            decision: decision,
            args_sha256: p.args_sha256,
          }),
        });
      } catch (err) {
        showError(err.message);
      }
    };
    denyBtn.addEventListener("click", () => submitDecision("deny"));
    approveBtn.addEventListener("click", () => submitDecision("approve"));

    btnRow.appendChild(denyBtn);
    btnRow.appendChild(approveBtn);
    card.appendChild(btnRow);
    return card;
  }

  function renderNudgeGateArea(row) {
    const hasPendingForRow =
      state.activePending && state.activePending.commitment_id === row.cid;

    if (hasPendingForRow) {
      const p = state.activePending;
      el.pendingGateSlot.hidden = false;
      clear(el.nudgeGateArea);

      if (state.renderedApprovalId === p.approval_id) {
        const expEl = document.getElementById("pendingExpiresLabel");
        if (expEl) expEl.textContent = "expires " + p.expires_in_s + "s";
      } else {
        state.renderedApprovalId = p.approval_id;
        clear(el.pendingGateSlot);
        const card = buildPendingApprovalCard(p, row.owner_role);
        el.pendingGateSlot.appendChild(card);
        el.inspectorPane.scrollTop = 0;
        if (typeof card.scrollIntoView === "function") {
          card.scrollIntoView({ block: "nearest" });
        }
      }
      el.draftNudgeBtn.disabled = true;
      return;
    }

    state.renderedApprovalId = null;
    clear(el.pendingGateSlot);
    el.pendingGateSlot.hidden = true;
    clear(el.nudgeGateArea);

    const receipt = state.nudgeReceipts[row.cid];
    if (!receipt) {
      el.draftNudgeBtn.textContent = "Draft Nudge";
      el.draftNudgeBtn.className = "btn btn-primary btn-sm";
      el.draftNudgeBtn.disabled = state.busy || !row.flag || row.status !== "open";
      el.nudgeGateArea.appendChild(
        node(
          "div",
          "muted",
          row.flag
            ? "Click Draft Nudge to preview exact bytes and approve or deny file creation."
            : "Only flagged open commitments require an outbox nudge."
        )
      );
      return;
    }

    if (receipt.allowed) {
      el.draftNudgeBtn.textContent = "Draft again";
      el.draftNudgeBtn.className = "btn btn-secondary btn-sm";
    } else {
      el.draftNudgeBtn.textContent = "Draft Nudge";
      el.draftNudgeBtn.className = "btn btn-primary btn-sm";
    }
    el.draftNudgeBtn.disabled = state.busy || !row.flag || row.status !== "open";

    const box = node(
      "div",
      "receipt-box mono " + (receipt.allowed ? "is-approved" : "is-denied")
    );
    if (receipt.allowed && receipt.receipt) {
      const r = receipt.receipt;
      box.textContent =
        "APPROVED " +
        receipt.decided_at +
        " · wrote " +
        r.path +
        " · " +
        r.bytes +
        " B · sha256 " +
        r.sha256.slice(0, 12);
    } else {
      box.textContent = "DENIED " + receipt.decided_at + " · 0 bytes · outbox unchanged";
    }
    el.nudgeGateArea.appendChild(box);
  }

  function renderEvidenceRows(row) {
    clear(el.inspEvidence);
    const evs = row.evidence || [];
    if (!evs.length) {
      el.evidenceDisclosureBtn.hidden = true;
      return;
    }

    let visible = evs;
    if (evs.length > 1 && !state.evidenceExpanded) {
      const matchIdx = evs.findIndex(
        (e) =>
          e.note_id === state.activeNoteId &&
          (!state.activeQuote || e.quote === state.activeQuote)
      );
      const chosenIdx = matchIdx >= 0 ? matchIdx : evs.length - 1;
      visible = [evs[chosenIdx]];
      el.evidenceDisclosureBtn.hidden = false;
      el.evidenceDisclosureBtn.textContent = "+" + (evs.length - 1) + " earlier";
    } else if (evs.length > 1) {
      el.evidenceDisclosureBtn.hidden = false;
      el.evidenceDisclosureBtn.textContent = "Show latest only";
    } else {
      el.evidenceDisclosureBtn.hidden = true;
    }

    visible.forEach((ev) => {
      const btn = node("button", "ev-btn");
      btn.type = "button";
      btn.dataset.noteId = ev.note_id;
      btn.dataset.quote = ev.quote;
      const meta = node("div", "ev-meta-row mono muted");
      meta.appendChild(node("span", null, ev.note_id + " · sha " + ev.note_sha256.slice(0, 8)));
      meta.appendChild(node("span", "ev-id-sub", ev.event_id));
      btn.appendChild(meta);
      btn.appendChild(node("div", "ev-quote", ev.quote));
      btn.addEventListener("click", () => loadNoteIntoViewer(ev.note_id, ev.quote));
      el.inspEvidence.appendChild(btn);
    });
    renderTimelineAndEvidenceActiveState();
  }

  function renderInspector() {
    const row = selectedRegisterRow();
    if (!row) {
      el.inspectorEmpty.hidden = false;
      el.inspectorContent.hidden = true;
      return;
    }
    el.inspectorEmpty.hidden = true;
    el.inspectorContent.hidden = false;

    const badgeCls = row.flag ? "sev-badge state-" + row.flag : "sev-badge state-SILENT";
    el.inspSeverityBadge.className = badgeCls;
    el.inspSeverityBadge.textContent = row.flag || row.status.toUpperCase();
    el.inspCid.textContent = row.cid;
    el.inspSubject.textContent = row.subject;
    el.inspOwner.textContent = "owner: " + row.owner_role;
    el.inspStatus.textContent = "status: " + row.status;

    renderNudgeGateArea(row);

    // Redline due chain with typographic -> and != glyphs
    clear(el.inspRedline);
    const chain = row.due_chain || [];
    if (!chain.length) {
      el.inspRedline.appendChild(node("span", "muted", "unscheduled"));
    } else {
      chain.forEach((entry, idx) => {
        if (idx > 0) el.inspRedline.appendChild(node("span", "muted", "\u2192"));
        el.inspRedline.appendChild(
          node("span", entry.active ? "due-current" : "due-struck", entry.due)
        );
      });
    }
    for (const r of row.restated || []) {
      el.inspRedline.appendChild(
        node("span", "due-conflict", "\u2260 " + r.due + " (" + r.note_id + ")")
      );
    }

    // Chronological Drift Timeline across ingested notes
    clear(el.inspTimeline);
    const notes = (state.data && state.data.ledger && state.data.ledger.notes) || [];
    for (const noteMeta of notes) {
      const nid = noteMeta.note_id;
      const cellOps = (row.timeline && row.timeline[nid]) || [];
      const btn = node("button", "tl-cell");
      btn.type = "button";
      btn.dataset.noteId = nid;
      const hasConflict = cellOps.some((o) => o.conflict);
      if (hasConflict) btn.classList.add("is-conflict");

      btn.appendChild(node("div", "tl-week", nid));
      if (!cellOps.length) {
        btn.appendChild(node("div", "tl-op muted", "\u2014"));
        btn.disabled = true;
      } else {
        const lastOp = cellOps[cellOps.length - 1];
        const opLabel =
          lastOp.op.toUpperCase() +
          (lastOp.conflict ? " \u2260" : "") +
          (lastOp.due ? " " + lastOp.due.slice(5) : "");
        btn.appendChild(node("div", "tl-op", opLabel));
        btn.addEventListener("click", () => {
          const evMatch = (row.evidence || []).find((e) => e.event_id === lastOp.event_id);
          loadNoteIntoViewer(nid, evMatch ? evMatch.quote : null);
        });
      }
      el.inspTimeline.appendChild(btn);
    }

    renderEvidenceRows(row);

    const evs = row.evidence || [];
    if (evs.length) {
      const preferred = evs[evs.length - 1];
      if (
        state.activeNoteId !== preferred.note_id ||
        state.activeQuote !== preferred.quote
      ) {
        loadNoteIntoViewer(preferred.note_id, preferred.quote);
      } else {
        renderTimelineAndEvidenceActiveState();
      }
    }
  }

  function renderOutbox() {
    const files = (state.data && state.data.outbox) || [];
    const totalBytes = files.reduce((acc, f) => acc + (f.bytes || 0), 0);
    el.outboxCount.textContent =
      files.length + (files.length === 1 ? " file" : " files") + " · " + totalBytes + " B";
    clear(el.outboxList);
    if (!files.length) {
      el.outboxList.appendChild(
        node("div", "muted mono", "outbox/ empty (0 bytes written).")
      );
      return;
    }
    for (const f of files) {
      const box = node("div", "outbox-row");
      const head = node("div", "outbox-row-head mono");
      head.appendChild(node("span", null, "outbox/" + f.name));
      head.appendChild(
        node("span", "muted", f.bytes + " B · sha256 " + f.sha256.slice(0, 12))
      );
      box.appendChild(head);
      box.appendChild(node("pre", "outbox-pre", f.content));
      el.outboxList.appendChild(box);
    }
  }

  function renderAskAnswerWithLinksAndVerification(answer, unverifiedSpans) {
    clear(el.askAnswerBody);
    const text = String(answer || "");
    const spans = (unverifiedSpans || []).slice().sort((a, b) => a.start - b.start);

    const markers = [];
    for (const sp of spans) {
      markers.push({
        start: sp.start,
        end: sp.end,
        kind: "unverified",
        text: text.slice(sp.start, sp.end),
      });
    }
    const cidRegex = /\bc-\d{2,4}\b/g;
    let m;
    while ((m = cidRegex.exec(text)) !== null) {
      const overlaps = markers.some(
        (x) => m.index < x.end && m.index + m[0].length > x.start
      );
      if (!overlaps) {
        markers.push({ start: m.index, end: m.index + m[0].length, kind: "cid", text: m[0] });
      }
    }
    markers.sort((a, b) => a.start - b.start);

    let pos = 0;
    for (const mk of markers) {
      if (mk.start > pos) {
        el.askAnswerBody.appendChild(document.createTextNode(text.slice(pos, mk.start)));
      }
      if (mk.kind === "cid") {
        const btn = node("button", "cid-link", mk.text);
        btn.type = "button";
        btn.addEventListener("click", () => {
          switchView("register");
          selectRegisterRow(mk.text);
        });
        el.askAnswerBody.appendChild(btn);
      } else {
        const wrap = node("span", null);
        const badDate = node("span", "unverified-date", mk.text);
        badDate.title = "Date not found in cited ledger records";
        wrap.appendChild(badDate);
        wrap.appendChild(node("span", "unverified-tag", "[not in ledger]"));
        el.askAnswerBody.appendChild(wrap);
      }
      pos = mk.end;
    }
    if (pos < text.length) {
      el.askAnswerBody.appendChild(document.createTextNode(text.slice(pos)));
    }
  }

  function renderGateFixtures() {
    const fixtures = (state.data && state.data.fixtures) || [];
    clear(el.fixtureButtons);
    for (const fx of fixtures) {
      const cls =
        fx.id === state.selectedFixtureId ? "btn btn-primary btn-sm" : "btn btn-secondary btn-sm";
      const btn = node("button", cls, fx.label);
      btn.type = "button";
      btn.title = fx.summary;
      btn.addEventListener("click", () => {
        state.selectedFixtureId = fx.id;
        el.gateDateInput.value = fx.meeting_date;
        el.gateDateInput.classList.remove("is-invalid");
        el.gateNoteInput.value = fx.note_text;
        el.gateOpsInput.value = JSON.stringify(fx.ops, null, 2);
        renderGateFixtures();
        runGatePreview({ fixture_id: fx.id });
      });
      el.fixtureButtons.appendChild(btn);
    }
    if (!el.gateNoteInput.value && fixtures.length) {
      const initial = fixtures[0];
      el.gateDateInput.value = initial.meeting_date;
      el.gateNoteInput.value = initial.note_text;
      el.gateOpsInput.value = JSON.stringify(initial.ops, null, 2);
      runGatePreview({ fixture_id: initial.id });
    }
  }

  function renderGateVerdictStrip(items) {
    if (!items || !items.length) {
      el.gateVerdictBanner.hidden = true;
      return;
    }
    const lead = items.find((i) => i.disposition === "reject")
      || items.find((i) => i.disposition === "needs_human")
      || items[0];
    const verdictLabel =
      lead.disposition === "reject"
        ? "REJECTED"
        : lead.disposition === "needs_human"
          ? "HELD FOR REVIEW"
          : "ACCEPTED";
    const explanation = GATE_REASON_TEXT[lead.reason] || lead.reason;
    const duePart = lead.due ? " (proposed due " + lead.due + ")" : "";
    el.gateVerdictBanner.textContent =
      verdictLabel +
      " · " +
      items.length +
      (items.length === 1 ? " op" : " ops") +
      duePart +
      " — " +
      explanation;
    el.gateVerdictBanner.className = "gate-verdict-banner is-" + lead.disposition;
    el.gateVerdictBanner.hidden = false;
  }

  function renderGatePlan() {
    const res = state.gatePreviewData;
    clear(el.gatePlanBody);
    if (!res) {
      el.gateVerdictBanner.hidden = true;
      clear(el.gateNotePreview);
      return;
    }
    const sum = res.summary;
    el.gateSummaryLine.textContent =
      "plan " +
      res.plan_hash +
      " · accept=" +
      sum.accept +
      " reject=" +
      sum.reject +
      " needs_human=" +
      sum.needs_human;

    const items = res.plan || [];
    renderGateVerdictStrip(items);

    items.forEach((it, idx) => {
      const tr = document.createElement("tr");
      tr.style.cursor = "pointer";
      if (idx === state.selectedGateIdx) tr.classList.add("is-selected");
      tr.appendChild(node("td", "mono", String(idx + 1)));
      tr.appendChild(node("td", "mono", it.op));
      tr.appendChild(
        node("td", "mono", (it.ref || "new") + " \u2192 " + (it.resolved || "unassigned"))
      );
      tr.appendChild(node("td", "mono", it.due || "none"));

      const dispTd = document.createElement("td");
      dispTd.appendChild(
        node("span", "state-pill state-" + it.disposition, it.disposition.toUpperCase())
      );
      tr.appendChild(dispTd);
      tr.appendChild(node("td", "mono", it.reason));

      tr.addEventListener("click", () => {
        state.selectedGateIdx = idx;
        renderGatePlan();
      });
      el.gatePlanBody.appendChild(tr);
    });

    const chosen = items[state.selectedGateIdx] || items[0];
    highlightSpanInContainer(
      el.gateNotePreview,
      res.note_text,
      chosen ? chosen.span : null
    );
  }

  function renderRecordedGateLog() {
    clear(el.ledgerGateLog);
    const gateLog = (state.data && state.data.gate_log) || {};
    const entries = Object.values(gateLog).flat();
    el.gateLogCount.textContent =
      entries.length + (entries.length === 1 ? " record" : " records");
    if (!entries.length) {
      el.ledgerGateLog.appendChild(node("div", "muted", "No recorded gate events."));
      return;
    }
    for (const item of entries) {
      const row = node("div", "gate-log-row");
      row.appendChild(node("span", "muted", item.note_id + " #" + item.idx));
      row.appendChild(
        node(
          "span",
          "disp-" + item.disposition,
          "[" + item.disposition + ":" + item.reason + "]"
        )
      );
      row.appendChild(
        node("span", null, item.op.op + " \u2192 " + (item.resolved_id || "-"))
      );
      el.ledgerGateLog.appendChild(row);
    }
  }

  async function runGatePreview(explicitPayload) {
    try {
      let body = explicitPayload;
      if (!body) {
        const validDate = parseIsoDate(el.gateDateInput.value);
        if (!validDate) {
          el.gateDateInput.classList.add("is-invalid");
          throw new Error("Meeting date must be valid YYYY-MM-DD.");
        }
        el.gateDateInput.classList.remove("is-invalid");
        let parsedOps;
        try {
          parsedOps = JSON.parse(el.gateOpsInput.value);
        } catch (_) {
          throw new Error("Proposed Ops must be valid JSON.");
        }
        body = {
          meeting_date: validDate,
          note_text: el.gateNoteInput.value,
          ops: parsedOps,
        };
      }
      const res = await apiFetch("/api/gate/preview", {
        method: "POST",
        body: JSON.stringify(body),
      });
      state.gatePreviewData = res;
      state.selectedGateIdx = 0;
      renderGatePlan();
    } catch (err) {
      showError(err.message);
    }
  }

  function renderHandover() {
    const res = state.handoverData;
    clear(el.handoverStrip);
    if (!res) {
      el.handoverStrip.appendChild(
        node(
          "div",
          "empty-block",
          "Click Run Handover to test SQLite bundle portability and ledger recovery."
        )
      );
      return;
    }

    const s1 = node("div", "ho-stage " + (res.upstream_import_succeeded ? "is-ok" : "is-fail"));
    s1.appendChild(
      node(
        "div",
        "ho-title",
        "STAGE 1: UPSTREAM IMPORT (" + res.exported_records + " EXPORTED RECORDS)"
      )
    );
    s1.appendChild(
      node(
        "div",
        "mono",
        res.upstream_import_succeeded
          ? "Succeeded cleanly"
          : (res.upstream_error || "IntegrityError") + " (openminion#1208)"
      )
    );

    const invariantOk = res.target_active_count === res.open_count;
    const s2 = node("div", "ho-stage " + (invariantOk ? "is-ok" : "is-fail"));
    s2.appendChild(
      node(
        "div",
        "ho-title",
        "STAGE 2: LEDGER REBUILD FALLBACK (" + res.scope + ")"
      )
    );
    const s2Line = node("div", "ho-line-row mono");
    s2Line.appendChild(
      node(
        "span",
        null,
        "rebuilt_from_ledger=" +
          String(res.rebuilt_from_ledger) +
          " · target active=" +
          res.target_active_count +
          " = open=" +
          res.open_count
      )
    );
    s2Line.appendChild(
      node(
        "span",
        "state-pill " + (invariantOk ? "state-ok" : "state-fail"),
        invariantOk ? "INVARIANT PASS" : "MISMATCH"
      )
    );
    s2.appendChild(s2Line);

    el.handoverStrip.appendChild(s1);
    el.handoverStrip.appendChild(s2);
  }

  function makeLayerCell(status, valueText) {
    const td = document.createElement("td");
    const wrap = node("div", "layer-cell");
    const labelMap = {
      pass: "PASS",
      fail: "FAIL",
      not_run: "NOT RUN",
      masked: "MASKED",
    };
    wrap.appendChild(
      node("span", "state-pill state-" + status, labelMap[status] || status.toUpperCase())
    );
    if (valueText !== null && valueText !== undefined && valueText !== "") {
      wrap.appendChild(node("span", "mono", valueText));
    }
    td.appendChild(wrap);
    return td;
  }

  function renderAttribution() {
    const res = state.attrData;
    if (!res) {
      el.attrEmpty.hidden = false;
      el.attrWrap.hidden = true;
      return;
    }
    el.attrEmpty.hidden = true;
    el.attrWrap.hidden = false;
    el.attrMetaLine.textContent =
      "mode=" + res.mode + " · inject=" + (res.inject || "none");
    clear(el.attrBody);

    for (const r of res.rows || []) {
      const tr = document.createElement("tr");
      tr.appendChild(node("td", "mono", r.commitment_id));
      tr.appendChild(makeLayerCell(r.l1_status, r.ledger_due || "none"));
      tr.appendChild(
        makeLayerCell(r.l2_status, (r.store_active_dues || []).join(", ") || "empty")
      );
      const l3aVal =
        r.l3a_status === "not_run" || r.l3a_status === "masked"
          ? ""
          : r.turn_memory_record_count === null
            ? ""
            : String(r.turn_memory_record_count) + " rec";
      tr.appendChild(makeLayerCell(r.l3a_status, l3aVal));

      const l3bVal =
        r.l3b_status === "not_run" || r.l3b_status === "masked"
          ? ""
          : r.model_due || "none";
      tr.appendChild(makeLayerCell(r.l3b_status, l3bVal));

      const vTd = document.createElement("td");
      const vCls =
        r.verdict === "consistent" || r.verdict === "store_verified"
          ? "state-pill state-pass"
          : "state-pill state-fail";
      vTd.appendChild(node("span", vCls, r.verdict));
      tr.appendChild(vTd);

      el.attrBody.appendChild(tr);
    }
  }

  function renderFindings() {
    const findings = (state.data && state.data.findings) || [];
    clear(el.findingsBody);
    for (const f of findings) {
      const tr = document.createElement("tr");
      tr.appendChild(node("td", "mono", f.id));

      const issueTd = document.createElement("td");
      if (f.url) {
        const a = node("a", "findings-link mono", f.issue);
        a.href = f.url;
        a.target = "_blank";
        a.rel = "noreferrer";
        issueTd.appendChild(a);
      } else {
        issueTd.appendChild(node("span", "mono", f.issue));
      }
      tr.appendChild(issueTd);

      tr.appendChild(node("td", null, f.title));
      tr.appendChild(node("td", "mono findings-status", f.status));
      el.findingsBody.appendChild(tr);
    }
  }

  function renderAll() {
    renderTopbar();
    renderRegisterTable();
    renderInspector();
    renderOutbox();
    renderGateFixtures();
    renderRecordedGateLog();
    renderHandover();
    renderAttribution();
    renderFindings();
  }

  async function refreshState() {
    state.data = await apiFetch(
      "/api/state?as_of=" + encodeURIComponent(state.asOf)
    );
    renderAll();
  }

  // Event bindings
  document.querySelectorAll(".view-tab").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });

  el.themeToggle.addEventListener("click", () => {
    const cur = document.documentElement.getAttribute("data-theme");
    applyTheme(cur === "dark" ? "light" : "dark");
  });

  el.modeSelect.addEventListener("change", () => {
    state.mode = el.modeSelect.value;
    showError("");
  });

  bindIsoDateControl(el.asOfInput, el.asOfPrevBtn, el.asOfNextBtn, async (iso) => {
    if (iso === state.asOf) return;
    state.asOf = iso;
    try {
      await refreshState();
    } catch (err) {
      showError(err.message);
    }
  });

  bindIsoDateControl(el.gateDateInput, el.gateDatePrevBtn, el.gateDateNextBtn, null);

  el.jobStatusPill.addEventListener("click", () => {
    if (!state.activePending) return;
    switchView("register");
    selectRegisterRow(state.activePending.commitment_id);
    el.pendingGateSlot.scrollIntoView({ block: "nearest" });
  });

  el.evidenceDisclosureBtn.addEventListener("click", () => {
    state.evidenceExpanded = !state.evidenceExpanded;
    const row = selectedRegisterRow();
    if (row) renderEvidenceRows(row);
  });

  el.errorDismissBtn.addEventListener("click", () => showError(""));
  el.closeIngestTraceBtn.addEventListener("click", () => {
    el.ingestTraceBar.hidden = true;
  });

  el.ingestBtn.addEventListener("click", async () => {
    try {
      const job = await runJob("ingest", {
        mode: state.mode,
        as_of: state.asOf,
        reset: state.mode === "gemini",
      });
      const res = job.result || {};
      const items = res.trace || [];
      el.ingestTraceSummary.textContent =
        "ingest (" + (res.mode || state.mode) + "): " + items.length + " notes";
      clear(el.ingestTraceItems);
      for (const it of items) {
        el.ingestTraceItems.appendChild(
          node(
            "span",
            "trace-chip",
            it.note_id +
              " [" +
              it.status +
              "]" +
              (it.committed_events !== undefined ? " events=" + it.committed_events : "")
          )
        );
      }
      el.ingestTraceBar.hidden = false;
      await refreshState();
    } catch (err) {
      showError(err.message);
    }
  });

  el.resetBtn.addEventListener("click", async () => {
    try {
      state.nudgeReceipts = {};
      state.activePending = null;
      state.renderedApprovalId = null;
      state.handoverData = null;
      state.attrData = null;
      el.askResultBox.hidden = true;
      el.ingestTraceBar.hidden = true;
      state.data = await apiFetch("/api/reset", { method: "POST", body: "{}" });
      renderAll();
    } catch (err) {
      showError(err.message);
    }
  });

  el.draftNudgeBtn.addEventListener("click", async () => {
    const row = selectedRegisterRow();
    if (!row) return;
    try {
      const job = await runJob(
        "nudge",
        { commitment_id: row.cid, as_of: state.asOf, mode: state.mode },
        (progress) => {
          state.activePending = progress.pending_approval || null;
          renderNudgeGateArea(row);
        }
      );
      state.activePending = null;
      state.renderedApprovalId = null;
      if (job.result) state.nudgeReceipts[row.cid] = job.result;
      await refreshState();
    } catch (err) {
      state.activePending = null;
      state.renderedApprovalId = null;
      renderNudgeGateArea(row);
      showError(err.message);
    }
  });

  el.askForm.addEventListener("submit", async (evt) => {
    evt.preventDefault();
    const q = el.askInput.value.trim();
    if (!q) return;
    try {
      const job = await runJob("ask", { question: q, mode: state.mode });
      const res = job.result || {};
      el.askModeBadge.textContent = "mode: " + (res.mode || state.mode);
      const chips = res.structured_status || [];
      el.askTraceCount.textContent = String(chips.length);
      clear(el.askTraceChips);
      for (const ch of chips) {
        const text = ch.detail ? ch.label + ": " + ch.detail : ch.label;
        el.askTraceChips.appendChild(node("span", "trace-chip", text));
      }
      if (res.envelope_kind === "unparsed" && res.unparsed_raw) {
        clear(el.askAnswerBody);
        el.askAnswerBody.appendChild(
          node("span", "state-pill state-needs_human", "Unparsed tool envelope")
        );
        el.askUnparsedRaw.textContent = res.unparsed_raw;
        el.askUnparsedDetails.hidden = false;
      } else {
        el.askUnparsedDetails.hidden = true;
        renderAskAnswerWithLinksAndVerification(res.final_text, res.unverified_dates);
      }
      el.askResultBox.hidden = false;
    } catch (err) {
      showError(err.message);
    }
  });

  el.runGatePreviewBtn.addEventListener("click", () => runGatePreview(null));

  el.runHandoverBtn.addEventListener("click", async () => {
    try {
      const job = await runJob("handover", { mode: "offline", as_of: state.asOf });
      state.handoverData = job.result || null;
      renderHandover();
    } catch (err) {
      showError(err.message);
    }
  });

  el.runAttrBtn.addEventListener("click", async () => {
    try {
      const inject = el.injectFaultToggle.checked ? "skip-supersede" : null;
      const job = await runJob("attribute", {
        mode: state.mode,
        inject: inject,
        as_of: state.asOf,
      });
      state.attrData = job.result || null;
      renderAttribution();
    } catch (err) {
      showError(err.message);
    }
  });

  document.addEventListener("keydown", (evt) => {
    const tag = evt.target && evt.target.tagName ? evt.target.tagName.toLowerCase() : "";
    if (tag === "input" || tag === "textarea" || tag === "select") return;
    if (evt.key === "1") switchView("register");
    if (evt.key === "2") switchView("gate");
    if (evt.key === "3") switchView("diagnostics");
    if (evt.key === "/") {
      evt.preventDefault();
      switchView("register");
      el.askInput.focus();
      el.askInput.select();
      return;
    }
    if (state.view === "register") {
      const rows = (state.data && state.data.register) || [];
      if (!rows.length) return;
      const idx = Math.max(0, rows.findIndex((r) => r.cid === state.selectedCid));
      if (evt.key === "j" || evt.key === "ArrowDown") {
        evt.preventDefault();
        selectRegisterRow(rows[Math.min(rows.length - 1, idx + 1)].cid);
      } else if (evt.key === "k" || evt.key === "ArrowUp") {
        evt.preventDefault();
        selectRegisterRow(rows[Math.max(0, idx - 1)].cid);
      } else if (evt.key === "Enter") {
        el.sourceNoteLines.focus();
      }
    }
  });

  initTheme();
  refreshState().catch((err) => showError(err.message));
})();
