# MinionMesh — a multi-agent research desk built on OpenMinion

MinionMesh is a small, fully local research desk built with the **OpenMinion
0.1 Python SDK** for Cortensor Hackathon #5. Three cooperating agents answer a
research question from a bundled corpus — and, importantly, they *check* the
answer before it is delivered:

1. **Researcher** — reads the corpus through custom OpenMinion tools and
   extracts a numbered list of factual claims, each cited to its source file,
   plus a short summary.
2. **Critic** — re-reads the sources, marks every Researcher claim
   SUPPORTED / UNSUPPORTED / CONTRADICTED, and separately fact-checks five
   "popular claims" that circulate in low-quality articles (the corpus ships
   one deliberately unverified clipping file so the Critic has real traps to
   catch).
3. **Coordinator** — merges only the supported claims into a final Markdown
   brief, with a "Treat with caution" section for everything the Critic
   rejected. A follow-up question in the same session then probes whether the
   Coordinator remembers the verdicts.

The bundled corpus is four short, self-written reference notes about the
history, physics, and city use of the bicycle (plus the unverified clippings
file). Swap the corpus and the question, and the same desk works for any small
document set.

## The OpenMinion SDK workflow we used

- **Config first.** `openminion config init --provider ollama` generates a
  project-local `agents.json`. We ship a patched copy in
  `openminion/.openminion/agents.json` with three agent profiles
  (`researcher`, `critic`, `coordinator`), the Ollama provider pointed at a
  local model (`qwen2.5:1.5b`), and turn timeouts raised for CPU inference.
- **Agents from Python.** Each desk member is an `openminion.Agent` created
  with `config_path=...` + `agent_id=...` (selecting its config profile) and
  its own `instructions`. The Coordinator also gets a fixed `session_id`, so
  its conversation persists in OpenMinion's local state store and a follow-up
  question can probe its memory of the brief it just wrote.
- **Delegation — tested, then redesigned.** Our first two recorded runs built
  the Researcher and Critic with the SDK's `subagent()` helper as delegated
  children of the Coordinator. On a small local model those children never
  emitted a tool call and answered from parametric memory instead (both
  transcripts are kept in `examples/`). The shipped desk therefore constructs
  the three agents as plain `Agent` objects with imperative, tool-first user
  prompts — the pattern that did produce verified tool calls. "What We
  Learned" has the details.
- **Custom tools.** Corpus access goes through two tools declared with the
  `@tool(min_scope="READ_ONLY", idempotent=True)` decorator
  (`list_sources`, `read_source`). Because they are read-only, OpenMinion's
  default action policy executes them without a confirmation prompt.
  `read_source` refuses paths outside the corpus directory.
- **Results.** Every run returns an `AgentRunResult` with `.text`,
  `.session_id`, `.run_id`, and run metadata — the desk prints these into the
  transcript so the workflow is inspectable end to end.
- **Streaming & errors.** `examples/probes.py` exercises `run_stream`, a
  non-existent model (provider error path), and a tool called with a missing
  file (tool error path), and records exactly what the SDK surfaces.

## Setup

Requirements: Python 3.11+, [Ollama](https://ollama.com) running locally.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt          # openminion==0.1.24

ollama pull qwen2.5:1.5b                 # the local model used for our runs
ollama serve                             # if not already running
```

The shipped config's `storage.path` is an absolute path from the machine
where the runs were recorded. If you clone this elsewhere, either edit that
one line in `openminion/.openminion/agents.json`, or regenerate the config
and re-apply the three profile/model/timeout edits:

```bash
OPENMINION_HOME=$PWD/openminion openminion config init --provider ollama
```

No API keys, accounts, tokens, or hosted services are needed: the model runs
on your own machine through OpenMinion's built-in Ollama provider. (Any other
OpenMinion provider works too — change `provider`/`model` in `agents.json`.)

## Run

```bash
python -m minionmesh.desk                      # default bicycle question
python -m minionmesh.desk "Your own question"  # any question the corpus can answer
python examples/probes.py                      # streaming + error-handling probes
```

The desk writes the final brief to `output/brief.md` and prints a full
transcript. A recorded real run is in
[`examples/run_transcript.txt`](examples/run_transcript.txt), its brief in
[`examples/brief.md`](examples/brief.md), and the probe results in
[`examples/probes_output.txt`](examples/probes_output.txt).

## Building Blocks Tested

Everything below was genuinely executed against a local Ollama model
(`qwen2.5:1.5b`) — evidence in `examples/run_transcript.txt`,
`examples/run1_fallback_transcript.txt`, `examples/probes_output.txt`, and
`examples/cli_surfaces.txt`. The credential-free echo provider was never
used as a stand-in for a model.

| Building block | How we exercised it | Result |
| --- | --- | --- |
| Agent creation from config profiles | `Agent(config_path=…, agent_id="researcher"/"critic"/"coordinator")` with per-agent `instructions` | Works; profiles select provider/model per agent |
| Custom tools via `@tool` | `list_sources`, `read_source` declared with `@tool(min_scope="READ_ONLY", idempotent=True)` | Tools execute and return corpus text (verified via the state store's `run.waiting_tool` events in two separate runs) |
| Tool-call strategies | Same desk run under `fallback` (default) and `native` | `fallback`: zero tool calls with qwen2.5:1.5b. `native`: tools fired in the focused test and in probe 3 |
| `subagent()` delegation | Researcher + Critic created as delegated children of the Coordinator (first two recorded runs) | Runs complete, but children inherit the parent profile (all sessions recorded `agent_id` "coordinator"), `a2a_completed_count` stayed 0, and the children never called their tools |
| Sessions / memory | Fixed `session_id` for the Coordinator; a follow-up question in the same session after the brief | Session persists in the local state store; follow-up answered from session context (in run 1 it answered gibberish — the underlying brief was itself unfiltered) |
| `run_stream` | `examples/probes.py` probe 1 | In 0.1.24 it returns a completed `AgentRunResult`, not an event iterator — iterating it raises `TypeError` after the run finishes |
| Provider error handling | Probe 2: agent pointed at `qwen2.5:99b-does-not-exist` | Clean `ProviderError` with the underlying HTTP 404 in the message; state store records `run.failed` |
| Tool error handling | Probe 3: `read_source("99_missing.md")` directly and via an agent | Direct: `FileNotFoundError` listing the available sources. Via agent: tool executed, error fed back, agent relayed it accurately |
| `forced_tools` | One researcher run with `forced_tools=["list_sources", "read_source"]` | Inconclusive: stopped after 20 min with no tool event recorded |
| CLI surfaces | `openminion --version`, `config init`, `tools list`, `doctor` | Captured in `examples/cli_surfaces.txt` |
| State store / events | Read `openminion.db` (`events`, `sessions`, `turn.outcome`) to verify tool calls and run outcomes | Became our ground truth for "did the tool really run?" |

## What We Learned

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

## Project layout

```
corpus/                 the four source documents (incl. unverified clippings)
minionmesh/tools.py     @tool-declared corpus tools
minionmesh/desk.py      Coordinator/Researcher/Critic pipeline (plain Agents)
openminion/             project-local OpenMinion config (agents.json)
examples/               probes.py + recorded run transcript, brief, probe output
demo/                   demo video + narration/frame assets
```

## License

MIT (see `LICENSE`). Built for Cortensor Hackathon #5 on DoraHacks.
OpenMinion is Apache-2.0 licensed by its authors; this project is an
independent work that uses it as a library.
