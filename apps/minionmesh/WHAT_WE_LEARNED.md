# What We Learned — MinionMesh


Specific, reproducible feedback from building MinionMesh on OpenMinion
0.1.24 with a small local model:

1. **Tool grounding fails silently, and that is the biggest risk in the
   box.** With the default Ollama `tool_call_strategy: "fallback"`, our
   Researcher produced a fluent, cited-looking answer that was entirely
   parametric memory — including invented facts — and nothing in the run
   result, logs, or transcript flagged that zero tools had been called.
   We only caught it by inspecting the state store's event table.
   Suggestion: expose `tool_calls_made` on `AgentRunResult`, and consider
   a loud warning (or failure) when an agent that was given tools
   finishes without calling any.
2. **`native` strategy + imperative prompts is the combination that
   works at 1.5B.** A plain agent told "Use your tools now: first call
   list_sources, then call read_source…" executed both tools and quoted
   the source verbatim (verified, `examples/grounded_tool_test.py`).
   The same model in the larger pipeline runs still skipped tools or
   did not finish in reasonable time — grounding at this model size is
   best-effort, not guaranteed.
3. **The freshness gate can refuse offline tasks, with misleading
   wording.** Our Critic's historical fact-checking prompt was
   classified as freshness-sensitive (the classifier runs on the same
   configured model — a 1.5B classifier misfires), and the verification
   layer then forced a refusal claiming "live data" was missing. Nothing
   in the task involved current events. We found no `agents.json` switch
   to disable or tune this. Suggestion: a per-agent/per-profile
   `freshness: off` option, and refusal text that names the actual
   reason.
4. **`subagent()` semantics are unclear for profile-based setups.** The
   helper accepts no `agent_id` or `forced_tools`; children ran under
   the parent's profile (every session in the state store is
   `agent_id: coordinator`), and `turn.outcome` reported
   `a2a_completed_count: 0` even though the children did return text.
   Either the lineage accounting or the docs (or both) need a pass.
5. **`run_stream` does not stream (0.1.24).** It returns a finished
   `AgentRunResult`; iterating it raises `TypeError: 'AgentRunResult'
   object is not iterable` — after the full run has already executed.
   Either yield events or rename/document the behaviour.
6. **Latency on local models is dominated by internal calls.** A single
   short `agent.run` took 175 s; pipeline stages took 145–317 s; the
   two-tool test took 758 s. Each run makes several internal model calls
   (freshness classification, planning, execution, verification), each
   re-processing a large context on CPU. The shipped defaults
   (provider timeout 60 s, brain/chat turn timeouts 90 s/300 s) are far
   too small for this — we raised them to 900 s/1800 s. A "local model"
   config preset would save every Ollama user this discovery.
7. **Multi-agent configs require `default_agent` — and the error is
   good.** `UnknownProfileError` names the missing key and the valid
   profile ids. More errors like this one, please.
8. **Provider errors hide environmental causes.** A broken `no_proxy`
   (bracketed IPv6 entries inherited from our sandbox) surfaced only as
   `ProviderError: … InvalidURL: Invalid port: ':1]'` with no hint that
   proxy parsing was involved. Echoing the target URL and a proxy hint
   in the error would have saved real debugging time.
9. **Small cosmetic/schema warts.** Every `AgentRunResult.text` is
   prefixed with the profile name (`"coordinator: "`, `"researcher: "`)
   — callers must strip it. The generated `agents.json` writes an
   absolute `storage.path`, so a cloned config breaks on another
   machine until that line is edited. `openminion doctor` floods stdout
   with INFO bootstrap logs before its actual report.
10. **What worked well:** `pip install openminion` + `config init`
    got us from zero to a running agent quickly; the Ollama provider
    needs no credentials; `ProviderError` for a missing model is
    exemplary (type, HTTP status, model name, suggested action); the
    SQLite state store with typed events (`run.waiting_tool`,
    `turn.outcome`, `run.failed`) is an excellent debugging substrate —
    it is how we verified every claim in this README.
