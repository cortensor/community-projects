# Release Pin Checker (OpenMinion agent)

Cortensor Hackathon #5 entry. An agent on the OpenMinion 0.1 Python SDK that answers one question a release manager
asks before an upgrade: **wherever this project downloads a prebuilt release (a static library, a binary), is the
file checked against a pinned SHA-256, and do the pins match the digests GitHub reports for that release?**

It found a real gap on its first real target. In `gonka-ai/gonka` at `aa3c763` (the v0.2.17 upgrade branch), the
`gonka-ai/wasmvm v2.2.10-gonka.1` static libraries were pinned and checked in the Dockerfiles, but four Makefile
downloads skipped the check and the Darwin archive had no pin. The same agent passes the head of the fix PR.

| Target | Release | Verdict | Used assets pinned | Downloads without a check |
|---|---|---|---|---|
| `gonka-ai/gonka@aa3c763` | `gonka-ai/wasmvm v2.2.10-gonka.1` | FAIL | 2 of 3 | 4 (`inference-chain/Makefile:53, 261, 278, 297`) |
| `emilhuseyn/gonka@f1c5b12` (head of the fix PR) | `CosmWasm/wasmvm v2.2.11` | PASS | 3 of 3 | 0 |

Reports: [`reports/gonka-aa3c763ab814.md`](reports/gonka-aa3c763ab814.md), [`reports/gonka-f1c5b1207134.md`](reports/gonka-f1c5b1207134.md).
Run transcripts and SDK event timelines from 17 Dec 2026: [`runs/`](runs/).
Upstream follow-up: gonka-ai/gonka#2036 (review comment) and gonka-ai/gonka#2291 (the fix PR, open). While the fix PR
waited, Gonka moved to the official `CosmWasm/wasmvm v2.2.11`, and the PR was rebased onto it; that is why run 2 checks
a different release.

Demo video (2 min 46 s, rendered from the real run output, captions, no voice): link on the BUIDL page and in the
hackathon PR; how it was made: [`VIDEO.md`](VIDEO.md).

## How it works

```
user: producer repo + tag, consumer repo + ref
  -> OpenMinion Agent (local qwen/qwen3-4b through LM Studio's OpenAI-compatible endpoint)
       tool check_release_pins  (READ_ONLY, idempotent)
         - GitHub release API: asset names, sizes, SHA-256 digests, uploader, immutable flag
         - consumer tree at ref: Dockerfiles, Makefiles, *.mk, *.sh first, CI YAML last (up to 200 files)
         - variables that hold the release URL, followed through assignments and `print NAME` helpers
         - every curl/wget of those URLs, and whether a sha256sum -c / shasum -c / expected-hash compare follows
         - returns facts plus a `problems` list (unpinned used assets, unchecked downloads)
       tool write_report (READ_ONLY; takes only the fix bullets)
         - verdict, asset table and unchecked lines are rendered from the scan by code
         - the model writes the "suggested fixes"; code adds any problem the model left out, marked as such
  -> agent.py prints the model's answer, then the verdict line read back from the report file
```

The split is deliberate. A 4B local model rewrote one checked line as unchecked when it wrote the whole report, and
in the 17 Dec runs its chat summary listed 3 unchecked downloads where the scan found 4. Facts come from `pinscan.py`;
the model plans the two tool calls and explains. See "What we learned".

## Run it

Requirements: Python 3.11+, a model behind an OpenAI-compatible endpoint. Tested on Windows 11, Python 3.13,
LM Studio with `qwen/qwen3-4b` (16k context), `openminion==0.1.27`.

```bash
python -m venv .venv
.venv/Scripts/python -m pip install "openminion==0.1.27"      # Linux/macOS: .venv/bin/python
lms server start && lms load qwen/qwen3-4b --context-length 16384    # or start the server in the LM Studio app
```

Windows (cmd):

```bat
set LMSTUDIO_API_KEY=lm-studio
set OPENMINION_HOME=%CD%\demo
.venv\Scripts\python agent.py gonka-ai/wasmvm v2.2.10-gonka.1 gonka-ai/gonka aa3c763ab814aa1af9694de76df6fe7dabd3ef50
```

Linux/macOS:

```bash
export LMSTUDIO_API_KEY=lm-studio OPENMINION_HOME="$PWD/demo"
.venv/bin/python agent.py gonka-ai/wasmvm v2.2.10-gonka.1 gonka-ai/gonka aa3c763ab814aa1af9694de76df6fe7dabd3ef50
```

`demo/.openminion/agents.json` points the `openai` provider at `http://localhost:1234/v1` and keeps OpenMinion's
state under `demo/.openminion/` (git-ignored). `LMSTUDIO_API_KEY` can be any value for LM Studio. An optional
`GITHUB_TOKEN` raises the GitHub API rate limit; without it, one check uses about 4 API calls plus raw file reads.
Any other OpenMinion provider works by changing the config (`openminion setup --list-providers`).

Exit codes: 0 verified turn, 1 failed or unverified turn (the message says which), 2 usage.

## One working example

`demo.cmd` runs both checks above. Expected output of run 1 (abridged from [`runs/run1-retry.txt`](runs/run1-retry.txt)):

```
openminion: ... (the model's summary) ...
session: pins-gonka-ai_gonka-aa3c763ab814aa1af9694de76df6fe7dabd3ef50-1 | run_state: completed
report: reports\gonka-aa3c763ab814.md
**Verdict: FAIL**. 3 release assets, 3 used here, 2 of them pinned; 8 download sites, 4 without a checksum check. Release immutable: False. Files scanned: 200.
```

One check takes 30-60 s end to end on our machine: about 8 s of scanning, the rest is model calls.
`python timeline.py <session id>` prints what OpenMinion did during a check (model calls by purpose, tool calls,
policy decisions, the closure judge), read from the local session store.

## OpenMinion SDK workflow

`agent.py` builds one `Agent(instructions, tools, session_id, config_path)` per check and calls `agent.run(prompt)`.

1. **Tools.** `check_release_pins` and `write_report` are plain Python functions with `@tool(min_scope="READ_ONLY")`.
   The SDK builds their schemas from type hints and docstrings; the action policy allows read-only tools without a
   confirmation prompt (`policy.applied ... ALLOW` in the timeline). `write_report` writes only inside `reports/`
   with a name derived from the query.
2. **Model.** The `openai` provider adapter with a custom `base_url` talks to LM Studio. The adaptive act loop has the
   model call `check_release_pins`, then `write_report`, then answer.
3. **Sessions.** The session id is derived from consumer and ref, so re-running a check continues the same durable
   session (the run 1 retry in `runs/` is the second turn of the same session).
4. **Results.** `AgentRunResult.text`, `run_state` and `metadata["error_code"]` decide the exit code; the verdict is read
   back from the report file, never from the model's text.

## Building blocks tested

| Block | Used for | What worked | What did not |
|---|---|---|---|
| `Agent` + `@tool` (Python SDK) | two tools, one turn | Schemas from type hints and docstrings were right; the 4B model called both tools with correct arguments in all 15 turns we ran on 17 Dec (30 of 30 tool calls succeeded). | - |
| Action policy, `min_scope="READ_ONLY"` | no prompts for read-only tools | Works as documented; each call shows `ALLOW: Read-only operation allowed by default`. | - |
| Provider config, `openai` adapter + `base_url` | local LM Studio | Works. | Needs a dummy key env var even when the server has no auth. |
| `tool_call_strategy` native / hybrid | qwen3-4b | Both work. | - |
| Durable sessions (`session_id`) | one session per consumer/ref | Re-runs continue the session. On 0.1.27 a session survives a turn timeout during a tool call. | On 0.1.23 that timeout poisoned the session for good: openminion#797 (our report). |
| Turn timeout (`runtime.chat_turn_timeout_seconds`) | a slow network tool | Configurable. | Default 90 s; the error does not name the key. |
| Closure judge (0.1.27) | runs after every turn | Usually closes the turn. | Failed 4 of 15 turns we ran on 0.1.27 with `closure judgment unavailable`, after both tools had finished; see Bugs. |
| `AgentRunResult` | exit code | `metadata["error_code"]` and `error_details` carry the reason. | `run_state` is `completed` for those failed turns; the failure text comes back as `result.text`. |
| Session store (`state/brain/sessions.db`) | `timeline.py` | Every model call, tool call, policy decision and closure verdict is recorded with timestamps. | Not a public API, so the reader may break between releases. |

## What we learned

1. **Let code own the facts, let the model explain.** On 17 Dec the model's own chat summary of run 1 listed three
   unchecked downloads where the scan found four, and in all three FAIL runs with the final prompt its fix list skipped `Makefile:297`. The report
   was still right, because the verdict and tables are rendered from the scan and the checker appends any problem the
   model's bullets do not mention. For small local models this split is the difference between a useful report and a
   wrong one; an SDK helper for "tool output that the final answer must cover" would make it easy to adopt.
2. **Most of a turn's model time is runtime overhead on a small model.** A two-tool check costs 6-7 model calls per
   turn: fact extraction (`reflect`), `entry`, a freshness classifier, 2-3 `act` calls and the closure judge. By the
   event timestamps the three calls the task did not ask for take 15-21 s of a 32-45 s turn on a local 4B model
   ([`runs/run2-timeline.txt`](runs/run2-timeline.txt)). Suggestion: per-`Agent` switches for fact extraction, the
   freshness classifier and the closure judge, documented in `agents.json`. (The brain options have an
   `auto_fact_extraction_config.enabled` flag, but the generated `agents.json` does not show it; we found no switch for
   the other two.)
3. **The closure judge can void a finished turn.** When it fails, the tools have already run and the report is on
   disk, yet the turn ends as an error whose text replaces the answer. Treat a judge failure as "unverified" metadata
   on a successful turn, or drop the bad memory reference, rather than failing the turn (openminion#1119, #1152).
4. **Fail with the session, not the provider.** On 0.1.23 a local transcript check was reported as a provider failure
   and the reason code was lost (part of #797). On 0.1.27 the `closure_error_type` is passed through in
   `error_details`, which made the next problem quick to find.
5. **The default 90 s turn budget is short for network tools.** Our first scan took about 120 s (200 files fetched one
   by one); we made the tool fetch in parallel (now about 8 s) and raised `runtime.chat_turn_timeout_seconds`.
6. **Supply-chain sanity of the SDK itself.** Installing `openminion` pulls `sophiagraph` and `graphfakos`, and the
   `animations` extra names `unicode-animatio`. All three are published from the `openminion` GitHub organisation
   (checked on PyPI and GitHub), so no typosquat, but the unusual names are worth a line in the install docs.

## Bugs

### openminion/openminion#797: a timeout during a tool call left the session unusable (reported by us)

- **Version / environment:** openminion 0.1.23 (pip), Python 3.13, Windows 11, LM Studio `qwen/qwen3-4b`, `openai`
  adapter, `tool_call_strategy: native`.
- **Steps:** [`repro_timeout_session.py`](repro_timeout_session.py) with a copy of `demo/.openminion/agents.json` where
  `runtime.chat_turn_timeout_seconds` is 20. The tool sleeps 40 s; the script runs three turns in one session.
- **Expected:** after the timeout, the next run in the session works or reports the earlier timeout.
- **Actual (0.1.23):** run 1 `TurnTimeoutError`; runs 2 and 3, and every later run in that session, even
  `run("hello")`, fail with `ProviderError: INVALID_ARGUMENT ... (Tool transcript invariant failed)`. A new
  `session_id` works. The store showed run 1 with `run.running` and no terminal event.
- **Evidence:** the issue text ([`issue-timeout-session.md`](issue-timeout-session.md)) with outputs and the event rows.
- **Status:** a maintainer confirmed it on 19 Nov 2026. The fix was written by another contributor, LBCron, in
  openminion/openminion#801 ("close pending tool transcript calls on interrupted turns"), merged into `dev` as
  `a71db39` on 21 Nov 2026. The report was ours and the fix was theirs, so this entry claims no fix-PR bonus.
- **Re-test on 0.1.27 (17 Dec 2026):** fixed for the user. After the timeout, the next two turns in the same session
  answered normally ([`runs/repro-797-on-0.1.27.txt`](runs/repro-797-on-0.1.27.txt)). One rough edge remains: the
  recovery that #801 added logged `brain.tool_transcript.recovery_failed ... closed=0 error_type=ProgrammingError`
  (`sqlite3.ProgrammingError: Cannot operate on a closed database`), so the interrupted call was not closed in the
  store; later turns still worked. We have not filed this separately yet.

### Closure judge voids finished turns (seen on 0.1.27; already reported by others)

- **Steps:** run `agent.py` as above on 0.1.27, several times.
- **Expected:** a turn whose tools succeeded and whose answer is final ends as completed.
- **Actual:** 4 of 15 turns ended with `[act] closure judgment unavailable; turn marked unverified and stopped`, after
  both tool calls had succeeded. The session store records `brain.closure_gate.failed` with
  `judge memory use references unavailable memory` three times (`closure_error_type: ValueError`) and
  `LLM did not return structured output` once (`RuntimeError`). Before each judge call it records
  `context.phase_hints.filtered` with `dropped_keys: ["available_memory_refs"]` (timeline:
  [`runs/run1-timeline.txt`](runs/run1-timeline.txt), turn 1).
- **Reported by others:** openminion/openminion#1119 (model-written `memory_use_refs` make the validator raise) and
  #1152 (the judge hint filter drops `available_memory_refs`); #1207 covers `run_state` being `completed` for such
  turns. We add another model and platform (qwen3-4b, Windows) and a rate (4 of 15).
- **Workaround in this repo:** `agent.py` reports the failure, confirms the report on disk, exits 1 and asks for a
  re-run; the re-run continues the same session.

## Limitations

- A URL built from a version variable (`.../download/$(WASMVM_VERSION)/...`) is not expanded, so such downloads are
  not found; the verdict is then `NO DOWNLOAD FOUND (inconclusive)`, not PASS. Current `gonka-ai/gonka` main is an
  example.
- At most 200 build files per ref; CI YAML is read last.
- An asset counts as used only when its full release URL appears in the consumer.

## Files

- `agent.py`: the OpenMinion agent and its two tools
- `pinscan.py`: deterministic scan (GitHub API, raw files, download-site detection)
- `timeline.py`: prints what OpenMinion did during a check, from the local session store
- `demo.cmd`: the two demo runs
- `demo/.openminion/agents.json`: OpenMinion config (LM Studio provider, 600 s turn limit)
- `repro_timeout_session.py`, `issue-timeout-session.md`: repro and report for openminion#797
- `reports/`: the two reports and the raw scan of the last run
- `runs/`: transcripts, raw scans and SDK timelines of the 17 Dec 2026 runs, and the #797 re-test
- `VIDEO.md`, `video/render_demo.py`: how the demo video is rendered from `runs/` and `reports/`
- `STATUS.md`, `RELEASE.md`, `PROJECTS.yml`: status, changelog and project entry for `cortensor/community-projects`
- `SUBMISSION.md`: the hackathon PR text and the DoraHacks BUIDL fields; `assets/logo.png`: BUIDL logo

Prepared with AI assistance (Claude Code); the runs and outputs were produced on our machine. Licence: Apache-2.0,
same as OpenMinion.
