# Repro Scribe

**An OpenMinion agent that turns a failing command into a bug report maintainers can act on, and that checks itself.**

[![ci](https://github.com/swiftbotlabs/repro-scribe/actions/workflows/ci.yml/badge.svg)](https://github.com/swiftbotlabs/repro-scribe/actions/workflows/ci.yml)
· OpenMinion 0.1.23 and 0.1.27 · 33 offline tests · 13-check probe · [9-case benchmark on real failures](https://github.com/swiftbotlabs/repro-scribe/blob/main/bench/RESULTS.md)
· [34-run dedup benchmark vs keyword and single-model baselines](https://github.com/swiftbotlabs/repro-scribe/blob/main/bench/dedup/README.md)
· upstream fix [openminion#812](https://github.com/OpenMinion/openminion/pull/812) merged

**What it shows that triage bots don't:** it does not classify a report someone already wrote. It runs the failing command itself
on a clean install, searches the tracker with two models that must agree, and refuses to save any claim the tool output doesn't
back. On 9 real OpenMinion failures (18 Dec 2026, final code) every duplicate call it made was right (4 of 4), it called no false
duplicate on the two problems nobody had filed (F12, F13), and the self-check passed all nine reports. It found 4 of the 6 known
duplicates as DUP: recall is its weak side, and the numbers say so. A separate dedup benchmark (18 failures, 34 runs, half of
them with the true duplicate held out of the tracker) compares that decision with a keyword search and with each model alone:
agreement made 8 duplicate calls, all right, and no false duplicate in the 18 cases where the right answer was "no duplicate";
a keyword search called a false duplicate in all 18 (1 even with its cut-off picked in hindsight, at 6 of 16 recall), and one of the
two models alone in 4. The other model alone was as precise with more recall (12 of 16 vs 8 of 16): with a model you trust,
`--consensus 1` is the better setting, and the numbers say so.

| System (same evidence, same frozen tracker; [method](https://github.com/swiftbotlabs/repro-scribe/blob/main/bench/dedup/README.md)) | Duplicate calls right | Known duplicates found as DUP | True duplicate shown at all (DUP or RELATED) | False duplicates in 18 "no duplicate" cases |
|---|---|---|---|---|
| Keyword search, top hit = duplicate | 8 of 34 (24%) | 8 of 16 | 8 of 16 | 18 |
| Keyword search, best score cut-off picked in hindsight | 6 of 8 (75%) | 6 of 16 | 6 of 16 | 1 |
| One model alone: qwen4-35b-a3b | 13 of 13 | 12 of 16 | 13 of 16 | 0 |
| One model alone: nemotron-3-ultra | 8 of 13 (62%) | 8 of 16 | 9 of 16 | 4 |
| **Repro Scribe, both must agree** | **8 of 8** | 8 of 16 | **13 of 16** | **0** |

**Try it with one command** (Python 3.11+, [uv](https://docs.astral.sh/uv/); no key, no network beyond the install):

```bash
uvx --python 3.11 --from git+https://github.com/swiftbotlabs/repro-scribe repro-scribe probe --backend loopback   # 13/13
uvx --python 3.11 --from git+https://github.com/swiftbotlabs/repro-scribe repro-scribe --backend loopback \
  --consensus 2 --approve yes --command "openminion doctor --json"                                             # saves a report
```

**Demo (2:32, narrated):** [docs/repro-scribe-demo.mp4](https://github.com/swiftbotlabs/repro-scribe/blob/main/docs/repro-scribe-demo.mp4). The pipeline, a live Cortensor Portal run (real
gateway ledger with Portal request ids), the 13-check probe, and the findings.

Give it the command that fails and one sentence about what you expected. Five OpenMinion agents work in turn:
1. an **investigator** captures the environment and reproduces the failure itself, in a fresh temp directory with an empty
   OpenMinion home (a clean install), with an allowlist (only `openminion` or `python`, no shell, 60 s). Its progress streams live.
   If the command does *not* fail, it hands the case to a **needs-info** peer that writes the questions to ask the reporter;
2. one or two **duplicate hunters** (sub-agents, read-only search tools only, one per Portal model) search issues and pull requests
   and record a verdict; a match is a duplicate only when every hunter says so (`--consensus 2`);
3. a **writer** returns a typed `BugReport` (pydantic);
4. plain Python **cross-checks the report against what the tools really returned** (failure shown or not? exit code? environment
   from the tool, not invented? did a search run? every duplicate a real search hit that the hunters confirmed?) and saves an overclaiming report as `*.REJECTED.md`;
5. a **publisher** whose only tool writes the draft, so OpenMinion's action policy asks a human first; a **MemoryBundle** of drafts
   answers a repeat of the same command without any model call and flags a new command that fails the same way.

Every model request goes through a small **gateway** in front of Cortensor Portal (`repro_scribe/gateway.py`): alias routing
(gemma4 / oss-20b), retries with backoff on 429/5xx/timeouts, a circuit breaker that rests a failing alias, and a JSONL ledger of
every request with the Portal `x-request-id` of every attempt (never message text or headers). The same gateway has an offline
**loopback** mode, a scripted model, so the whole SDK pipeline runs with no key and no network.

Why: the Cortensor hackathon wants reproducible bug reports for OpenMinion, and the cheapest bad report is a duplicate. The
benchmark below measures exactly that on nine real failures; the first three real runs (19 Nov) are kept further down.

## Benchmark: 9 real failures on OpenMinion 0.1.27 (18 Dec 2026)

Nine commands on `openminion==0.1.27`, each reproduced by hand first: six failures already filed by others or by us, two failures
nobody had filed, and one control command that works. Ground truth is hand-labelled against a frozen snapshot of all 464 OpenMinion
issues (18 Dec), and every run searches that snapshot, so the result can be re-checked. Method: [bench/README.md](https://github.com/swiftbotlabs/repro-scribe/blob/main/bench/README.md).

**Run 3, the final code** (18 Dec, all nine cases; two free models on NVIDIA's OpenAI-compatible endpoint, one per duplicate
hunter: `qwen/qwen4-35b-a3b` and `nvidia/nemotron-3-ultra-550b-a55b`, pinned with `--pin-models` so a rate-limited hunter is never
moved onto the other model; `--consensus 2`). Recomputed from `bench/runs/2026-12-18-nvidia-full/results.jsonl` by `bench/score.py`:

| Measure | Run 1 (Gemini, code before the fixes) | Run 3 (final code) |
|---|---|---|
| Failing commands reproduced on a clean install, right exit code | 8 of 8; control correctly "not reproduced" | **8 of 8**; control correctly "not reproduced" |
| Duplicate calls right after 2-model consensus | 3 of 3 | **4 of 4** (#1088, #1023, #1022, #811) |
| Duplicate calls right for one hunter alone | 8 of 9 | 10 of 10 |
| Known duplicates found as DUP | 3 of 6 | **4 of 6**; #853 as RELATED (one hunter said DUP, the other found nothing); #573 missed |
| False duplicates on the two unfiled bugs | 0 (weak: hunter turns failed) | **0**, with both hunters' verdicts in (only RELATED: #591, #603, #1255 / #882, #1088) |
| Reports rejected by the self-check | 3 of 9 | **0 of 9** |
| Hunter turns lost to provider errors | 6 of 18 (no retry yet) | 0 of 18 (5 failed tries retried in a fresh session) |

**The three cases run 1 rejected, before and after.** `status tools` daemon: rejected (writer named #1255 as a duplicate nobody
confirmed, environment line without the SDK version) → saved, no duplicate, #1255 listed as RELATED. `tasks list` INFO logs:
rejected (writer named #882 as a duplicate) → saved, #882 RELATED. `version --json` control: rejected (writer named #1088 on a
command that works) → saved as "not reproduced" with questions for the reporter, #1088 RELATED only. What fixed them: hunters
retried in a fresh session, the captured environment line handed to the writer verbatim, needs-info questions written even when the
model's handoff produces nothing. The self-check itself did not change. Run 1 and run 3 used different models (the Gemini free
quota was gone), so this before/after mixes the code change with a model change.

**What run 3 cost.** 216 min for nine cases, 309 model requests; the free endpoint answered 161 attempts with 429 (rate limit, the
key was shared with the dedup run) and 85 timed out; the gateway retried them on the same model, and the 11 requests that still
failed were caught by the step retries. In 5 cases the model skipped an
evidence tool (`capture_environment`) and plain Python ran it, as the trace records.

**Run 1** (18 Dec, Gemini free tier, one model per duplicate hunter: `gemini-flash-lite-latest` and `gemini-3.1-flash-lite`,
`--consensus 2`; 43 min for all nine, 246 model requests). Recomputed from `bench/runs/2026-12-18-gemini/results.jsonl` by
`bench/score.py`:

| Measure | Result |
|---|---|
| Failing commands reproduced on a clean install, with the right exit code | **8 of 8**; the control is correctly "not reproduced" |
| Duplicate calls that were right, after 2-model consensus | **3 of 3** |
| The same for one hunter alone, before consensus | 8 of 9: one hunter called #1171 a duplicate of the `output_type` case; the other model disagreed, so it stayed RELATED |
| Known duplicates found | 3 of 6 as DUP (#1088, #1023, #811); 1 as RELATED (#567/#1022: the hunters each picked a different true duplicate); 2 missed (#573, #853) |
| False duplicates on the two unfiled bugs | 0 (weak evidence: on both, at least one hunter's turn failed, see below) |
| Reports saved / rejected by the self-check | 6 / 3 |

| Case | Truth | Result | Time |
|---|---|---|---|
| `openminion doctor --json` | #573, #1088 | DUP #1088, both hunters | 136 s |
| `openminion sessions list` | #573 | reproduced, no duplicate found (missed) | 242 s |
| `openminion verify` | #1023 | DUP #1023, both hunters | 128 s |
| reply starts with the agent id (`bench/cases/reply_prefix.py`) | #567, #1022 | RELATED #567 and #1022 (hunters split) | 337 s |
| long instructions cut (`instructions_cut.py`) | #811 | DUP #811, both hunters | 336 s |
| `output_type` schema not sent (`output_type_schema.py`) | #853 | RELATED #803, #1170, #1171 (missed #853) | 270 s |
| `status tools` leaves a daemon running (`status_tools_daemon.py`) | **new** | reproduced; report rejected (see below) | 299 s |
| `tasks list` INFO logs on stderr (`list_info_logs.py`) | **new** | reproduced; report rejected (see below) | 312 s |
| `openminion version --json` (control) | works | "not reproduced"; report rejected (see below) | 548 s |

**What went wrong, all of it.** On Gemini's OpenAI-compatible endpoint, 4 investigator turns and 6 of 18 hunter turns ended in a
provider error ("unsupported tool", F14); 3 times the model skipped an evidence tool and plain Python ran it. The self-check rejected
3 reports, each for a real overclaim: with both hunters failed, the writer still named search hit #1255 as a duplicate of the daemon
bug and left the openminion version out of the environment line; it named #882 (related, not a duplicate) for the logging bug; and
it named #1088 on the control. None of the three was saved as a draft. What changed after run 1: a failed hunter is retried in a
fresh session (up to 3 tries), the needs-info questions are written even when the model forgets the handoff, and the writer gets
the captured environment line verbatim. A first rerun of those three cases on Gemini ran out of free-tier quota during the first
case (`bench/runs/2026-12-18-rerun-rejected/NOTE.md`); run 3 above is the complete rerun.

**Run 2** of all nine on that final code stopped after one case (`doctor --json`: DUP #1088 again, report saved) when the free tier's
daily quota for both models ran out at 10:18 UTC (`bench/runs/2026-12-18-gemini-run2-stopped/NOTE.md`, ledger kept).

Development runs on the same cases (`bench/runs/dev-2026-12-18-*`) hardened the pipeline; the search was not tuned per case.


## Try it offline in one minute (no key, no network)

```bash
python3.11 -m venv .venv && . .venv/bin/activate
pip install -e ".[test]"                     # openminion 0.1.27 (0.1.23 also tested), pydantic, pytest
pytest -q                                    # 33 offline tests: the full SDK pipeline on the loopback model, gateway, probe, bench
repro-scribe probe --backend loopback        # 13 building blocks, ~10 s, 13/13 PASS
repro-scribe --backend loopback --consensus 2 --approve yes --command "openminion doctor --json"
```

The same three steps run in GitHub Actions on every push, once per OpenMinion version (`.github/workflows/ci.yml`). Forgot to
activate the venv? That works too since v0.3.0: `reproduce` finds the `openminion` installed next to the interpreter (there is a
test for it, and CI runs the tests without activating anything).

Loopback answers like a model (it calls each offered tool once, fills OpenMinion's internal structured steps from their schemas,
writes the BugReport only from the evidence in its message) and reads GitHub search results from a recorded fixture
(`repro_scribe/fixtures/search.json`). It proves the wiring, not model quality: use Portal or your own provider for that.

## Run it on Cortensor Portal

```bash
export CORTENSOR_API_KEY=ctp_...             # free key: portal.cortensor.network
repro-scribe --backend portal --models oss-20b,gemma4 --consensus 2 --timeout 900 \
  --command "openminion doctor --json" --note "With --json I expect JSON on stdout even when the config is missing."
repro-scribe probe --backend portal --only agent_run,tool_call,output_type
```

`--backend portal` writes an OpenMinion home with OpenMinion's own `cortensor-portal` setup preset and points it at the local
gateway. The ledger lands in `runs/<time>-portal.ledger.jsonl`. `examples/portal-run/live2/` is our complete live run (20 Nov 2026:
61 min, 19 Portal requests, 13 retried, 9 rerouted, report saved): it also showed the model skipping tools, which the self-check now
rejects (WHAT_WE_LEARNED.md F11). Plan for minutes per agent turn on Portal today.

**Portal on 18 Dec, measured, not hoped for.** We tried a short Portal run for the benchmark's new-bug case
(`bench/runs/2026-12-18-portal/`): 10 Portal requests in 41 min, 4 answered, the rest were read timeouts at 150 s or 502s for
model-output validation (F10: "function not advertised", "tool arguments do not match the schema"; request ids in the ledger), and the
hunter's turn hit the 900 s turn timeout (exit 4, `FAILED.trace.json` keeps everything collected). A two-check live probe
(`bench/runs/2026-12-18-portal-probe/`) timed out the same way. Later that day we ran the dedup benchmark's hunters on Portal
for three cases (`bench/dedup/runs/2026-12-18-portal/NOTE.md`): in 88 minutes Portal answered **2 of 51 attempts**; the rest were
read timeouts (24), F10 502s for model output Portal itself rejected (18: "tool arguments do not match the advertised schema",
"function not advertised"), F11 502s with no required tool call (2) and "router capacity full" 503s (5). Every attempt's request id is
listed there. A full run under 5 minutes on Portal is not possible at today's latency; the 20 Nov complete run is the Portal
evidence, and the gateway is why it finished.

### The gateway on its own

The gateway is a separate tool any OpenMinion app on Portal can use, with no Repro Scribe code involved:

```bash
repro-scribe-gateway --upstream portal --models gemma4,oss-20b --port 8790 --ledger portal.ledger.jsonl
# point the app's OpenAI-compatible base_url at http://127.0.0.1:8790/v1; Ctrl-C prints requests, retries, reroutes, request ids
```

`--upstream loopback` runs it with the offline scripted model, `--upstream <url>` in front of any OpenAI-compatible endpoint.
A test starts it as its own process, sends a request and checks the ledger never stores message text.

## SDK feature → where it is used

| Feature | OpenMinion SDK call | Where in Repro Scribe | Checked by |
|---|---|---|---|
| Agent turns | `Agent(instructions, model, name, session_id).run()` | all five agents (`cli.py`) | probe `agent_run`, pipeline tests |
| Tools | `@tool(min_scope="READ_ONLY", idempotent=...)` | `reproduce`, `capture_environment`, `find_existing_issues`, `find_related_prs`, `record_verdict` | probe `tool_call`, `test_offline.py` |
| Forced tool | `Agent(forced_tools=["reproduce"])` | investigator always reproduces first | probe `forced_tools`; pipeline test asserts the first call |
| Streaming progress | `Agent.run_stream(on_delta=...)` | live `[investigator +5.0s] tool_started reproduce` lines | probe `run_stream` |
| Sub-agents | `subagent(parent, tools=[...], model=..., timeout_seconds=...)` | 1-3 duplicate hunters with read-only tools, own sessions | probe `subagent` (lineage + allowlist), pipeline test |
| Handoff | `Handoff(target=peer, name="transfer_to_needs_info")` | not-reproduced cases go to the needs-info peer | probe `handoff`, `test_a_failure_that_does_not_reproduce…` |
| Human approval | `run(approval_callback=...)`, action policy `require_confirm` | publisher's `save_draft` (`--approve ask/yes/no`); handoff auto-allowed by name only | probes `approval_deny` / `approval_allow`, `test_a_human_no…` |
| Typed output | `Agent(output_type=BugReport)`, `AgentOutputValidationError` | writer | probe `output_type` |
| Sessions | `session_id`, `AgentRunResult.session_id/run_id` | investigator session shared across runs; hunters get a fresh one per run | probe `sessions` |
| Memory | `MemoryBundle`, `export_bundle/save_bundle/load_bundle` | cross-run dedup: same command → no model call; same failure signature → flagged | probe `memory_bundle`, `test_memory_answers…` |
| Errors | `ProviderError`, `TurnTimeoutError` | exit codes 1 / 4; gateway request id surfaces in the message | probe `provider_error` |
| Providers / Portal | `openminion setup --provider cortensor-portal`, `Agent(model="gemma4"/"oss-20b")` | gateway backend, per-hunter model for consensus | probe `gateway_failover`, live run |

## Run it on any OpenAI-compatible model (free tiers included)

```bash
export GEMINI_API_KEY=...                    # Gemini free tier, as in the benchmark
repro-scribe --backend openai --upstream-url https://generativelanguage.googleapis.com/v1beta/openai \
  --upstream-key-env GEMINI_API_KEY --models gemini-flash-lite-latest,gemini-3.1-flash-lite --min-interval 4 \
  --consensus 2 --issues-snapshot bundled --command "openminion verify" --note "verify should pass on a pip install."
```

The gateway paces requests (`--min-interval`), honours a 429's `Retry-After` before retrying, reroutes to the other model when one
is overloaded, and logs every request. `--issues-snapshot bundled` searches the frozen 18 Dec 2026 snapshot of all 464 OpenMinion
issues instead of the live GitHub API (no rate limit, repeatable); leave it out to search live.

## Run it with your own OpenMinion provider

```bash
export GEMINI_API_KEY=...                    # free tier is enough
openminion setup --provider gemini --model gemini-flash-lite-latest --no-chat
repro-scribe --command "openminion doctor --json" --note "With --json I expect JSON on stdout even when the config is missing."
# -> reports/<title>.md, plus <title>.trace.json with every tool call, approvals, hunter verdicts and the self-check result
```

Any OpenMinion provider works (`--backend config`, the default; `--agent <profile>` to pick one).

## First real runs (Gemini free tier, 19 Nov 2026, OpenMinion 0.1.23)

| Command (fresh install) | Reproduced | Duplicate found | Time | Report |
|---|---|---|---|---|
| `openminion doctor --json` | yes, exit 2, plain text instead of JSON | #573 | 67 s | [report](https://github.com/swiftbotlabs/repro-scribe/blob/main/examples/reports/cli-openminion-doctor-json-prints-error-to-stderr-instead-of.md) |
| `openminion sessions list` | yes, exit 1 | #573 | 39 s | [report](https://github.com/swiftbotlabs/repro-scribe/blob/main/examples/reports/cli-openminion-sessions-list-fails-on-fresh-install-with-mis.md) |
| `openminion run hello` | yes, exit 2 | #573 | 86 s | [report](https://github.com/swiftbotlabs/repro-scribe/blob/main/examples/reports/cli-config-file-not-found-on-fresh-install.md) |

Each report has a `.trace.json` next to it: tool calls in order, their full results, the self-check verdict and the timing.

## Exit codes

0 report accepted and saved, 3 report rejected by the self-check, 2 model output did not fit the schema, 1 provider error,
4 turn timeout, 5 already drafted (memory, no model call), 6 not saved (the human said no, or the publisher failed).

See [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md) for what each SDK piece did and [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md)
/ [FEEDBACK.md](FEEDBACK.md) for fifteen findings with repros (F1-F15).

## Safety

`reproduce` never runs a shell, never runs anything but `openminion`/`python`, works in a throwaway directory and a throwaway
OpenMinion home, and times out after 60 s. The issue search is read-only and unauthenticated. Reports are drafts: saving needs a human yes, filing is a human step. The gateway
listens on 127.0.0.1 only and its ledger stores request shapes and ids, never prompts, replies or keys.

License: MIT.
