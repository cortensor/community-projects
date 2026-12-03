# repro-check

Pre-flight a bug report before you file it. Built with the OpenMinion 0.1 Python SDK for Cortensor Hackathon #5.

You give it a draft bug report. It searches the target repository's existing issues, checks the draft for the four things a maintainer needs (steps, expected, actual, evidence) plus version and platform, shows the passage of the draft that proves each one, and prints one verdict: `ready`, `needs_work` or `likely_duplicate`.

The hackathon asks for bug reports with reproduction steps, expected and actual behaviour, and evidence. The OpenMinion repository had 215 open issues on 2026-12-03 (GitHub API). This tool is for the step before pressing "Submit new issue".

Demo video (3:20, no sound, captions): https://run58669-maker.github.io/repro-check/ (file: `docs/demo.mp4`).

## What a run looks like

Both runs are copied from `demo/transcript.txt`, recorded on 2026-12-03 at 21:02 JST with `gemini-3.1-flash-lite` (free tier).

A draft about a finding I believed was new: `doctor --check-turn` sends nine requests in under four seconds when the provider answers 503 (`samples/report3.md`).

```
verdict: likely_duplicate

checklist:
  steps     yes  "Starts a local HTTP stub that answers every POST with 503 and a JSON e..."
  expected  yes  "A bounded number of requests with a growing delay between them."
  actual    yes  "Nine requests, 0.3 to 0.6 seconds apart. The delay does not grow."
  evidence  yes  "provider requests: 9"
  version   yes  "OpenMinion 0.1.25, Windows 11, Python 3.14.3, installed with pip in a ..."

missing:
  - None

searches: 1
  - 'doctor check-turn retry': 6 (2 with all keywords)

possible duplicates (verified against the search results):
  - #717 [open] Provider retry ignores Retry-After on 429, so a per-minute rate limit always ends the turn
      Issue #717 identifies that retries ignore Retry-After headers, which is relevant context for the current issue's observation that 429/Retry-After works differently than 503 retries.
      https://github.com/openminion/openminion/issues/717
  - #759 [open] llm: add a provider cooldown registry and honour Retry-After instead of a constant retry backoff
      Issue #759 suggests the current retry backoff is constant and proposes implementing a cooldown registry to respect Retry-After, directly addressing the core of the user's frustration regarding retry behavior.
      https://github.com/openminion/openminion/issues/759

next step: File the report noting that it complements #717 and #759, and specifically highlight that 503 behavior currently differs from 429 behavior.
turn attempts: main 1, fallback verdict turn 0
```

It was right. #717's own reproduction output shows the same nine requests, and #759 is the open request to replace the constant backoff. I did not file the draft. The model's own verdict in this run was `ready`; the application changed it because the model listed two issues that the search had returned. The `- None` under "missing" is the model writing "None" as a list item; the application drops such items since this recording.

A four-sentence draft of another finding, with no version and no expected result (`samples/report5.md`):

```
verdict: needs_work

checklist:
  steps     yes  "I ran setup with the gemini provider and `--no-chat` and then could no..."
  expected  NO 
  actual    yes  "It turned out to be in the folder I ran the command from: Configuratio..."
  evidence  yes  "Configuration saved at <cwd>\.openminion\agents.json (provider: Gemini..."
  version   NO 

passages the model gave that were not accepted (not in the draft, or already used for another item; counted as NO): expected

missing:
  - version information
  - steps to reproduce (the draft describes what happened, but it's better to list them as explicit steps)
  - expected: no passage in the draft shows it

searches: 1
  - 'setup agents.json folder': 6 (1 with all keywords)

possible duplicates: none

next step: Add the requested information and file the report.
turn attempts: main 1, fallback verdict turn 0
```

For "expected" the model gave "The configuration file should be saved in the user's home folder." The draft does not contain that sentence, so the application counted the item as "NO".

The same model judged this same draft `ready` in two of four runs (20:21 and 21:00). See Limits.

The four outputs of the recording are saved as JSON in `runs/`.

## Setup

Python 3.11 or newer. Tested on Windows 11 with Python 3.14.3 and `openminion==0.1.25`.

```
python -m venv .venv
.venv\Scripts\activate            # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
```

Configure one model provider. I used the `gemini` preset with a free Google AI Studio key:

```
set GEMINI_API_KEY=...            # Linux/macOS: export GEMINI_API_KEY=...
openminion setup --provider gemini --model gemini-3-flash-preview --no-chat
openminion doctor --check-turn
```

`openminion setup --list-providers` lists the other presets. The configuration is written to `.openminion/agents.json` in the current directory.

## Run

```
python repro_check.py samples/report1.md
python repro_check.py my_draft.md --repo owner/name
python repro_check.py my_draft.md --debug      # also print the model's last message
```

Exit codes: 0 verdict printed, 1 provider error, 2 empty draft, 3 turn timeout, 4 the model never submitted a valid verdict.

The issue search uses the public GitHub search API without a token (10 requests per minute per IP). One run makes at most 4 searches, and each search is at most 2 requests.

## Tests

```
pip install pytest
python -m pytest tests -q
```

31 tests, no model and no network. They cover the rules the application owns.

## How it uses the OpenMinion SDK

One turn, one `Agent`, two tools:

```python
Agent(
    instructions=MAIN_INSTRUCTIONS + TASK_UPDATE_HINT,
    tools=[search_issues, submit_verdict],
    forced_tools=["search_issues"],
    session_id=sid,
).run(request, timeout_seconds=timeout)
```

1. `search_issues` is an `@tool(min_scope="READ_ONLY", idempotent=True)` function and the forced first call. The model picks keywords from the draft and searches again if it finds nothing.
2. `submit_verdict` is the structured output. Its typed arguments are, for each checklist item, one passage copied from the draft or an empty string, plus the duplicates and the verdict. The tool validates them with Pydantic and answers `rejected: ...` with a reason the model can act on.

If the model ends the turn without a verdict, a second turn with `forced_tools=["submit_verdict"]` asks for it. `ProviderError` and `TurnTimeoutError` are caught and mapped to exit codes.

### What the model decides and what the application decides

The model reads the draft, chooses search keywords, copies the passage that proves each checklist item, and proposes duplicates and a verdict.

The application owns these rules (`verify_quotes`, `settle`, `search_issues` and `submit_verdict` in `repro_check.py`):

- A checklist item is "yes" only if the passage the model gave is in the draft (case, whitespace and Markdown marks ignored, at least 8 characters). An empty passage, or one that is not in the draft, is "NO". An earlier version asked the model for five booleans; in one run it answered "expected: yes" for a draft with no expected behaviour, and the verdict was `ready` (`runs/boolean_design/20261203-191826-report1.json`).
- One passage proves one item. A passage already accepted for an earlier item does not count again.
- A duplicate counts only if the search tool returned that issue number in this run. Other numbers are dropped and listed under "dropped".
- `likely_duplicate` with no confirmed duplicate is downgraded.
- `ready` with a confirmed duplicate becomes `likely_duplicate`: the model listed an issue as possibly the same, so a person reads it first.
- `ready` with a failed core check is downgraded to `needs_work`.
- The search query is reduced to at most six plain words, and the repository filter is added by the application, so the model cannot search outside the target repository.
- GitHub requires every keyword to match. When fewer than five issues match all the keywords, the tool adds issues that match any of them, up to eight lines, under a separate heading.
- `submit_verdict` is refused while the search has found nothing and fewer than two searches were made.

### Why this shape: the runtime's `task_update` argument

The runtime adds a `task_update` argument to the model's first tool call of a turn, and replaces the whole turn with the canned reply "I could not safely update the task conditions" when that argument is incomplete, too long, or not an exact quote of the user message (upstream #719 describes the first case). On `gemini-3.5-flash-lite` and `gemini-2.5-flash`, the two models I tested this on, plain turns and `output_type` turns ended this way, and so did most turns whose first call was a tool with many arguments.

What worked, measured over the runs listed in `FINDINGS.md`:

- Put the tool with many arguments second. Only the first tool call of a turn carries `task_update`, so `submit_verdict` after `search_issues` cannot be rejected for it.
- Start every user message with one fixed short line and tell the model to quote exactly that line.
- Retry a turn at most 3 times in a fresh session when the canned text comes back and no tool ran. A rejected attempt costs one model request.

## Building blocks tested

| Block | Used here | Result on 0.1.25 with the `gemini` preset |
|---|---|---|
| `openminion setup --provider ... --no-chat` | yes | Works. Writes `./.openminion/agents.json`; docs/getting-started.md says setup writes `~/.openminion/agents.json` (`repro/setup_config_path.py`). I found no upstream report and filed it as [openminion#976](https://github.com/openminion/openminion/issues/976); the draft is `samples/report4.md`. |
| `openminion doctor --check-turn` | yes | Works. When the provider returns 503 it sends 9 requests in under four seconds (`repro/provider_503.py`, no real provider needed). This is the fixed retry schedule already reported in #717 and #759, not a new bug. With 429 and `Retry-After` it sends 1 request, which matches the #717 fix released in 0.1.24. |
| `Agent.run` with `@tool` and `forced_tools` | yes | Works. This is what the tool is built on. On `gemini-3.5-flash-lite`, a forced first call with one argument was accepted first time in 17 of 17 runs; with ten arguments or none it was mostly rejected (`FINDINGS.md`). On `gemini-3.1-flash-lite` and `gemini-3-flash-preview`, all 19 saved runs of the final design finished in the first attempt of the main turn (17 and 2 runs). |
| Several tool calls in one turn | yes | Works. Calls after the first do not carry `task_update`. |
| `Agent.run`, plain turn | tested | First turn replaced by a canned clarify reply on `gemini-3.5-flash-lite` and `gemini-2.5-flash` (upstream #719). |
| `output_type` structured output | tested | Same canned reply; in one run the JSON arrived behind the `openminion: ` prefix with backslash-escaped quotes and failed validation (the prefix is upstream #567). |
| Same `session_id` across two `Agent` objects | tested | The second agent did not recall the first turn in the one run I made. Not investigated. |
| Approvals, delegation, memory, streaming | no | Not tested. |
| Cortensor Portal / Router presets | no | Not tested. I had no Cortensor key. |

Scripts that reproduce the tested rows are in `repro/`. The raw log with times is `FINDINGS.md`.

## What I learned

1. **A rejected `task_update` should say why.** The runtime catches a `ValueError` and logs only `invalid_or_missing_update`. I had to wrap `resolve_entry_task_update` (`repro/why_rejected.py`) to see `A new task requires an objective`. Logging the exception text would have saved the investigation.
2. **`objective` is optional in the schema and required at run time.** `TaskContextUpdate.objective` defaults to `None`, and `updated_task_context` raises for `start` without it. Small models follow the schema and lose the turn. #719 proposes falling back to the verbatim objective on a fresh session. That matches what the runtime already does when the model sends no `task_update`.
3. **A canned clarify reply is returned as a normal completed run.** `Agent.run` returns it in `result.text` with no flag. An application has to compare strings to detect it. A field on `AgentRunResult` (for example the `reason_code` the runtime already has) would make this detectable.
4. **On a small model, force a simple tool first and put the structured output in a later tool call of the same turn.** Typed tool arguments worked where `output_type` did not, and only the first tool call of a turn carries `task_update`.
5. **The SDK examples assume a stronger model than the smallest free ones.** `examples/sdk/sessions.py` and `structured_output.py` failed on the first turn with `gemini-3.5-flash-lite` and `gemini-2.5-flash`. A note in the examples README about which models they were verified with would help.
6. **An application's tool arguments and the runtime's `task_update` share one tool call, and they interfere.** When my arguments were named `*_quote` and my instructions said "quote word for word from the draft", the model copied the draft into `task_update.user_quote` and lost three turns in a row. Renaming the arguments to `*_passage` fixed it. The runtime's argument would be safer if the application could not affect it: for example, the runtime could fill `user_quote` itself, since it already has the user input.
7. **Ask a small model for evidence, not for a yes or no.** With five booleans, the same draft with no expected behaviour was judged `needs_work` at 18:41 and 18:59 and `ready` at 19:18. With five copied passages that the application checks against the draft, a "yes" cannot appear without text from the draft behind it, and the reader sees that text. It does not stop the model from pointing at the wrong sentence: at 20:21 and 21:00 `gemini-3.1-flash-lite` gave "There is nothing in my home folder." as the expected behaviour and judged a four-sentence draft `ready`. At 20:49 and 21:14 the same model judged it `needs_work`, and so did `gemini-3-flash-preview` at 20:26.
8. **Search before you call something new, and do not trust a search where every keyword must match.** I had three findings. This tool marked two of them as duplicates: the `task_update` rejection (#719) and the nine quick requests on 503 (#717, #759). For the second one I had searched by hand twice, found nothing, and written "no report of this". The tool found those two issues only when it also returned issues that match any of the keywords. I filed neither as a new issue; I added what I measured as comments on [#719](https://github.com/openminion/openminion/issues/719#issuecomment-7378020259) and [#759](https://github.com/openminion/openminion/issues/759#issuecomment-7378021061). The third finding, the config path, I filed as [#976](https://github.com/openminion/openminion/issues/976).

## Limits

- The application checks that a passage is in the draft. Whether that passage really is a reproduction step or an expected result is the model's judgement. The tool does not run the reproduction steps.
- Duplicate detection depends on keyword search. A duplicate described in different words can be missed.
- No follow-up questions in one session and no file writes. An earlier plan had a session follow-up and an approval-gated write; I cut both because second turns in a session were not reliable on the models I could use.
- One provider preset (`gemini`), free tier only. The agent was run end to end on `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite` and `gemini-3-flash-preview`; every run is in `FINDINGS.md` with its time. The two smallest models gave wrong `ready` verdicts in some runs, all listed in `FINDINGS.md`: on `gemini-3.1-flash-lite`, the careless draft `samples/report5.md` came out `ready` in 2 of 4 runs. Use the largest model you can.
- The free tier's daily request quota for one model ran out during development (HTTP 429). The tool exits with code 1 and prints the provider's message.

## Files

- `repro_check.py`: the agent.
- `samples/`: five draft reports. `report1` to `report3` are my first two findings written as if they were new; both turned out to be duplicates. `report4` and `report5` are a complete and a careless draft of the third.
- `runs/`: JSON output of real runs. `runs/boolean_design/`, `runs/reverted_design/` and `runs/experiments/` hold output from earlier designs.
- `demo/transcript.txt`: one recorded terminal session with every command in this README. It shows 30 tests; one rule and its test were added after the recording. `docs/demo.mp4`: the demo video, a replay of that transcript rendered by `demo/make_video.py`; `docs/` is only in the project repository, not in the copy under `cortensor/community-projects`. `demo/script.md`: its scenes and captions.
- `repro/second_turn.py`, `repro/why_rejected.py`, `repro/provider_503.py`, `repro/setup_config_path.py`: reproduction scripts for the findings.
- `FINDINGS.md`: raw log of what was run and seen.
- `tests/test_rules.py`: tests.
