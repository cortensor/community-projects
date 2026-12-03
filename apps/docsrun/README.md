# docsrun

Runs every code example in the OpenMinion 0.1.25 docs exactly as written, sorts each failure by cause with rules, a pseudo-terminal re-run and an OpenMinion agent, and counts a fix only after it runs.

**Live:** https://hk-2418.fly.dev (open any failing example and press *Run this example live*)

**Demo video (1:44):** https://hk-2418.fly.dev/video

## The numbers

<!-- numbers:start -->
- **78 of 167** examples in the OpenMinion 0.1.25 docs ran as written (36 pages, tag 19ec40cd).
- The other 89: has a value to fill in 45, interactive or long-running 21, needs an earlier step 7, needs a key, service or extra 5, docs are wrong for 0.1.25 4, partial snippet, not meant to run alone 3, model answer did not fit 2, cause unclear 2.
- Rules explained 74; the OpenMinion agent investigated 15 and gave a verdict on 15.
- Fixes proven by re-running them in the sandbox: agent **0 of 4** proposed; one-call baseline (same facts, no tools) 0 of 2.
- Verdict category matches the author's hand label: agent 10 of 15, one-call baseline 12 of 15.
- Model: hk-llm-relay gpt-6-luna; 432 agent model calls, median 66.7 s per investigation, review took 2861 s. Source: `web/data/numbers.json`.
<!-- numbers:end -->

On this docs set the agent did not beat one model call with the same facts, and none of its fixes passed: three were prose instructions rather than code and one kept placeholders. The evidence steps (running every example, the pseudo-terminal re-run, running every fix) did the work. Details: FINDINGS.md, section 8.

Every number above and on the site comes from one file, `web/data/numbers.json`, written by `docsrun publish` from the recorded review (`web/data/items/*.json` holds each example's run, verdict, agent steps and request ids).

## How it works

1. **Extract** (`docsrun/extract.py`): fenced Python blocks, shell lines that start with `openminion` or run an example script, and runnable scripts under `examples/`. Setup lines earlier on the page (variable assignments, `export`, `cd`, file copies) run once, in page order, and their shell state carries to the examples after them. An example script that a page already runs is not run a second time on its own.
2. **Run as written** (`docsrun/sandbox.py`, `baseline.py`): one fresh sandbox per page (temporary HOME, copy of the docs tree as working directory, openminion 0.1.25, a provider configured with `openminion setup --provider cortensor-portal` unless the page sets one up itself). Examples on a page run in order. No edits, no retries.
3. **Explain** (`triage.py`, `investigate.py`): rules take the obvious failures (placeholders, files of the reader's own, missing credentials, servers that keep serving, snippets that use names they never define). A command that fails by printing its usage, or a bare interactive launch, is run again in a pseudo-terminal: if it then waits for input, it is interactive by design. The rest go to an OpenMinion agent, with the pseudo-terminal result as one more fact.
4. **Prove**: when the agent says the docs are wrong it must give corrected code; docsrun runs it in the same sandbox. A fix counts only if the re-run passes and the fix still runs the example itself (its command, or most of its Python calls), not just the steps before it. If a docs-bug verdict's fix does not pass, a fresh agent session gets the case plus that result and answers once more; both answers are kept in the record.
5. **Compare** (`oneshot.py`): the same facts go to one model call with no tools. Its fixes are run the same way.

### The OpenMinion SDK workflow

```python
with Agent(instructions=INSTRUCTIONS,                 # short: 0.1.25 cuts long instructions (see findings)
           tools=[get_case, read_docs, cli_help, search_source, run_candidate],
           forced_tools=["get_case"],                 # the case facts arrive as the first tool result
           output_type=Verdict,                       # Pydantic: category, explanation, evidence, fixed_code
           config_path=cfg, session_id=f"docsrun-{item.id}") as agent:
    res = agent.run(ASK, timeout_seconds=240, approval_callback=inv.approve)
```

- `get_case`, `read_docs`, `cli_help`, `search_source` are `@tool(min_scope="READ_ONLY", idempotent=True)`: they run without asking.
- `run_candidate` is a write tool: OpenMinion asks `approval_callback` before every call; docsrun approves sandbox runs only and records each decision.
- `agents.json` turns off memory, reflection and fact extraction for these one-shot investigations and raises the token budget (`docsrun/agent_home.py`).
- Model calls go through `docsrun/pacer.py`: under the relay's rate limit, 429s retried, every request id recorded. Sandbox code gets a local URL and a dummy key; the pacer adds the real key.

### The site

`docsrun/web.py` (standard library only) serves `web/`: a static page, the recorded run, and one live run at a time (`POST /api/run/<example id>`), which repeats steps 2 to 4 for one example on the server.

## Reproduce

```bash
git clone https://github.com/ToukoUrsin/docsrun && cd docsrun
python3.12 -m venv .venv && .venv/bin/pip install openminion==0.1.25
git clone --depth 1 --branch v0.1.25 https://github.com/openminion/openminion corpus
export DOCSRUN_MODEL_BASE_URL=https://api.openai.com/v1 DOCSRUN_MODEL_API_KEY=sk-... DOCSRUN_MODEL=gpt-4.1-mini
.venv/bin/python -m docsrun.cli extract corpus --out items.json
.venv/bin/python -m docsrun.cli review corpus --items items.json --out review.json       # + rules, agent, one-call baseline
.venv/bin/python -m docsrun.cli publish review.json --labels labels.json --out web/data --readme README.md
PORT=8080 DOCSRUN_CORPUS=corpus DOCSRUN_VENV_BIN=.venv/bin .venv/bin/python -m docsrun.web
```

Any OpenAI-compatible endpoint can be set, Cortensor Portal included (`DOCSRUN_AGENT_MODEL_BASE_URL=https://api.cortensor.app/v1`, `DOCSRUN_AGENT_MODEL=gemma4`, `DOCSRUN_AGENT_MODEL_API_KEY=$CORTENSOR_API_KEY` sends only the agent there). On 2026-12-03 Portal was too slow for the agent's turns; see FINDINGS.md. Unit tests, no network: `python -m unittest discover -s tests`. Repros for the findings: `repro/` (two shell scripts, three Python scripts against a local mock model; all offline).

## Findings about OpenMinion

Full write-up with steps, expected and actual results: [FINDINGS.md](FINDINGS.md) and the site's Findings page. Product feedback in priority order: [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md).

1. `setup` writes a config the bare `openminion` command never reads (`repro/setup_cwd.sh`).
2. `Agent(instructions=...)` is cut to about 640 characters, silently (`repro/instructions_cut.py`; open upstream as #811).
3. One SDK turn costs 7 to 8 model calls (see upstream #777).
4. `output_type` is never shown to the model (`repro/output_schema.py`; open upstream as #853).
5. Cortensor Portal: default turns timed out on 2026-12-03 (request ids in FINDINGS.md).
6. `openminion --dir` without a terminal prints usage and no error (`repro/dir_no_tty.sh`).
7. Tool calls replayed under dotted names break OpenAI-compatible APIs, so "remember X" fails (`repro/tool_name_history.py`).

## Real, synthetic, simulated

- Real: every run, verdict, fix and request id in `web/data` comes from one recorded review of the unmodified OpenMinion 0.1.25 docs (tag `19ec40cd`), run with docsrun 067d2e0 on the author's machine (paths to its Python packages are shown as `<venv>/`). Live runs on the site are real runs on the server.
- Model: the recorded review and the live site use gpt-6-luna through a capped OpenAI-compatible relay. The Cortensor Portal measurements in FINDINGS.md are separate real runs, with request ids.
- Nothing is simulated. Three repros (`repro/instructions_cut.py`, `output_schema.py`, `tool_name_history.py`) use a local stand-in model to show what OpenMinion sends; the failures they show were first seen in the real review.
- The verdict accuracy line compares against labels the author assigned by hand (`labels.json`), after reading each failure's output and, for most, the verdicts. Treat it as one reader's check, not a blind benchmark. Five labels were changed after docsrun's pseudo-terminal re-run showed a different cause than the author had assumed; each changed label says so in its note.

## Limits

- The sandbox is a temporary directory with resource limits, not a container. Fine for a project's own docs; do not point it at untrusted ones.
- "Ran as written" means exit code 0. An example that exits 0 with an unhelpful answer counts as ran (`examples/sdk/sessions.py` asked a clarifying question and exited 0).
- Verdict categories are a model's judgement, and they vary between runs; the proven-fix count is not, because each fix was run.
- Fix checks run the proposed fix as written. A fix written as prose fails on its first word; the site says so on that example. In the recorded review the baseline's fix for `examples/providers/README.md:63` was the right command but its check could not reach the model endpoint (connection refused), a docsrun fault.
- The rules and the agent's instructions were written while looking at this same docs set, so the numbers are not a held-out test.
- Live runs take one example on its own, so an example that depends on an earlier step can fail live and pass in the recorded page run.
- The live site allows one run at a time and a daily ceiling, because model calls are capped.

Built by Touko Ursin with AI agents (Claude). MIT licence.
