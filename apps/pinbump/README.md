# PinBump

**An OpenMinion agent that tells you what will break before you bump your `openminion` pin.**

OpenMinion shipped eight releases between 0.1.18 (2026-11-04) and 0.1.25
(2026-12-03), and the CHANGELOG for that window has 104 entries. Most of them do
not touch your project. A few do: a removed sandbox, an async tool that is now
awaited, a CLI group that now needs a subcommand. PinBump finds those few, reads
your code to check each one, and writes a short upgrade report. If you approve,
it bumps the pin.

Built for Cortensor Hackathon #5 on the OpenMinion 0.1 Python SDK (`openminion==0.1.25`).

**Demo video (83 s, real run):** https://youtu.be/Zu80CbAUklc

## What it does

```text
your project ──► scan (no model)          pinned version, every openminion import,
                                          keyword argument and CLI call, with path:line
PyPI + CHANGELOG ► join (no model)        version -> upload date -> dated CHANGELOG sections
                                          -> only entries that name something you use
                 ► analyst Agent          per entry: find_usages / read_lines tools,
                                          typed Verdict (breaking | behavior | none)
                 ► skeptic subagent       re-reads the cited lines for every "breaking"
                 ► writer Agent           write_pin tool, WRITE_SAFE + dangerous,
                                          runs only after your approval; file read back
                 ► UPGRADE_REPORT.md      facts from the scan, verdicts from the model
```

The model never invents the list of changes or the usage sites. The scan and the
changelog join are deterministic; the model only judges one entry at a time
against code it reads through tools.

## Setup

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/rimurut12x-droid/pinbump.git
cd pinbump
uv sync
```

Configure one model provider. PinBump keeps OpenMinion config inside the project
(`./.om/`, git-ignored) so it does not touch `~/.openminion`.

```bash
cp .env.example .env               # then put your key in .env, e.g. OPENROUTER_API_KEY=...
uv run pinbump setup openrouter    # runs: openminion --home-root .om setup --provider openrouter --model openai/gpt-4.1 ... --check-provider
```

Other presets: `groq`, `openai`, `ollama` (local, no key), `cortensor-portal`.
Use `--model` to choose another model. The demo run used `openai/gpt-4.1`; with
`gpt-4.1-mini` more turns are replaced by OpenMinion's runtime guards (see
[FINDINGS.md](FINDINGS.md)). A full 14-entry run costs a few cents to tens of cents.

## Run

```bash
# 1. No model: list the changelog entries that touch the demo app
uv run pinbump examples/legacy-app --plan

# 2. Full run: analyst + skeptic, report written to examples/legacy-app/UPGRADE_REPORT.md
uv run pinbump examples/legacy-app

# 3. Same, then ask the agent to bump the pin (you approve the write in the terminal)
uv run pinbump examples/legacy-app --apply

# Any project, any range
uv run pinbump ../my-agent --from 0.1.20 --to 0.1.25 --limit 10
```

Exit codes: `0` no breaking changes, `3` at least one confirmed breaking change,
`1` provider failure, `2` bad input. That makes `pinbump <path> --plan` or a full
run usable as a CI gate before a dependency bump.

`examples/legacy-app/` is a small meeting-notes agent written against
`openminion==0.1.18`. It uses an `async` tool with a manual `asyncio.run`
workaround, `subagent(tools=[...])`, `build_sandbox_adapter("pyodide")`, and a
Makefile that calls bare `openminion status`. All four changed by 0.1.25.

## Demo run

The recorded run in the video, on `examples/legacy-app` with `openai/gpt-4.1`
(report: [docs/demo-run-report.md](docs/demo-run-report.md)):

- 104 changelog entries between 0.1.18 and 0.1.25; 14 name something the app uses
- 3 breaking: `build_sandbox_adapter("pyodide")` removed (line 49), and async `@tool`
  handlers are now awaited, which conflicts with the app's manual `asyncio.run`
  workaround (flagged by two separate entries); 2 behavior, 6 no effect, 3 unclassified
- skeptic subagent confirmed 2 of 3 "breaking" verdicts against the cited lines; its
  third turn failed validation, so the verdict was kept and marked as unreviewed
- pin write approved in the terminal; file read back as `openminion==0.1.25`
- 335 s wall time; failed attempts and their runtime reason codes are in the run log

## OpenMinion SDK workflow

| Building block | Where | How PinBump uses it |
| --- | --- | --- |
| `Agent` | `pinbump/agent.py` `triage()` | analyst (tools, prose ending in four labelled lines) and formatter (`output_type`, no tools, fallback) |
| `@tool(min_scope="READ_ONLY", idempotent=True)` | `get_entry`, `find_usages`, `read_lines` | the only way the model sees the entry and the code; path escape refused |
| `output_type` (Pydantic) | `Verdict`, `Review` | used only in tool-free turns, because the closure judge rewrites tool-turn answers (FINDINGS F10); validation errors become "unclassified", never a guess |
| `subagent()` | skeptic | bounded child of the formatter: gets the entry, the claim and the cited lines; its own timeout and session |
| sessions | `session_id` per entry | `pinbump-<project hash>-<from>-<to>-<entry>`; listed in the report run log for `openminion sessions` inspection |
| permissions + `approval_callback` | `write_pin` (`WRITE_SAFE`, `dangerous=True`) | policy pauses the write; the terminal prompt decides; the file is read back afterwards |
| `forced_tools` | writer agent | asks the model to call `write_pin` exactly once |
| `ProviderError`, `TurnTimeoutError` | `triage()`, CLI | per-entry errors are recorded; auth/connection errors stop the run with a doctor hint |
| `openminion setup` / `doctor` | `pinbump setup` | project-local config under `./.om` |

## Tests

```bash
uv run pytest -q      # offline: changelog parsing, date window, scan, matching, tool path guard, notes parser, skeptic downgrade
uv run python probes/probe_offline.py <echo agents.json>   # offline SDK probes (FINDINGS F2-F6)
uv run python probes/probe_task_update.py                  # live probe: tools vs output_type, task_update rejections
```

## Building Blocks Tested

See [FINDINGS.md](FINDINGS.md) for what we used, what worked, what did not, with
reproduction steps. Product feedback is in [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md).

## Limits

- Matching is name-based. An entry that changes behaviour without naming any
  API you import (for example a default inside the agent loop) is not a
  candidate. `--plan` shows exactly what was considered.
- Only `openminion` is supported. The changelog join depends on OpenMinion's
  dated CHANGELOG headings.
- Not tested on Cortensor Portal (no access during the build).

## License

MIT. No secrets are stored in the repository: provider keys come from `.env`
or the environment, and `.om/`, `.env` and caches are git-ignored. AI-assisted
development was used; every number in the docs comes from running the code.
