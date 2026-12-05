# docdrift-minion

docdrift checks OpenMinion's documentation against the `openminion` package you
have installed. It reads Markdown and Python files, extracts each
`from openminion ... import ...` line and each CLI command in a fenced block,
and tests them against the package. An agent pass built on the OpenMinion 0.1
Python SDK covers claims a script cannot see: keyword arguments, and names or
commands mentioned in prose.

Built for Cortensor Hackathon #5.

## Demo

[Watch the two-minute demo on YouTube](https://www.youtube.com/watch?v=SG1ZxFw53II).
The same file is attached to the [v0.1.0 release](https://github.com/krisnamic/docdrift-minion/releases/tag/v0.1.0).
Its terminals replay recorded runs, and each scene names its model and date.
The narration is a synthetic voice.

## Status

- The scan works without a model or an API key.
- The agent pass runs on a real model. On 2026-12-04 I ran it through
  OpenRouter's free `nvidia/nemotron-3-ultra-550b-a55b:free`: the model called
  the tools 24 times on one docs page, and the approval gate blocked a denied
  `write_patch`.
- The approval prompt also ran on `claude-sonnet-5` through OpenMinion's
  `anthropic` provider: `n` wrote nothing, `y` wrote the patch
  ([FINDINGS.md](FINDINGS.md), entry 20).
- Model findings need a person to check them. The model picks the names it
  tests and it guessed two of them wrong on a correct page
  ([FINDINGS.md](FINDINGS.md), entry 23).

## Results

Checked against `openminion==0.1.25`:

| Docs | Files | Checks | Missing | Exit | Report |
|---|---|---|---|---|---|
| `v0.1.25` README, `docs/`, `examples/` | 105 | 237 | 0 | 0 | [reports/current.md](reports/current.md) |
| `v0.0.2` README, `docs/`, `examples/` | 55 | 27 | 6 | 1 | [reports/v0.0.2.md](reports/v0.0.2.md) |

The current docs match the package. The `v0.0.2` docs fail on a removed
`dashboard` command and five imports from `openminion.extensions.base` and
`openminion.providers.base`, two modules that 0.1.25 no longer ships.

## Run the scan

You need Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/krisnamic/docdrift-minion && cd docdrift-minion
uv sync
git clone --depth 1 --branch v0.1.25 https://github.com/openminion/openminion.git ../openminion-src
uv run python docdrift.py --no-model \
  --docs ../openminion-src/README.md \
  --docs ../openminion-src/docs \
  --docs ../openminion-src/examples \
  --out reports/current.md
```

The scan takes about three minutes. Each `--help` call costs 0.6 seconds and
docdrift prints nothing until it finishes.

Exit status:

- `0`: the run completed and the scan found nothing `MISSING` or `BROKEN`.
- `1`: one or more scan checks came back `MISSING` or `BROKEN`. Model findings
  never change the exit status.
- `2`: usage error, no files matched, or the run stopped early. The report's
  first line says `INCOMPLETE`.

## Run the agent pass

You need a key for a provider that supports tool calling. These are the
commands I ran:

```bash
export OPENROUTER_API_KEY=your-key
uv run openminion --home-root "$PWD" setup --provider openrouter \
  --model "nvidia/nemotron-3-ultra-550b-a55b:free" --no-chat
uv run python docdrift.py \
  --docs ../openminion-src/docs/building-agentic-applications.md \
  --config .openminion/agents.json --out reports/agent-pass.md
```

`setup` writes `.openminion/agents.json` and stores the variable name, not the
key. `--agent-id` selects a profile when the config holds several.

That page took 16 requests, 113,018 input tokens and three minutes. The
report is [reports/agent-pass.md](reports/agent-pass.md). I produced it before
model findings moved to their own section, so its two model misses still sit
under `Not OK`.

Run docdrift in a terminal to let the model propose patches. It asks
`approve? [y/N]` before each `write_patch`, and a patch lands in `patches/`
only after `y`.

Free plans, as of 2026-12-04:

- OpenRouter's free models allow 50 requests a day, about three doc pages.
- Groq's free plan does not work. It caps a minute at 8,000 tokens and one
  docdrift turn needs more.

## How it uses the SDK

- `check_import`, `check_signature` and `check_cli` carry
  `@tool(min_scope="READ_ONLY", idempotent=True)`, so OpenMinion runs them
  without asking.
- `write_patch` is a bare `@tool`. OpenMinion pauses for approval and docdrift
  asks you `y/N` in the terminal. Without a terminal, docdrift does not offer
  the tool to the model.
- One `Agent` serves the run. Each file gets its own `session_id`, and each
  chunk of up to 8,000 characters gets one `agent.run()`.
- Each tool call appends a record to a ledger, and docdrift writes the report
  from that ledger. A verdict cannot appear without a check behind it.
- A turn that raises `TurnTimeoutError` or `ProviderError` marks its chunk as
  failed. The run continues and exits `2`.
- Each turn gets `timeout_seconds=300`. The SDK default of 90 seconds cut off
  a tool loop on the free model.

## What the checks do

- `check_import` resolves a dotted path inside `openminion` and refuses
  anything outside it.
- `check_signature` compares documented keyword arguments with
  `inspect.signature`.
- `check_cli` runs `<console script> [subcommand words] --help` and nothing
  else. It does not execute the documented command. A flag passes when the
  help text declares it in the usage line or at the start of an option row.

## Limits

- docdrift skips short flags and flag values.
- The scan does not see commands after `&&`, `;` or a pipe, commands behind
  `sudo` or `uvx`, a path-qualified interpreter such as
  `.venv/bin/python -m openminion`, or fences inside blockquotes.
- A flag declared on a parent command reports `MISSING` on the child.
- An unwritable `--out` path exits `1` with a traceback.
- A turn that runs out of token budget returns a normal reply. docdrift
  counts that chunk as reviewed.

## Building blocks tested

| Building block | How docdrift uses it | What I found |
|---|---|---|
| Agent execution (`Agent`, `agent.run`) | One `Agent` per run, one `run` per chunk | Works. One turn costs 5 to 16 model calls (entries 8, 22) |
| Tools (`@tool`, scopes) | Three `READ_ONLY` idempotent tools and one bare tool | Read-only tools run without asking. Passing `tools=` replaces the default tool set (entry 17) |
| Approval (`approval_callback`) | `write_patch` waits for `y/N` | Works on two real models. A denial ends the turn with a fixed reply (entries 12, 20) |
| Sessions (`session_id`) | One session per file | OpenMinion accepts the id. I did not test recall across chunks |
| Structured output (`output_type`) | Tried, then dropped | A denial fails validation and the exception drops the run's stats (entries 6, 7, 12; upstream #990, fix in openminion/openminion#1001) |
| Provider switching | `echo`, Groq, OpenRouter, Anthropic | `setup` and `config init` use different ids (entry 5). Groq's free plan cannot carry a tool loop (entries 17, 18) |
| Diagnostics (`doctor --check-turn`, `result.stats`) | Run summary in each report | `doctor` fails on an 8,000-token plan (entry 17) |
| Errors (`ProviderError`, `TurnTimeoutError`) | A failed chunk exits `2` | Both reach the caller (entries 13, 18, 19) |

Not tested: memory, skills, scheduled tasks, delegation, Cortensor Portal and
Router.

## What I learned

- A tool can verify a name. It cannot verify that the page claimed that name.
  The model guessed two names on a correct page, so only the scan fails the
  gate (entry 23).
- Keep your own record of tool calls. A turn's final text can be a fixed
  sentence from the runtime: a denial, or a token-budget stop (entries 12, 21).
- `output_type` did not fit an agent with an approval step. The fixed denial
  sentence fails validation and the exception carries no stats (entry 7).
- Pass your own tools. A plain `Agent` sends about 9,200 tokens to say hello;
  with three tools the same message costs 4,000 (entry 17).
- Count model calls before you pick a plan. One docs page took 16 requests,
  and OpenRouter's free tier allows 50 a day (entry 22).
- OpenMinion's current docs match the package: 237 checks, none missing. The
  gate earns its keep at the next release, and the `v0.0.2` replay shows what
  it catches.

## Tests

```bash
uv run pytest -q
```

27 tests. One of them drives real tool calls offline by replacing the echo
provider's `complete` method, and it depends on a private SDK class.

## Findings

[FINDINGS.md](FINDINGS.md) logs each SDK surprise I hit while building this,
with a repro for each.

## License

MIT
