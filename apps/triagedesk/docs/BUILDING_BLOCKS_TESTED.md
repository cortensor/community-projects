# Building Blocks Tested

TriageDesk was built to exercise the OpenMinion 0.1 building blocks that a
small, real project actually touches. Environment for all findings:
OpenMinion **0.1.25** (PyPI), Python 3.12, Linux x86-64, local model via
Ollama (`qwen2.5:3b`, CPU inference on a small shared sandbox: ~1.5 vCPU),
no cloud credentials.

**About the run reported here.** The completed demo run (8 Dec 2026) was
not one turn: the agent triaged all five sample issues across **three
turns in the same durable session** (17 tool calls total: `list_issues`
×4, `read_issue` ×8, `record_triage` ×5), because on this hardware a
single turn did not fit the runtime's turn-time budget (details in
finding 7). Every issue was recorded **exactly once** in the ledger; the
digest is rendered from it. Full terminal logs of every attempt —
including the failed ones — are in `demo-notes/`. We report the failures
because they are the useful part.

## Used, and worked

| Block | How it was used | Result |
| --- | --- | --- |
| Agent execution | `Agent(...)` + `agent.run(...)` driving a tool loop (list → read → record per issue) | Worked, with the turn-budget caveat in finding 7: 5 issues took 3 turns in one session; the model also sometimes batched reads (read 103/104/105, then recorded) instead of strictly alternating |
| Tools | Three custom `@tool` functions with typed signatures and docstrings | Worked **after** we renamed parameters to the names the model naturally passes (finding 6); schemas are generated from annotations |
| Permissions / action policy | `list_issues`/`read_issue` declared `min_scope="READ_ONLY", idempotent=True`; `record_triage` left as a plain write `@tool` | Worked exactly as documented: reads ran without a prompt; all 5 writes went through the approval callback |
| Approval callback | `agent.run(..., approval_callback=cb)` where `cb(action, payload, reason) -> bool` | Worked; the host could print, auto-approve (`--yes`), or prompt a human per write. Note the ordering quirk in finding 6: approval is requested *before* argument validation rejects a bad call |
| Sessions | Fixed `session_id="triagedesk-main"` across separate processes | State persisted (below), but model recall failed — see finding 10. The session spanned 3 triage turns + recall runs, all separate processes, and survived two sandbox VM replacements (state is on disk) |
| Memory / durable state | OpenMinion's SQLite state under `.openminion/` plus the project's own ledger | Worked; state survived process restarts and VM replacements with zero setup. `list_issues` being ledger-aware is what made multi-turn continuation safe |
| Provider abstraction | `ollama` provider, credential-free, `base_url` localhost | Worked; `setup --list-providers --json` gave a clean machine-readable catalog up front |
| Diagnostics | `openminion doctor --check-turn --json`, `status readiness` | Worked; structured findings with stable ids |
| Config | `openminion config init --provider ollama` → `.openminion/agents.json` | Worked; one command produced a complete, inspectable config. We then had to retune timeouts for CPU-only hardware (finding 2) |

## Rough edges and bugs found

1. **`pip install openminion` appears to hang on slow networks.**
   On a proxied connection, pip produced no output and no installed files
   for 6+ minutes (an `ESTABLISHED` proxy connection, nothing written).
   `uv pip install openminion` installed the identical tree in ~2 minutes.
   The README only documents pip/pipx/uv-tool paths. Suggest: mention `uv`
   as the fast path, or ship a lockfile-based install.

2. **Default timeouts are optimistic for CPU-only machines — measured.**
   `config init --provider ollama` defaults to `llama3.1` (8B) with
   `timeout_seconds: 60`. We retargeted to `qwen2.5:3b` and 240 s — still
   not enough: on ~1.5 shared vCPU, single provider calls took **19 s to
   8 min 50 s** (prompt prefill ≈ 12 tokens/s dominates; outputs were
   short). The 240 s provider timeout cancelled calls mid-generation
   (Ollama logged them as HTTP 500). We ended at provider timeout 1500 s
   and `brain_turn_timeout_seconds` 3600. Suggest: probe the machine at
   setup time, or default the Ollama model to a 3B-class model with a
   CPU-realistic timeout and a note.

3. **`openminion doctor` reports an identity-bundle error on a fresh
   config with no remediation hint.** First run of
   `doctor --check-turn --json` includes
   `identity bundle root not found: .../.openminion/identity/agents/openminion`
   in the bundle diagnostics. Nothing in the output says whether SDK-only
   users can ignore it (we could — runs worked). Suggest: downgrade to a
   warning with a "safe to ignore when …" note, or create the bundle during
   `config init`.

4. **The config file is large for a first-run experience.** The generated
   `agents.json` is ~300 lines; the three fields a beginner actually needs
   (provider, model, timeout) are buried among gateway/telemetry/channel
   settings. Suggest: a commented or layered example, or
   `openminion config set providers.ollama.model …` style CLI edits.

5. **Python SDK discovery requires reading package source.** The README's
   Python example is good, but it never states how `Agent()` resolves its
   config (profile name, `config_path`, `agent_id`) — the generated profile
   is named `openminion`, which is not obvious. We confirmed the lazy-export
   surface (`openminion/__init__.py`) by reading the installed package.
   Suggest: one short "SDK configuration resolution" section in the docs.

6. **Argument validation is strict, name-exact, and gives the model no
   corrective hint — and approval runs before validation.**
   Our `read_issue(issue_id: str)` was called by the model as
   `read_issue(id="ISSUE-101")` — the word used everywhere in the docstring
   and instructions ("by its id"). The runtime rejected it with
   `INVALID_ARGUMENT` and the loop never recovered on its own: the error
   does not tell the model which argument name *is* expected. (The
   `schema_exposure: "stub_first"` default likely contributes: the model
   guesses from prose before it sees the full schema.) We renamed the
   parameter to `id` and spelled out all six required arguments in the
   instructions; after that, every call validated. A second call that
   omitted a required argument (`next_action`) showed an ordering quirk:
   **our approval callback was invoked and approved the write before
   validation rejected it** — a human could approve a call that then
   fails. Suggest: validate arguments before asking for approval, and
   include the expected signature in the validation error fed back to the
   model.

7. **Turn-time budgets stop long loops mid-work — continuation works,
   but the task wording is load-bearing.**
   Turn 1 stopped with the runtime's own message: *"Stopped: turn time
   limit reached (1500s/1500s). Continue in a new turn to resume, or
   narrow the scope."* Resuming in a new turn of the same session worked
   exactly as advertised (the ledger made it idempotent). Two sharp
   edges, though:
   - Rephrasing the task on the continuation ("triage the next 2 issues"
     instead of the original "every untriaged issue") was **rejected by
     the task-context guard**: *"I could not safely update the task
     conditions. Please restate the current task and its required
     conditions."* Continuation turns must repeat the original task
     verbatim — nothing documents this.
   - Turn 2 ended with *"[act] closure judgment unavailable; turn marked
     unverified and stopped"* — **after** its write had already landed.
     The closure judge is a single point of failure at the end of a long
     turn; the host cannot tell from the reply alone whether side effects
     happened (we verified in the ledger). Suggest: report landed tool
     effects in the stop message.

8. **Environment note (httpx layer, not OpenMinion itself): bracketed
   IPv6 entries in `NO_PROXY` break all provider calls.**
   This sandbox exports `NO_PROXY` containing entries like `[::1]` and
   `[fd8b:…::1]`. httpx's env parsing throws `InvalidURL: Invalid port:
   ':1]'` for *every* request — including to `127.0.0.1` — so the first
   demo runs failed before any model call with a generic provider error.
   Sanitizing `NO_PROXY=localhost,127.0.0.1` fixed it. Worth a docs note
   for container/sandbox users, since the failing layer is invisible from
   the error message.

9. **`@tool` functions remain directly callable — undocumented, and great.**
   The decorated functions keep their Python callability, which made the
   tool layer unit-testable without a model (14 tests). Worth documenting
   as a supported testing pattern.

10. **Session state persists; session *recall* through the model did
    not.** After all 5 issues were recorded, we ran the documented
    `--recall` mode in a new process: *"which issues did you triage, and
    which single one had the highest priority?"* The agent answered:
    *"Based on the current session, no issues were triaged yet as there
    are no untriaged issues listed. Therefore, I cannot provide
    information on which issues were triaged…"* — while the ledger held
    all 5 completed records. A first recall attempt called `list_issues`,
    got "no untriaged issues remain", and likewise concluded nothing had
    happened. The per-turn context (~3.6k tokens of summary/recent
    messages, per the telemetry manifests) evidently did not carry the
    per-issue outcomes into the new turn, and the model filled the gap
    with a confident wrong answer instead of saying it didn't know. The
    durable, trustworthy memory in this architecture turned out to be the
    application's own work log (our ledger + digest), not the model's
    session recall. Full recall log: `demo-notes/demo-run-recall.txt`.
    Suggest: either carry structured turn outcomes (tool effects) into
    later turns' context, or document that session recall is best-effort
    and applications must keep their own work log — which is what we now
    recommend in LEARNINGS.md.

## Model-quality note (not an SDK issue)

The workflow mechanics completed end-to-end, but a 3B local model is a
weak triager: it filed 3 of 5 issues under `other` (a how-to question, a
docs typo, and a genuine search bug), twice wrote a meta next-action
("Record the triage decision for ISSUE-101 in the ledger."), and once
included the reporter's username as a label. Priorities were defensible
throughout (P0 crash, P2 feature request, P3 for the rest). The SDK held
up its side; classification nuance is where a larger model earns its
keep. The ledger in `triage_state/` is the model's unedited output.

## Not used

MCP, A2A, daemon/rooms, skills, and Cortensor Portal were out of scope for
this small project; Portal is optional for qualification and we had no
access credentials. Nothing in the core path pushed us toward them.
