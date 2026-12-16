(function () {
  "use strict";

  const state = {
    tab: "board",
    mode: "offline",
    asOf: "2026-12-16",
    data: null,
    corpusNotes: [],
    selectedNoteId: null,
    nudgeResults: {},
  };

  const el = {
    modeSelect: document.getElementById("modeSelect"),
    geminiOption: document.getElementById("geminiOption"),
    asOfInput: document.getElementById("asOfInput"),
    themeToggle: document.getElementById("themeToggle"),
    errorBanner: document.getElementById("errorBanner"),
    statNotes: document.getElementById("statNotes"),
    statOpen: document.getElementById("statOpen"),
    statFlagged: document.getElementById("statFlagged"),
    statKey: document.getElementById("statKey"),
    resetDemoBtn: document.getElementById("resetDemoBtn"),
    runIngestBtn: document.getElementById("runIngestBtn"),
    ingestTraceCard: document.getElementById("ingestTraceCard"),
    ingestTraceBody: document.getElementById("ingestTraceBody"),
    closeTraceBtn: document.getElementById("closeTraceBtn"),
    boardCards: document.getElementById("boardCards"),
    askForm: document.getElementById("askForm"),
    askInput: document.getElementById("askInput"),
    askBtn: document.getElementById("askBtn"),
    askOutput: document.getElementById("askOutput"),
    askStatusList: document.getElementById("askStatusList"),
    askAnswer: document.getElementById("askAnswer"),
    outboxCount: document.getElementById("outboxCount"),
    outboxList: document.getElementById("outboxList"),
    eventCount: document.getElementById("eventCount"),
    eventList: document.getElementById("eventList"),
    runHandoverBtn: document.getElementById("runHandoverBtn"),
    handoverEmpty: document.getElementById("handoverEmpty"),
    handoverResult: document.getElementById("handoverResult"),
    handoverExportCount: document.getElementById("handoverExportCount"),
    handoverError: document.getElementById("handoverError"),
    handoverRecoveredCount: document.getElementById("handoverRecoveredCount"),
    handoverScope: document.getElementById("handoverScope"),
    injectFaultToggle: document.getElementById("injectFaultToggle"),
    runAttributeBtn: document.getElementById("runAttributeBtn"),
    attrEmpty: document.getElementById("attrEmpty"),
    attrTableWrap: document.getElementById("attrTableWrap"),
    attrModeNote: document.getElementById("attrModeNote"),
    attrTableBody: document.getElementById("attrTableBody"),
    corpusTabs: document.getElementById("corpusTabs"),
    corpusMeta: document.getElementById("corpusMeta"),
    corpusBody: document.getElementById("corpusBody"),
    findingsList: document.getElementById("findingsList"),
  };

  function makeNode(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function showError(msg) {
    if (!msg) {
      el.errorBanner.hidden = true;
      el.errorBanner.textContent = "";
      return;
    }
    el.errorBanner.textContent = msg;
    el.errorBanner.hidden = false;
  }

  async function apiFetch(url, options) {
    showError("");
    const res = await fetch(url, options);
    const payload = await res.json();
    if (!res.ok) {
      throw new Error(payload.error || "Request failed with HTTP " + res.status);
    }
    return payload;
  }

  function setBusy(btn, busy, busyLabel) {
    if (!btn.dataset.origLabel) btn.dataset.origLabel = btn.textContent;
    btn.disabled = busy;
    btn.textContent = busy ? busyLabel : btn.dataset.origLabel;
  }

  function switchTab(tabName) {
    state.tab = tabName;
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.classList.toggle("is-active", btn.dataset.tab === tabName);
    });
    document.querySelectorAll(".tab-panel").forEach((panel) => {
      const match = panel.id === "tab-" + tabName;
      panel.hidden = !match;
      panel.classList.toggle("is-active", match);
    });
  }

  function badgeClassForFlag(flag) {
    switch (flag) {
      case "CONFLICT":
      case "store_divergent":
        return "badge badge-conflict";
      case "OVERDUE":
      case "context_missing":
      case "model_divergent":
        return "badge badge-overdue";
      case "MOVED":
        return "badge badge-moved";
      case "consistent":
        return "badge badge-consistent";
      default:
        return "badge badge-silent";
    }
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    el.themeToggle.textContent = theme === "dark" ? "Paper" : "Slate";
    try {
      localStorage.setItem("pl-theme", theme);
    } catch (_) {
      // Ignore storage failures in locked-down contexts.
    }
  }

  function initTheme() {
    let saved = null;
    try {
      saved = localStorage.getItem("pl-theme");
    } catch (_) {
      saved = null;
    }
    if (saved === "dark" || saved === "light") {
      applyTheme(saved);
    } else if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
      applyTheme("dark");
    } else {
      applyTheme("light");
    }
  }

  function renderBoardCards() {
    const data = state.data;
    el.boardCards.textContent = "";
    if (!data || !data.board || !data.board.items.length) {
      el.boardCards.appendChild(
        makeNode("div", "empty-note", "No flagged commitments as of " + state.asOf + ".")
      );
      return;
    }

    for (const item of data.board.items) {
      const card = makeNode("article", "board-card");
      const top = makeNode("div", "board-card-top");
      const group = makeNode("div", "board-card-id-group");
      group.appendChild(makeNode("span", badgeClassForFlag(item.flag), item.flag));
      group.appendChild(makeNode("span", "mono", item.commitment_id));
      group.appendChild(makeNode("span", "meta-pill", item.owner_role));
      top.appendChild(group);
      top.appendChild(
        makeNode("span", "mono muted", "due " + (item.due || "unscheduled"))
      );
      card.appendChild(top);

      card.appendChild(makeNode("h3", "board-headline", item.headline));

      if (item.flag === "CONFLICT" && item.evidence.length >= 2) {
        const split = makeNode("div", "conflict-split");

        const authBox = makeNode("div", "quote-box");
        authBox.appendChild(makeNode("div", "quote-box-label", "Authoritative Ledger Quote"));
        authBox.appendChild(makeNode("p", "quote-text", '"' + item.evidence[0].quote + '"'));
        authBox.appendChild(
          makeNode(
            "div",
            "quote-meta",
            item.evidence[0].note_id + " · " + item.evidence[0].note_sha256.slice(0, 8)
          )
        );

        const conflictBox = makeNode("div", "quote-box quote-box-conflict");
        conflictBox.appendChild(makeNode("div", "quote-box-label", "Conflicting Restatement"));
        conflictBox.appendChild(makeNode("p", "quote-text", '"' + item.evidence[1].quote + '"'));
        conflictBox.appendChild(
          makeNode(
            "div",
            "quote-meta",
            item.evidence[1].note_id + " · " + item.evidence[1].note_sha256.slice(0, 8)
          )
        );

        split.appendChild(authBox);
        split.appendChild(conflictBox);
        card.appendChild(split);
      } else {
        const evList = makeNode("div", "evidence-list");
        for (const ev of item.evidence) {
          const box = makeNode("div", "quote-box");
          box.appendChild(makeNode("p", "quote-text", '"' + ev.quote + '"'));
          box.appendChild(
            makeNode("div", "quote-meta", ev.note_id + " · " + ev.note_sha256.slice(0, 8))
          );
          evList.appendChild(box);
        }
        card.appendChild(evList);
      }

      const nudgePanel = makeNode("div", "nudge-panel");
      const nudgeActions = makeNode("div", "nudge-actions");
      nudgeActions.appendChild(
        makeNode("span", "hint-text", "@tool(dangerous=True) write_nudge · outbox/ only")
      );
      const btns = makeNode("div", "nudge-btn-group");

      const denyBtn = makeNode("button", "btn btn-danger-outline btn-sm", "Deny (0 bytes)");
      denyBtn.type = "button";
      denyBtn.addEventListener("click", () => runNudge(item.commitment_id, false, denyBtn));

      const allowBtn = makeNode("button", "btn btn-primary btn-sm", "Approve & Write outbox/");
      allowBtn.type = "button";
      allowBtn.addEventListener("click", () => runNudge(item.commitment_id, true, allowBtn));

      btns.appendChild(denyBtn);
      btns.appendChild(allowBtn);
      nudgeActions.appendChild(btns);
      nudgePanel.appendChild(nudgeActions);

      const nr = state.nudgeResults[item.commitment_id];
      if (nr) {
        const resBox = makeNode("div", "nudge-result");
        const evSummary = (nr.approval_events || [])
          .map(
            (e) =>
              "callback=" +
              e.tool_name +
              " allowed=" +
              String(e.allowed) +
              " id=" +
              e.approval_id
          )
          .join(" | ");
        resBox.appendChild(
          makeNode("div", "mono", (evSummary || "mode=" + nr.mode) + " -> " + nr.final_text)
        );
        nudgePanel.appendChild(resBox);
      }

      card.appendChild(nudgePanel);
      el.boardCards.appendChild(card);
    }
  }

  function renderOutbox() {
    const files = (state.data && state.data.outbox_files) || [];
    el.outboxCount.textContent = files.length + (files.length === 1 ? " file" : " files");
    el.outboxList.textContent = "";
    if (!files.length) {
      el.outboxList.appendChild(
        makeNode("div", "hint-text", "No approved nudge files in outbox/ (0 bytes written).")
      );
      return;
    }
    for (const file of files) {
      const wrap = makeNode("div", "outbox-file");
      wrap.appendChild(makeNode("div", "mono", "outbox/" + file.name));
      wrap.appendChild(makeNode("pre", null, file.content));
      el.outboxList.appendChild(wrap);
    }
  }

  function renderEvents() {
    const events = (state.data && state.data.events) || [];
    el.eventCount.textContent = events.length + " events";
    el.eventList.textContent = "";
    for (const ev of events) {
      const row = makeNode("div", "ledger-row");
      const top = makeNode("div", "ledger-row-top");
      top.appendChild(
        makeNode("span", "mono", ev.commitment_id + " · " + ev.op + " -> " + (ev.due || "none"))
      );
      top.appendChild(makeNode("span", "meta-pill", ev.note_id));
      row.appendChild(top);
      row.appendChild(
        makeNode("div", "muted mono", ev.provider + " / " + ev.model + " · " + ev.event_id)
      );
      row.appendChild(makeNode("p", "ledger-quote", '"' + ev.source_quote + '"'));
      el.eventList.appendChild(row);
    }
  }

  function renderFindings() {
    const findings = (state.data && state.data.findings) || [];
    el.findingsList.textContent = "";
    for (const item of findings) {
      const row = makeNode("div", "finding-row");
      const top = makeNode("div", "finding-row-top");
      top.appendChild(makeNode("strong", "mono", item.id));
      top.appendChild(makeNode("span", "meta-pill", item.status));
      row.appendChild(top);
      row.appendChild(makeNode("div", null, item.title));
      row.appendChild(makeNode("div", "muted mono", "test: " + item.test));
      row.appendChild(makeNode("div", "muted mono", "fix/doc: " + item.patch + " · " + item.doc));
      el.findingsList.appendChild(row);
    }
  }

  function renderState() {
    const data = state.data;
    if (!data) return;

    el.statNotes.textContent = data.board.note_count;
    el.statOpen.textContent = data.board.open_count;
    el.statFlagged.textContent = data.board.items.length;
    el.statKey.textContent = data.has_gemini_key ? "configured" : "not set";
    el.geminiOption.textContent = data.has_gemini_key
      ? "Gemini 3.5 Live"
      : "Gemini 3.5 Live (needs key)";

    renderBoardCards();
    renderOutbox();
    renderEvents();
    renderFindings();
  }

  function renderCorpusNote(noteId) {
    state.selectedNoteId = noteId;
    const note = state.corpusNotes.find((n) => n.note_id === noteId);
    el.corpusTabs.querySelectorAll("button").forEach((btn) => {
      btn.classList.toggle("btn-primary", btn.dataset.noteId === noteId);
      btn.classList.toggle("btn-secondary", btn.dataset.noteId !== noteId);
    });
    if (!note) return;
    el.corpusMeta.textContent =
      "note_id=" +
      note.note_id +
      " | meeting_date=" +
      note.meeting_date +
      " | sha256=" +
      note.sha256.slice(0, 16);
    el.corpusBody.textContent = note.text;
  }

  function renderCorpus() {
    el.corpusTabs.textContent = "";
    for (const note of state.corpusNotes) {
      const btn = makeNode("button", "btn btn-secondary btn-sm", note.note_id);
      btn.type = "button";
      btn.dataset.noteId = note.note_id;
      btn.addEventListener("click", () => renderCorpusNote(note.note_id));
      el.corpusTabs.appendChild(btn);
    }
    if (state.corpusNotes.length) {
      renderCorpusNote(state.selectedNoteId || state.corpusNotes[0].note_id);
    }
  }

  function renderTrace(trace) {
    el.ingestTraceBody.textContent = "";
    if (!trace || !trace.length) {
      el.ingestTraceCard.hidden = true;
      return;
    }
    for (const step of trace) {
      const row = makeNode("div", "trace-row");
      const top = makeNode("div", "trace-row-top");
      top.appendChild(makeNode("strong", "mono", step.note_id + " [" + step.status + "]"));
      const metrics = [];
      if (step.committed_events !== undefined) metrics.push("events=" + step.committed_events);
      if (step.calls !== undefined && step.calls !== null) metrics.push("calls=" + step.calls);
      if (step.in_tokens !== undefined && step.in_tokens !== null) {
        metrics.push("tokens=" + step.in_tokens);
      }
      if (step.ms !== undefined && step.ms !== null) metrics.push("ms=" + step.ms);
      top.appendChild(makeNode("span", "mono muted", metrics.join(" · ") || (step.detail || "")));
      row.appendChild(top);

      if (step.items && step.items.length) {
        for (const it of step.items) {
          row.appendChild(
            makeNode(
              "div",
              "muted mono",
              "  - [" +
                it.disposition +
                ":" +
                it.reason +
                "] " +
                it.op +
                " " +
                (it.commitment_id || "?") +
                " due=" +
                (it.due || "none")
            )
          );
        }
      }
      el.ingestTraceBody.appendChild(row);
    }
    el.ingestTraceCard.hidden = false;
  }

  async function loadInitial() {
    try {
      const [statePayload, corpusPayload] = await Promise.all([
        apiFetch("/api/state?as_of=" + encodeURIComponent(state.asOf)),
        apiFetch("/api/corpus"),
      ]);
      state.data = statePayload;
      state.corpusNotes = corpusPayload.notes || [];
      renderState();
      renderCorpus();
    } catch (err) {
      showError(err.message);
    }
  }

  async function refreshState() {
    state.data = await apiFetch("/api/state?as_of=" + encodeURIComponent(state.asOf));
    renderState();
  }

  async function runNudge(cid, allow, btn) {
    setBusy(btn, true, allow ? "Writing..." : "Denying...");
    try {
      const res = await apiFetch("/api/nudge", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          commitment_id: cid,
          as_of: state.asOf,
          allow: allow,
          mode: state.mode,
        }),
      });
      state.nudgeResults[cid] = res;
      if (state.data) {
        state.data.outbox_files = res.all_outbox || [];
      }
      renderState();
    } catch (err) {
      showError(err.message);
    } finally {
      setBusy(btn, false);
    }
  }

  el.resetDemoBtn.addEventListener("click", async () => {
    setBusy(el.resetDemoBtn, true, "Resetting...");
    try {
      const res = await apiFetch("/api/demo", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ as_of: state.asOf, mode: "offline" }),
      });
      state.nudgeResults = {};
      state.data = res.state;
      renderTrace(res.trace);
      renderState();
    } catch (err) {
      showError(err.message);
    } finally {
      setBusy(el.resetDemoBtn, false);
    }
  });

  el.runIngestBtn.addEventListener("click", async () => {
    const busyText = state.mode === "gemini" ? "Running Gemini..." : "Ingesting...";
    setBusy(el.runIngestBtn, true, busyText);
    try {
      const res = await apiFetch("/api/ingest", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mode: state.mode,
          as_of: state.asOf,
          reset: true,
        }),
      });
      state.nudgeResults = {};
      state.data = res.state;
      renderTrace(res.trace);
      renderState();
    } catch (err) {
      showError(err.message);
    } finally {
      setBusy(el.runIngestBtn, false);
    }
  });

  el.closeTraceBtn.addEventListener("click", () => {
    el.ingestTraceCard.hidden = true;
  });

  el.askForm.addEventListener("submit", async (evt) => {
    evt.preventDefault();
    const question = el.askInput.value.trim();
    if (!question) return;
    setBusy(el.askBtn, true, state.mode === "gemini" ? "Streaming..." : "Querying...");
    try {
      const res = await apiFetch("/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: question, mode: state.mode }),
      });
      el.askStatusList.textContent = "";
      for (const st of res.status_events || []) {
        el.askStatusList.appendChild(makeNode("span", "meta-pill", st));
      }
      el.askAnswer.textContent = res.final_text || "(empty reply)";
      el.askOutput.hidden = false;
    } catch (err) {
      showError(err.message);
    } finally {
      setBusy(el.askBtn, false);
    }
  });

  el.runHandoverBtn.addEventListener("click", async () => {
    setBusy(el.runHandoverBtn, true, "Running Handover...");
    try {
      const res = await apiFetch("/api/handover", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ as_of: state.asOf, mode: "offline" }),
      });
      el.handoverEmpty.hidden = true;
      el.handoverResult.hidden = false;
      el.handoverExportCount.textContent = "exported=" + res.exported_records + " records";
      el.handoverError.textContent =
        "upstream_import_succeeded=" +
        String(res.upstream_import_succeeded) +
        "\n" +
        (res.upstream_error || "No error");
      el.handoverRecoveredCount.textContent =
        "rebuilt_from_ledger=" +
        String(res.rebuilt_from_ledger) +
        " | active=" +
        res.target_active_count;
      el.handoverScope.textContent = res.scope;
    } catch (err) {
      showError(err.message);
    } finally {
      setBusy(el.runHandoverBtn, false);
    }
  });

  el.runAttributeBtn.addEventListener("click", async () => {
    const inject = el.injectFaultToggle.checked ? "skip-supersede" : null;
    const busyText = state.mode === "gemini" ? "Querying Gemini..." : "Evaluating Store...";
    setBusy(el.runAttributeBtn, true, busyText);
    try {
      const res = await apiFetch("/api/attribute", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode: state.mode, inject: inject }),
      });
      el.attrEmpty.hidden = true;
      el.attrTableWrap.hidden = false;
      el.attrModeNote.textContent =
        "mode=" + res.mode + " | inject=" + (res.inject || "none");
      el.attrTableBody.textContent = "";
      for (const row of res.rows || []) {
        const tr = document.createElement("tr");
        tr.appendChild(makeNode("td", "mono", row.commitment_id));
        tr.appendChild(makeNode("td", "mono", row.ledger_due || "none"));
        tr.appendChild(
          makeNode(
            "td",
            "mono",
            (row.store_active_dues || []).map((d) => d || "none").join(", ") || "empty"
          )
        );
        tr.appendChild(
          makeNode(
            "td",
            "mono",
            row.turn_memory_record_count === null ? "n/a" : String(row.turn_memory_record_count)
          )
        );
        tr.appendChild(
          makeNode(
            "td",
            "mono",
            row.turn_memory_truncated === null ? "n/a" : String(row.turn_memory_truncated)
          )
        );
        tr.appendChild(makeNode("td", "mono", row.model_due || "none"));
        const verdictTd = document.createElement("td");
        verdictTd.appendChild(makeNode("span", badgeClassForFlag(row.verdict), row.verdict));
        tr.appendChild(verdictTd);
        el.attrTableBody.appendChild(tr);
      }
    } catch (err) {
      showError(err.message);
    } finally {
      setBusy(el.runAttributeBtn, false);
    }
  });

  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  el.modeSelect.addEventListener("change", () => {
    state.mode = el.modeSelect.value;
    showError("");
  });

  el.asOfInput.addEventListener("change", async () => {
    if (!el.asOfInput.value) return;
    state.asOf = el.asOfInput.value;
    try {
      await refreshState();
    } catch (err) {
      showError(err.message);
    }
  });

  el.themeToggle.addEventListener("click", () => {
    const cur = document.documentElement.getAttribute("data-theme");
    applyTheme(cur === "dark" ? "light" : "dark");
  });

  document.addEventListener("keydown", (evt) => {
    const tag = evt.target && evt.target.tagName ? evt.target.tagName.toLowerCase() : "";
    if (tag === "input" || tag === "textarea" || tag === "select") return;
    if (evt.key === "1") switchTab("board");
    if (evt.key === "2") switchTab("attribution");
    if (evt.key === "3") switchTab("corpus");
  });

  initTheme();
  loadInitial();
})();
