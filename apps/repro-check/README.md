# repro-check

Pre-flight a bug report before you file it. Built with the OpenMinion 0.1 Python SDK for Cortensor Hackathon #5.

You give it a draft bug report. It searches the target repository's existing issues, checks the draft for the four things a maintainer needs (steps, expected, actual, evidence) plus version and platform, shows the passage of the draft that proves each one, and prints one verdict: `ready`, `needs_work` or `likely_duplicate`.

The hackathon asks for bug reports with reproduction steps, expected and actual behaviour, and evidence. The OpenMinion repository had 165 open issues on 2026-12-03 (GitHub search API, `repo:openminion/openminion type:issue state:open`, 22:45 JST). This tool is for the step before pressing "Submit new issue".

Demo video (3:20, no sound, captions): https://run58669-maker.github.io/repro-check/ (file: `docs/demo.mp4` in the project repository, https://github.com/run58669-maker/repro-check).

## What a run looks like

Both runs are copied from `demo/transcript.txt`, recorded on 2026-12-03 at 21:02 JST with `gemini-3.1-flash-lite` (free tier).

A draft about a finding I believed was new: `doctor --check-turn` sends nine requests in under four seconds when the provider answers 503 (`samples/report3.md`; measured against the local stub in `repro/provider_503.py`, and against the real provider the nine requests took 25 seconds).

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

### Second recording (2026-12-04, after the rule changes)

`demo/transcript_2.txt` holds one run per draft at commit `29c06fe`, on the same model, recorded on 2026-12-04 at 18:37 JST with no trial runs before it. Its four outputs are `runs/20261204-*.json`. The video was not remade. Differences from the first recording:

- `samples/report3.md`: the model's own verdict was `ready` again, and it listed #717. The application changed the verdict to `likely_duplicate` and wrote the "next step" line itself; the model's sentence is printed below that line.
- `samples/report4.md` and `samples/report5.md`: both are now `likely_duplicate`. The search returns #976, the issue I filed from `report4.md` on 2026-12-03 after the first recording.
- `samples/report5.md`: for "expected" the model quoted "There is nothing in my home folder." That sentence is in the draft, so the application accepted it. It states what happened, and the draft still has no expected result. See the first item under Limits.
- `python -m pytest tests -q` prints `45 passed`.

On the same day I tried to record on `gemini-3-flash-preview`. The first run ended with a turn timeout after 180 seconds, the second with the provider's HTTP 503. One direct request to that model afterwards returned HTTP 429 with the free tier's per-day quota id. No run from that day is recorded.

On 2026-12-08 at 20:24 JST I tried again, at commit `8c807c0`. Two drafts got a verdict and the third run ended with the provider's HTTP 429, so the script stopped and `report5` was not run. The partial recording is `demo/transcript_gemini3_partial.txt`; its two outputs are `runs/20261208-*.json`. `report2` came out `likely_duplicate` with #719, as on the smaller model. `report3` came out `ready` with no duplicate listed: the model wrote that it had found #717 and #759 and that neither covers the nine requests of `doctor --check-turn`, so the application had no listed issue to act on. On `gemini-3.1-flash-lite` the same draft was recorded as `likely_duplicate` with #717. Two runs do not show which reading is right.

## Setup

Python 3.11 or newer. Tested on Windows 11 with Python 3.14.3 and `openminion==0.1.25`.

```
python -m venv .venv                # Windows, if `python` is the Store stub: py -m venv .venv
.venv\Scripts\activate            # PowerShell: .venv\Scripts\Activate.ps1   Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
```

Configure one model provider. I used the `gemini` preset with a free Google AI Studio key:

```
set GEMINI_API_KEY=...            # cmd. PowerShell: $env:GEMINI_API_KEY="..."   Linux/macOS: export GEMINI_API_KEY=...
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

Exit codes: 0 verdict printed, 1 provider error, 2 empty draft, 3 turn timeout, 4 the model never submitted a valid verdict, 5 no OpenMinion configuration in this directory (run the setup command above), 6 every issue search failed, so there is no verdict.

Without a provider key you can still run the tests and the two offline reproduction scripts, `python repro/provider_503.py 503` and `python repro/setup_config_path.py`. `repro_check.py` itself needs a model.

The issue search uses the public GitHub search API without a token (10 requests per minute per IP). One run makes at most 4 searches, and each search is at most 2 requests.

## Tests

```
pip install pytest
python -m pytest tests -q
```

45 tests, no model and no network. They cover the rules the application owns. The recorded session in `demo/transcript.txt` shows `30 passed`: 15 tests were added after it was recorded, one before the first submission and 14 after a review (see the 2026-12-03 22:47 JST entry of `FINDINGS.md`). The second recording, `demo/transcript_2.txt`, shows `45 passed`.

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

- A checklist item is "yes" only if the passage the model gave is in the draft (case, whitespace and Markdown marks ignored; at least 8 characters that are not on a Markdown heading line; the parts of a passage shortened with "..." must be in the draft's order). An empty passage, one that is not in the draft, or one that is only a section heading such as `## Expected`, is "NO". An earlier version asked the model for five booleans; in one run it answered "expected: yes" for a draft with no expected behaviour, and the verdict was `ready` (`runs/boolean_design/20261203-191826-report1.json`).
- One passage proves one item. Two passages count as different only if one of them has at least 8 characters of the draft that the other does not cover; otherwise the later item is "NO". A log line quoted as evidence may lie inside a longer sentence quoted for "actual", but one sentence cut two ways proves one item.
- A duplicate counts only if the search tool returned that issue number in this run. Other numbers are dropped and listed under "dropped". "Confirmed" below means this and nothing more: the application does not judge whether two issues describe the same problem; the reader does.
- `likely_duplicate` with no confirmed duplicate is downgraded.
- `ready` with a confirmed duplicate becomes `likely_duplicate`: the model listed an issue as possibly the same, so a person reads it first.
- `ready` with a failed core check (steps, expected, actual, evidence) is downgraded to `needs_work`. A missing version or platform is reported and does not block `ready`.
- `ready` is also downgraded when the model itself listed something as missing, other than the version or platform.
- When the application changes the verdict, it writes the "next step" line itself and prints the model's sentence below it, marked as written for the model's own verdict. In the recorded run above the application's rule did not exist yet, so the transcript still shows the model's sentence under `likely_duplicate`.
- A failed search request is not a search. If no search got an answer from GitHub, the tool prints no verdict and exits with code 6. If the any-keyword search fails, the all-keyword results are kept and the output says so.
- The search query is reduced to at most six plain words, and the repository filter is added by the application, so the model cannot search outside the target repository.
- GitHub requires every keyword to match. When fewer than five issues match all the keywords, the tool adds issues that match any of them, up to eight lines, under a separate heading.
- `submit_verdict` is refused while the search has found nothing and fewer than two searches were made.

### Why this shape: the runtime's `task_update` argument

The runtime adds a `task_update` argument to the tool calls in the model's first response of a turn (it accepts exactly one), and replaces the whole turn with the canned reply "I could not safely update the task conditions" when that argument is incomplete, too long, or not an exact quote of the user message (upstream #719 describes the first case). On `gemini-3.5-flash-lite`, plain turns and `output_type` turns ended this way, and so did most turns whose first call was a tool with many arguments. On `gemini-2.5-flash` I tested two plain turns only; both ended this way.

What worked, measured over the runs listed in `FINDINGS.md`:

- Put the tool with many arguments second. `task_update` is handled only in the model's first response of a turn. `submit_verdict` comes in a later response, after the search result, and in every saved run it was not rejected for it.
- Start every user message with one fixed short line and tell the model to quote exactly that line.
- Give a turn at most 3 attempts, each in a fresh session, when the canned text comes back and no tool ran.

## Building blocks tested

| Block | Used here | Result on 0.1.25 with the `gemini` preset |
|---|---|---|
| `openminion setup --provider ... --no-chat` | yes | Works. Writes `./.openminion/agents.json`; docs/getting-started.md says setup writes `~/.openminion/agents.json` (`repro/setup_config_path.py`). I found no upstream report and filed it as [openminion#976](https://github.com/openminion/openminion/issues/976); the draft is `samples/report4.md`. |
| `openminion doctor --check-turn` | yes | Works. When the provider returns 503 it sends 9 requests in under four seconds (`repro/provider_503.py`, no real provider needed). The waits were 0.3 s and 0.6 s, three times over; inside one retry loop the installed source doubles the wait (`modules/llm/runtime/flow.py`), and the loop itself is repeated. This retry behaviour is already reported in #717 and #759, not a new bug. With 429 and `Retry-After` it sends 1 request, which matches the #717 fix released in 0.1.24. |
| `Agent.run` with `@tool` and `forced_tools` | yes | Works. This is what the tool is built on. On `gemini-3.5-flash-lite`, a forced first call with one argument was accepted first time in 17 of 17 runs (15 of them with a fixed first line in the user message, 2 before that design); with ten arguments or none it was mostly rejected (`FINDINGS.md`). On `gemini-3.1-flash-lite` and `gemini-3-flash-preview`, all 25 saved runs of the one-turn design finished in the first attempt of the main turn (21 and 4 runs: 19 on 2026-12-03, four in `demo/transcript_2.txt`, two in `demo/transcript_gemini3_partial.txt`). The rules around the turn changed between those runs. Runs that ended without a verdict were not saved and are not in that count: on 2026-12-03 one turn timeout and four rate-limited runs, on 2026-12-04 one turn timeout and one HTTP 503, on 2026-12-08 one rate-limited run. |
| Several tool calls in one turn | yes | Works. `task_update` is handled in the model's first response of a turn (`modules/brain/loop/context/task_entry.py` in the installed package); the tool call in a later response of the same turn did not carry it in my runs. |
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
4. **On a small model, force a simple tool first and put the structured output in a later tool call of the same turn.** Typed tool arguments worked where `output_type` did not, and `task_update` is handled only in the model's first response of a turn.
5. **The patterns of two SDK examples failed on the first turn with the small free models I tried.** `repro/second_turn.py` repeats the shape of `examples/sdk/sessions.py` (two plain turns in a session) and of `structured_output.py` (`output_type`). On `gemini-3.5-flash-lite` both ended with the canned reply; on `gemini-2.5-flash` the plain turns did. I did not run the upstream example files themselves or a larger model, so I cannot say model size is the cause. A note in the examples README about which models they were verified with would help.
6. **An application's tool arguments and the runtime's `task_update` share one tool call, and they interfere.** When my arguments were named `*_quote` and my instructions said "quote word for word from the draft", the model copied the draft into `task_update.user_quote` and lost three turns in a row. I renamed the arguments to `*_passage` and changed the hint in the same edit; the next run submitted a verdict on its second attempt. I did not separate the two changes. The runtime's argument would be safer if the application could not affect it: for example, the runtime could fill `user_quote` itself, since it already has the user input.
7. **Ask a small model for evidence, not for a yes or no.** With five booleans, the same draft with no expected behaviour was judged `needs_work` at 18:41 and 18:59 and `ready` at 19:18. With five copied passages that the application checks against the draft, a "yes" cannot appear without text from the draft behind it, and the reader sees that text. It does not stop the model from pointing at the wrong sentence: at 20:21 and 21:00 `gemini-3.1-flash-lite` gave "There is nothing in my home folder." as the expected behaviour and judged a four-sentence draft `ready`. At 20:49 and 21:14 the same model judged it `needs_work`, and so did `gemini-3-flash-preview` at 20:26.
8. **Search before you call something new, and do not trust a search where every keyword must match.** I had three findings. This tool marked two of them as duplicates: the `task_update` rejection (#719) and the nine quick requests on 503 (#717, #759). For the second one I had searched by hand twice with queries where every keyword had to match, seen the title of #717 and judged it "related but different", not found #759, and written "no report of this". The tool found those two issues only when it also returned issues that match any of the keywords. I filed neither as a new issue; I added what I measured as comments on [#719](https://github.com/openminion/openminion/issues/719#issuecomment-7378020259) and [#759](https://github.com/openminion/openminion/issues/759#issuecomment-7378021061). The third finding, the config path, I filed as [#976](https://github.com/openminion/openminion/issues/976).

## Limits

- The application checks that a passage is in the draft. Whether that passage really is a reproduction step or an expected result is the model's judgement. A label that is not a Markdown heading (a bold `**Expected**` line, or `Expected:`) is still accepted as a passage if it is long enough. The tool does not run the reproduction steps.
- Duplicate detection depends on keyword search. A duplicate described in different words can be missed.
- No follow-up questions in one session, and the tool never changes the draft (it only saves its own result as JSON under `runs/`). An earlier plan had a session follow-up and an approval-gated write; I cut both because second turns in a session were not reliable on the models I could use.
- One provider preset (`gemini`), free tier only. The agent was run end to end on `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite` and `gemini-3-flash-preview`; every run that produced a verdict is saved under `runs/`, and `FINDINGS.md` lists them by time, some as a group. The two smallest models gave wrong `ready` verdicts in some runs, all listed in `FINDINGS.md`: on `gemini-3.1-flash-lite`, the careless draft `samples/report5.md` came out `ready` in 2 of 4 runs. `gemini-3-flash-preview` judged that draft `needs_work` in its one run, with the same wrong sentence offered for "expected"; these runs are too few to say that a larger model removes the problem.
- The free tier's daily request quota for one model ran out during development (HTTP 429). The tool exits with code 1 and prints the provider's message.

## Files

- `repro_check.py`: the agent.
- `samples/`: five draft reports. `report1` to `report3` are my first two findings written as if they were new; both turned out to be duplicates. `report4` and `report5` are a complete and a careless draft of the third.
- `runs/`: JSON output of real runs. `runs/boolean_design/`, `runs/reverted_design/` and `runs/experiments/` hold output from earlier designs.
- `demo/transcript.txt`: one recorded terminal session: the test run, two of the reproduction scripts and four of the five sample drafts. It shows 30 tests; 15 were added after the recording. `docs/demo.mp4`: the demo video, a replay of that transcript rendered by `demo/make_video.py` (Windows, needs Pillow and ffmpeg); `docs/` is only in the project repository, not in the copy under `cortensor/community-projects`. `demo/script.md`: its scenes and captions.
- `repro/second_turn.py`, `repro/why_rejected.py`, `repro/provider_503.py`, `repro/setup_config_path.py`: reproduction scripts for the findings.
- `FINDINGS.md`: raw log of what was run and seen.
- `tests/test_rules.py`: tests.
