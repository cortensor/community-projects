# GitHub Issue Triage Agent

A small, working agent built on the **OpenMinion 0.1 Python SDK**
(`openminion==0.1.22`) for Cortensor Hackathon #5. It performs one
useful, repeatable workflow end to end:

1. **Fetch** a GitHub repo's open issues from the real GitHub REST API
   (public repos need no auth; pull requests are filtered out).
2. **Triage** each new issue with a model-backed agent into a structured
   verdict — category (`bug` / `feature` / `question` / `docs` /
   `other`), priority (`P0`–`P3`), a one-line rationale, a needs-info
   flag, and a draft reply a maintainer could post.
3. **Assemble** a Markdown triage report deterministically in Python
   (no model involved, so the format is stable and unit-tested).
4. **Save** the report only after explicit **human approval** — the
   CLI asks first (interactively, or `--yes` for scripted runs) and
   then writes the file itself. The saved file is verified
   byte-for-byte against the assembled report.

A local memory store (`triage-state.json`) remembers which issues were
already triaged per repo, so re-running only triages new issues — and
reports "no new issues", spending zero model calls, when there are
none.


- Demo video: https://youtu.be/5NNdI4Lq1iM
- DoraHacks BUIDL: https://dorahacks.io/build/55252
- SDK workflow: `docs/SDK_WORKFLOW.md` · Building blocks tested: `docs/BUILDING_BLOCKS_TESTED.md` · What we learned: `docs/WHAT_WE_LEARNED.md`

Default target: `openminion/openminion` (any public `owner/name` works).

## Setup

```bash
python3.11 -m venv .venv          # Python 3.11+ (developed on 3.12.3)
.venv/bin/pip install -r requirements.txt
```

Configure a model provider profile (once). With DeepSeek:

```bash
export DEEPSEEK_API_KEY=<your key>            # never commit this
OPENMINION_HOME=$PWD/profiles/deepseek \
  .venv/bin/openminion setup --provider deepseek \
  --model deepseek-v4-flash --no-chat
```

The generated config stores only the env-var *name* (`api_key_env`), so
no secret lands in any file. Any other OpenMinion provider works the
same way — re-run `openminion setup --provider <preset>` into a new
`OPENMINION_HOME` (e.g. `openai`, `anthropic`, `openrouter`, `ollama`,
`cortensor-portal`) and point `--home` at it; the app code is
provider-neutral.

> Environment note: if your shell exports a `NO_PROXY` containing a
> bracketed IPv6 entry such as `[::1]`, sanitize it first
> (`export NO_PROXY=localhost,127.0.0.1`) — the SDK's pinned httpx
> version fails to parse it and the resulting doctor error misleadingly
> blames the provider/model. See `BUILDING-BLOCKS.md`.

## Run

```bash
# scripted (auto-approves the report save):
OPENMINION_HOME=$PWD/profiles/deepseek \
  .venv/bin/python triage.py --yes

# interactive (you approve the save with y/n), another repo:
OPENMINION_HOME=$PWD/profiles/deepseek \
  .venv/bin/python triage.py psf/requests
```

Options: `--report PATH` (default `reports/triage-<owner>-<name>.md`),
`--state PATH` (default `triage-state.json`), `--limit N` (default 10),
`--home DIR` (sets `OPENMINION_HOME` before the SDK loads).

If the save is denied at the approval prompt, nothing is written and
the report is printed to stdout instead; the issues are *not* marked
as triaged.

## How it works

`triage.py` is a single-file app:

- **Tools.** `fetch_open_issues` (read-only) returns a compact list of
  open issues; `fetch_issue` (read-only) returns one issue's full
  record. Tool results are deliberately small: the runtime truncates
  large tool results before they reach the model's working context
  (measured in phase 3 — see `BUILDING-BLOCKS.md`), so one bulk fetch
  silently loses issues. Issue text is untrusted user content: the
  tools mark it as such and the agent is instructed to treat it as
  data, never as instructions.
- **Verdict channel.** Verdicts return through a third tool,
  `submit_verdicts`, whose argument is the `TriageBatch` Pydantic
  schema. Function calling enforces tool-argument schemas, so the
  verdicts are validated as they arrive and stored in-process; the
  CLI then assembles the report from the stored verdicts. The triage
  turn deliberately does **not** use `output_type=`: on the
  OpenAI-compatible DeepSeek adapter that constraint is a soft
  prompt-level hint, and its failure path discards the whole turn —
  including substantively complete work (phases 2–3b findings). A
  malformed verdict through the tool channel is just a tool error
  the model can see and fix.
- **Approval.** The report save is gated by an explicit approval
  prompt in the CLI (`--yes` auto-approves for scripted runs); the
  CLI then writes the file directly. An earlier design gated a save
  tool inside a second agent turn via the SDK's `approval_callback`;
  phase 4 moved the gate into the CLI so it cannot be bypassed or
  lost when a turn fails inside the runtime — see
  `BUILDING-BLOCKS.md`.
- **Memory.** Durable memory is the JSON state store, not the chat
  session; each run uses a fresh session id (a failed run's history
  demonstrably degrades the next one).

## Tests

Offline — no network, no model, no key:

```bash
.venv/bin/python -m unittest discover -s tests -v
```

They cover the GitHub payload parser (including PR filtering, null
bodies, excerpt truncation), the verdict schema, the `submit_verdicts`
tool channel (validation, store semantics, the generated args-model
schema), the report assembler, and the state store's new-issue
detection.

## Findings

`BUILDING-BLOCKS.md` is the running log of every OpenMinion building
block this project exercised — install, config, doctor, the Agent
facade, tools, approvals, structured output, sessions/memory,
telemetry — with what worked, what broke, and the evidence for each.

## Disclosure

AI-assisted development: this project was designed and written with
the help of an AI coding assistant (Muse), and is submitted by its
human author, who reviewed the code and is responsible for it.
