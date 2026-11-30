# ChangeWatch — a Git change-impact analyst on OpenMinion

ChangeWatch reviews a Git change range and produces an evidence-linked
change-impact report. Deterministic read-only tools collect the diff, a
coordinator agent delegates per-cluster review to bounded subagents, each
returns a Pydantic-validated risk review, and a separate publisher agent —
reachable only through an approval-gated handoff — is the only component
allowed to write the report file.

Built on the **OpenMinion 0.1 Python SDK** (openminion 0.1.24) for the
Cortensor Hackathon #5. Everything runs against a **real local model** —
no hosted API key is required.

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1. Serve a local model (either route)
#    Route A (any normal-memory host): Ollama
ollama pull qwen2.5:1.5b
openminion setup --provider ollama --model qwen2.5:1.5b --no-chat
#    Route B (tight-memory hosts): llama.cpp server + custom endpoint —
#    see "Model routes" below; this is the route the recorded runs used.

# 2. Analyse a change range (publication is denied unless approved)
python changewatch.py /path/to/repo v1..v2 --out report.md            # gate denies: nothing written, exit 4
python changewatch.py /path/to/repo v1..v2 --out report.md --approve-writes
python changewatch.py /path/to/repo v1..v2 --out report.md --demo-gate  # deny once, then approve
```

OpenMinion state is kept inside the project (`.openminion/`) unless
`OPENMINION_HOME` / `OPENMINION_DATA_ROOT` are set in the environment.

## How it works

| Stage | What happens | OpenMinion blocks |
| --- | --- | --- |
| Collect | `git log` / `git diff` facts and per-file stats are gathered by plain Python; files are clustered deterministically by directory | Tools (deterministic layer) |
| Ground | The change summary is collected deterministically from the same function the git tool wraps and inlined as evidence; a coordinator `Agent` (tools `get_change_summary` / `get_file_diff`, `min_scope="READ_ONLY"`, `idempotent=True`) narrates a ≤3-sentence overview from those facts in a named per-repo session. (The original wording was refused by the SDK's freshness guard — FINDINGS.md F7.) | Agent execution, Tools, Permissions, Sessions |
| Delegate | One bounded `subagent()` per file cluster returns a `FileClusterReview`. The 1.5B local model could not reliably produce it through the SDK's `output_type=` path, so reviewers get prose + one literal JSON example and the reply is extracted and validated with Pydantic (`changewatch/structured.py`); failures are retried with a short prompt, then reported — never silently dropped (FINDINGS.md F8) | Delegation, Structured output, Error handling |
| Compose | A coordinator composes the headline, overall risk, recommendations the same tolerant way; if the model fails three times, a deterministic intro is assembled from the validated reviews and the report says so. The delta against the previous run's profile is never model-written: it is derived from the stored profile + the git facts (FINDINGS.md F10), and a headline that echoes the previous run verbatim is replaced with a deterministic one. | Structured output, Memory (see below) |
| Publish | A `Handoff` moves a one-sentence publish instruction to a separate publisher `Agent` (in a fresh session, so the report's pricing language cannot trip the freshness guard); an `approval_callback` allows or denies the transfer. Only the publisher holds the `write_report` tool (`min_scope="WRITE"`), a no-arg tool that writes the pipeline-staged report — the content never passes through model tokens, so it cannot be corrupted by re-typing (FINDINGS.md F9). Approved attempts are retried; if every approved attempt still fails, the pipeline writes the already-rendered, already-hashed markdown deterministically — only after an approved attempt, so the gate still holds. The summary records `published_via: "handoff" \| "deterministic-fallback"`. | Delegation (Handoff), Permissions |

Every report carries a run header: `openminion doctor` summary,
provider/model, session id, per-stage timings, and every typed SDK error
encountered (`ProviderError`, `TurnTimeoutError`,
`AgentOutputValidationError`).

### Cross-run memory — measured, then designed around

The original design relied on the named session to remember the previous
report. We probed that assumption directly (two processes, one
`session_id`, remember/recall): the session and its transcript **do**
persist in storage, but the recall answer was confabulated from ambient
workspace context, and the SDK's `memory_records` stayed empty
(FINDINGS.md F5, upstream issue #896). ChangeWatch therefore carries the
previous run's structured profile explicitly — `runs/profiles/<repo>-<range>.json`
(one file per range, so re-running a range never makes a run its own
"previous run")
is written after each analysis and handed to the composer as data on the
next run. The second report for a repository leads with what changed
since the first. Sessions are still used within a run (ground + compose
share one named session per repo).

## Model routes

ChangeWatch is provider-neutral; the recorded evidence runs used
**Route B** because this build VM shares its RAM with other tenants and
Ollama's load pre-check refused both models we pulled (see BUILDLOG.md).

- **Route A — Ollama (documented default):** `ollama pull qwen2.5:1.5b`
  (or `qwen2.5:3b` with more RAM), then
  `openminion setup --provider ollama --model qwen2.5:1.5b --no-chat`.
- **Route B — llama.cpp (recorded runs):** serve
  `qwen2.5-1.5b-instruct-q4_k_m.gguf` with
  `llama-server --jinja -c 24576 --cache-type-k q8_0 --cache-type-v q8_0 --alias qwen2.5-1.5b-instruct`
  (port 8080), then run the schema shim that strips `pattern` keys the
  server's GBNF converter rejects (FINDINGS.md F6):
  `python scripts/schema_shim.py 8081 8080`, then
  `openminion setup --provider custom-openai-compatible --base-url http://127.0.0.1:8081/v1 --model qwen2.5-1.5b-instruct --no-chat`
  with any dummy `OPENAI_COMPATIBLE_API_KEY` (FINDINGS.md F4).
- **Required config tweak for slow local models:** raise the provider's
  `timeout_seconds` from the default 60 to 1200 in `agents.json`
  (FINDINGS.md F3), and note the `NO_PROXY` workaround in
  `changewatch.py` (FINDINGS.md F2) if your environment sets one.

## Building Blocks Tested

- **Agent execution** — coordinator + publisher agents, multi-turn runs, `Agent` as a context manager
- **Models** — provider-neutral config; local Ollama preset and a custom OpenAI-compatible endpoint (llama.cpp) exercised with the same code
- **Tools** — `@tool(min_scope="READ_ONLY", idempotent=True)` git tools; a `min_scope="WRITE"` report tool; `forced_tools` for the grounding call
- **Permissions** — `approval_callback` allow/deny paths on the publisher handoff; scope separation (analyst is read-only, only the publisher can write)
- **Sessions** — named per-repo `session_id` shared across agent instances within a run; cross-process persistence probed (F5)
- **Memory** — cross-run repo profile carried explicitly after the session-recall probe (F5); delta section in second-run reports
- **Delegation** — `subagent()` per file cluster with per-subagent timeouts; `Handoff` to the publisher agent
- **Structured output** — Pydantic models at every model stage (`FileClusterReview`, `ReportIntro`), validated after tolerant JSON extraction from prose replies (the SDK's `output_type=` path proved unreliable on the 1.5B local model — FINDINGS.md F8); the validation-failure path is exercised and retried
- **Error handling** — typed errors (`ProviderError`, `TurnTimeoutError`, `AgentOutputValidationError`) caught per stage and recorded in the run header
- **Diagnostics** — `openminion doctor` output in every report header; per-stage timings and token stats logged

## What We Learned

See [FINDINGS.md](FINDINGS.md) for the full reports with repros. Filed as
issues on openminion/openminion (fix PRs follow the event's
issue-first-then-confirm rule):

- **F2 (#897)** — every provider call fails with
  `InvalidURL: Invalid port: ':1]'` when `NO_PROXY` contains a bare `::1`:
  the provider transport's hardcoded `trust_env=True` meets httpx's
  `NO_PROXY` parsing. Root-caused to a minimal httpx-only repro;
  ChangeWatch ships the sanitising workaround.
- **F5 (#896)** — cross-process session recall confabulates despite the
  transcript persisting; `memory_records` is never written; one inbound
  message is appended five times during a single turn.
- **F3 (#898)** — the default provider `timeout_seconds` (60) assumes
  hosted latency and silently kills slow local-model turns.
- **F4 (#899)** — non-interactive `setup` demands a credential env var
  even for keyless loopback endpoints.
- **F1** — `ollama pull` CLI stalled silently behind this VM's proxy
  while the equivalent HTTP API pull worked (upstream of OpenMinion;
  recorded for reproducibility).
- **F6 (#900)** — the SDK injects a `task_update` argument into every
  tool schema; its nested `pattern: "^[\\w.-]+$"` cannot be converted
  to GBNF by llama.cpp, so every tool call failed with HTTP 400 until
  a loopback shim stripped `pattern` keys in transit.
- **F7 (#909)** — `forced_tools` can end a turn with 0 tool calls: the
  freshness guard refused a static git-diff summary as
  time-sensitive, and the `tool <name>` direct-request form does not
  execute on this provider/model either — the entry call still needs
  the model to emit the tool call.
- **F8** — `output_type=` structured output is unreliable on the 1.5B
  local model: three reviewer attempts returned an internal decide
  payload, a freshness refusal, and a runtime-stats dump instead of
  the requested JSON (not filed separately — F7 covers the
  freshness-guard interaction; the workaround is
  `changewatch/structured.py`).
- **F9** — the gated publish failed stochastically when the delegator
  had to carry the ~2–3 KB report text through the handoff (deny pass
  emitted the tool call, approve pass refused in prose). Workaround:
  the publisher's `write_report` is a no-arg tool writing the
  pipeline-staged report; the boundary (WRITE-scope, publisher-only,
  approval-gated) is unchanged. Run 2 then showed a harder mode: all
  four handoff attempts refused by the freshness guard (the
  delegator shared the pipeline session, whose pricing transcript
  reads as a finance question), `forced_tools` never firing. Since
  then the delegator runs in a fresh session and, if every approved
  attempt still fails, the pipeline writes the staged report
  deterministically — only after an approved attempt, so the gate
  still holds; the run summary records which route published. The
  fresh session did not prevent later refusals, and one allowed
  handoff still died in the publisher's turn ("Tool execution
  failed") — the fallback is what makes the pipeline deliver. Our
  own bug, found in run 2c: the publish loop once treated any
  existing file as published, so a stale report short-circuited the
  run; it now requires the file to byte-match this run's markdown.
- **F10** — the composer confabulated the cross-run delta 2 times in
  3 runs ("No changes..." contradicting its own change set; "No new
  risk areas..." saying nothing) and once echoed the previous run's
  review as the headline. The delta is now derived
  deterministically from the stored profile + git facts, and an
  echoed headline is replaced — both covered by deterministic tests.

## Tests

```bash
python -m pytest tests/ -q          # deterministic suite
CHANGEWATCH_LIVE=1 python -m pytest tests/test_live_smoke.py -q   # needs a live model server
```

## Demo fixtures and sample reports

`python examples/make_fixture.py` builds `examples/fixture-shop`, a tiny
repo with three tags: `v1..v2` changes pricing behaviour with no test
change; `v2..v3` fixes it and adds the missing test. The sample reports in
`examples/reports/` are real ChangeWatch runs over those ranges; the
matching run logs are in `runs/`.

## License

MIT — see [LICENSE](LICENSE).
