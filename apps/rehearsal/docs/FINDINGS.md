# Findings — OpenMinion 0.1.26

What Rehearsal found while testing OpenMinion's skills building block. "New" means we found no
matching report among OpenMinion's 355 issues on 13 Dec 2026. Each finding has reproduction steps.
Filed upstream on 15 Dec 2026: F1 as openminion#1184, F2 as #1185, F3 as #1186 and F4 as #1187; the live
numbers for F6 were added to #719 (links at the end). F7 followed on 16 Dec as #1219.

**OpenMinion 0.1.27** came out on 15 Dec 2026, after our runs. Apart from the version number, its only
code changes are five files under `modules/brain/` about recovering when a plan is missing
([comparison](https://github.com/openminion/openminion/compare/v0.1.26...v0.1.27)). The code behind
F1–F5 (context budgets, the skill snippet, skill ingestion and selection, the skill CLI, the SDK result)
is the same, and so is the task-entry code the OpenMinion team traced for F6. We have not re-run the live
rehearsals on 0.1.27.

Two sources:

- **Sweep (no key):** `scripts/sweep_openminion_examples.sh` runs `rehearse check` over 23 skills from
  OpenMinion's repository at commit `737d479` (10 Dec 2026), against the `openminion==0.1.26` package:
  the 22 example skills in `examples/skills/` (its 3 deliberate negative fixtures in
  `cli-chat-smoke-invalid/` left out) and the one skill in `docs/skills/`, `blockchain-evm`. Until 16 Dec
  we called all 23 "example skills"; an OpenMinion maintainer rightly asked us to name the list (#1185).
  Table: [sweep-openminion-examples.md](sweep-openminion-examples.md).
- **Live rehearsals:** three runs of `examples/rehearsals/plan-checkpoints.yaml` (8 practice requests:
  4 should use the skill, 4 should not) on Cerebras `gpt-oss-120b`, 14–15 Dec 2026: 24 turns in all.
  Run 3's recording is in the repo; `rehearse replay examples/rehearsals/plan-checkpoints.yaml
  examples/recordings/plan-checkpoints.jsonl` re-runs it through OpenMinion with no key and confirms
  the same result.
- **Following our own advice:** three more live runs, 15 Dec 2026, of a revised copy of the skill with
  the same requests (`examples/rehearsals/plan-checkpoints-revised.yaml`): 24 more turns. The last run's
  recording is in the repo too. Results in [Following our own advice](#following-our-own-advice-a-revised-copy-of-the-skill).
- **A skill written to fit:** two live runs, 16 Dec 2026, of a short skill of our own
  (`examples/rehearsals/release-notes-compact.yaml`): 16 more turns. Both pass. Run 1's recording is in the
  repo. Results in
  [the last section](#a-skill-written-to-fit-passes-16-dec).

## Live rehearsals at a glance

| | run 1 | run 2 | run 3 (recording in the repo) |
|---|---|---|---|
| picked at the right times | 7 of 8 | 8 of 8 | 7 of 8 |
| what reached the model when the skill was picked | Skill Card + Step 1 of 5 | same | same |
| answers OpenMinion replaced with a canned reply | 3 of 8 | 1 of 8 | 2 of 8 |
| skill checks passed (answers the model wrote) | 1 of 3 | 1 of 9 | 2 of 9 |
| prompt tokens per request (provider-reported) | ~8,600 | ~8,800 | ~8,800 |
| calls the provider throttled (429, retried) | 0 of 25 | 2 of 31 | 1 of 25 |

Runs 1 and 2 used earlier builds of Rehearsal, and what they got wrong is how the tool improved: run 1
graded OpenMinion's canned reply where it had replaced an answer, so its two other gradings are left
out above. Run 2 lost one judge verdict to the same replacement and one to a timeout; the first is
counted above, read from the judge model's own reply. Both problems are fixed (see F6), and run 3
used the final build.

## F1 — A selected skill reaches the model cut to about 120 tokens; its Checks section never does (new; filed as openminion#1184)

**What happens.** In a plain SDK turn (`Agent.run`) where the picker selects one skill, the model
request carries a `[SKILL SNIPPET]` block made of a short header, the skill's Summary / Skill Card,
then the start of its Procedure, ending in `[truncated]`. OpenMinion *stores* the whole recipe
(`openminion skill show <id>` lists every step under `snippets.plan` and the checks under
`snippets.verify`), but what reaches the model is capped.

**Evidence (sweep).**
- 21 of 23 skills arrive cut off (20 of the 22 examples), at 104–124 tokens (median 118, with or without
  the docs skill) whatever the skill's size (130 to ~2,321 tokens); the docs skill `blockchain-evm`
  delivers 124 of ~2,321. That is OpenMinion's skills budget
  for the turn: `skills_tokens=120` (see "Where the cap comes from").
- 27 of 159 recipe parts (17%) reach the model word for word; the median skill delivers 15%; 9 skills
  deliver none.
- **0 of 55 checks** reach the model word for word, across the 20 skills that have checks. 6 arrive only
  in other words, in the 4 skills whose Skill Card restates them; the other 49 never arrive in any form.
  One of the 6 shows the limit of that route: `cli-chat-smoke-debug`'s card says "Follow 5-step
  checklist", and the model gets that rule but only the title of Step 1.
- `plan-checkpoints`: OpenMinion stores per-mode snippets of ~134 (act), ~175 (plan) and ~92 (verify)
  tokens; the model receives the header, the Skill Card and Step 1 of 5.

**Correction (15 Dec, v0.1.1).** Until v0.1.1 this page said 115–163 tokens (median 146), 152 for
`blockchain-evm`, and 7 checks in other words, and openminion#1184 repeats those figures. Rehearsal's
measurement ran past the end of the system message into the next message, the request, and counted it
as part of the skill; in `check` that request is the skill's own description. Fixed, and re-measured
from the same sweep: the word-for-word figures (27 of 159 parts; 0 of 55 checks) do not change.

**Evidence (live).** In all three runs, every request that picked the skill delivered the same block:
header, Skill Card, Step 1 of 5, `[truncated]` (~116 tokens). The one check whose words never reached
the model, "Contains 2-5 checkpoints", failed in all 7 graded answers the model wrote; their plans had
7 to 19 checkpoints. The Skill Card's "Hard rules" line repeats the other two checks in other words
("each task has Action + Verify; end with Next action"), so those did arrive, yet each passed in only
2 of the 7 answers. Delivery is necessary, not sufficient.

**Reproduce.**
```bash
pip install -e .        # this repo; pins openminion==0.1.26
rehearse check examples/skills/plan-checkpoints
# stored 8/8 · reached model 12% (cut off), with the list of steps and checks that never arrived
```
The throwaway OpenMinion home is kept next to the report the check prints (`<run folder>/workspace`);
`OPENMINION_HOME=<run folder>/workspace/home OPENMINION_DATA_ROOT=<run folder>/workspace/data openminion skill show plan-checkpoints`
shows every step stored.

**Where the cap comes from (our reading of the 0.1.26 source).**
`modules/context/retrieval/materials.py` → `resolve_skill_snippet()` renders each selected skill with
`max_tokens = max(80, skills_tokens // len(skill_refs))`. `skills_tokens` comes from the context
budget presets in `modules/context/schemas/budgets.py` (between 40 and 250; the `decide` preset is
120) and is raised only in `act` (≥ 240) and `plan` (≥ 320) modes by
`modules/context/pack/budgeting.py` → `_apply_mode_budget_bias()`. With two skills selected, each gets
the 80-token floor (`max(80, 120 // 2)`). We found no configuration key or environment variable that
changes it.

**Why it matters.** Steps after the first and the Checks section are invisible to the model, while
`skill test` passes and the run result looks normal. Authors cannot see the loss. Rules survive only
if the skill repeats them in its Skill Card, and only in that card's words.

**Suggested fix.** (1) Size the per-skill budget from the selected skill's stored snippet (or make
`skills_tokens` configurable per agent); (2) include the verification rules in the snippet used for
answering; (3) at minimum, report it: `skill_snippet_truncated`, stored vs delivered size, in run
metadata.

**Maintainer triage (15 Dec, dev `9240d6d7`).** Confirmed with OpenMinion's own ingestion and rendering of
`plan-checkpoints`: the decide budget (120) truncates it. They found a second mechanism we had not: the
plan phase (budget 1500) is not truncated but leaves out the verification section by design of its
section selection, so a bigger budget alone would not fix it; the act (240) and verify (1500) phases do
include the checks. With two selected skills the floor gives 80 tokens each, not half. They asked for a
bounded proposal (which phase must carry required verification instructions, traced through the real
delivery path) rather than a budget raise or a full-skill fallback; brain/core changes are on hold.

## F2 — `openminion skill test` reports "passed" when the portable-format check fails (new; filed as openminion#1185)

**What happens.** `skill test` returns `outcome: "passed"` while
`bundle_results[0].portable_conformance` is `{"ok": false, "errors": ["portable.name_invalid"]}`.
In the sweep, **21 of the 22** example skills fail the portable check (the docs skill passes it)
(`portable.name_invalid` ×18; `front_matter_required` + `name_required` + `description_required` ×3),
and `skill test` reports every one of them as **passed**.

**Reproduce.**
```bash
openminion skill test examples/skills/plan-checkpoints   # outcome: passed
# ...report.bundle_results[0].portable_conformance: {"ok": false, "errors": ["portable.name_invalid"]}
```
(`--require-portable` turns it into a failure, but the default run says "passed".)

**Suggested fix.** Show portable-format errors in the summary and outcome (e.g. `passed_with_warnings`),
or default `--require-portable` on for skills that declare Agent Skills front matter.

**Maintainer response (15 Dec, dev `9240d6d7`).** This is the intended contract: `skill test` reports the
native harness result by default, and `--require-portable` also gates on portable conformance (an existing
test protects it). They track it as output and guidance clarity, not a gate bypass, and welcome a concise
proposal that makes the two results unmistakable. So read F2 as "the default output is easy to misread",
not "the check is broken".

## F3 — The picker is not shown front-matter `when_to_use`, and `description` only as a fallback (new; filed as openminion#1186)

**What happens.** The picker prompt lists each skill as `id | canonical_name | name | summary | tags | tools`.
`summary` is the Skill Card / Summary section. The front-matter `description` is not shown, and
`when_to_use`, the natural place to say when a skill applies, is dropped at ingest as an unknown key.
In the sweep, `when_to_use` is dropped at ingest in **14 of the 22** example skills (`unknown_front_matter_key`),
along with `scopes_required` (13) and `outputs` (13); 14 skills also get `h2_flattened_into_parent` warnings.
What the picker is actually shown, per skill, is in the sweep table. The front-matter `description`
appears for **2 of 20** skills that have one (one example and the docs skill), both without a Skill Card
(it stands in as the summary).
`when_to_use` text appears for **1 of 14**, only because that skill repeats the same phrases in its Skill
Card's `**Triggers:**` line.

**Live.** The picker missed `weekend-rust` ("Lay out how I should learn enough Rust this weekend to build
a small CLI tool, with ways to check I'm on track") in 2 of 3 runs. The skill's `when_to_use` covers it
("Task is multi-step and needs tracking"); the picker is shown only the Skill Card's goal and triggers
("Implementation planning, decomposition, execution tracking"). It made no false picks in 12
should-skip decisions, and chose the neighbouring `meeting-notes` and `release-notes` skills for their
own requests.

**Reproduce.** `rehearse check <skill> --markdown out.md` records exactly what the picker is shown,
per skill (see the per-skill sections of the sweep table).

**Suggested fix.** Read `when_to_use` into the catalog entry the picker sees, and show `description`
next to the Skill Card summary rather than only in its place; or update the examples to keys OpenMinion
reads, and warn louder at ingest.

**Maintainer response (15 Dec).** Confirmed: front-matter `when_to_use` is an unrecognized key (the
supported input is a Markdown "When to use" section), and `description` is a summary fallback. They point
out that `plan-checkpoints`' summary still carries its goal, triggers and rules, so "the picker has no
trigger information" is not established, nor that the field caused the `weekend-rust` misses. That is
fair: we showed the field is not shown to the picker, not that it caused the misses. They asked for the
smallest correction to the examples or author guidance first.

## F4 — The SDK result does not say which skill was picked (new; filed as openminion#1187)

**What happens.** `AgentRunResult.metadata["llm_call_counts_by_purpose"]` shows
`"skill_selection": 1`, but neither the result nor the session timeline records which skill ids
were selected, why, or how much of each was delivered. Rehearsal has to read the model traffic to find out.

**Suggested fix.** Add `selected_skill_ids`, `skill_selection_mode` / `reason` and the delivered
snippet size to run metadata and the timeline.

**Maintainer response (15 Dec).** Called it a useful observability proposal: OpenMinion already emits
`skill.prerouting` and `skill.selected` telemetry events with the selected ids, mode, reason and version,
but they do not reach the result or the session timeline. They asked for a compatibility proposal that maps
those events to result and timeline fields, with delivery facts measured by the renderer itself.

## F5 — Run metadata values are JSON strings (minor)

`result.metadata["llm_call_counts_by_purpose"]`, `["llm_usage_coverage"]` and others are JSON
*strings*, not dicts, so `metadata[...]["skill_selection"]` fails. Rehearsal decodes them.

## F6 — A valid answer is swapped for a canned reply when the model's `task_update` has no `objective` (known: #719, #895; the live numbers are ours)

Known upstream as openminion #719 ("An invalid optional task_update on a first turn ends it with
'Please restate the current task'") and #895 (task-context preflight discards a turn's tool calls and
returns a canned clarify). What the live runs add: how often it happens with a popular open model and its exact
trigger, plus a recording that replays it with no key. The schema cause below was first reported on
#719 (7 Dec) and confirmed there by a maintainer; we added our numbers there on 15 Dec.

**What happens.** On the answer turn the model calls OpenMinion's `respond` tool with its answer and a
`task_update`. When that `task_update` starts a task (`"operation": "start"`) without an `objective`,
OpenMinion drops the whole reply and returns "I could not safely update the task conditions. Please
restate the current task and its required conditions." `AgentRunResult.run_state` is `completed` and
nothing is raised, so an app cannot tell its user got a canned line instead of an answer.

**Evidence (live, 24 turns).** 6 answers were replaced (3, 1 and 2 per run), on should-use and
should-skip requests alike; the discarded answers were complete, 237 to 4,137 characters. All 6
replaced replies carried `task_update: {"operation": "start", "expected_revision": 0, "user_quote": …}`
with no `objective`; all 16 answers that got through included one. The three later runs of the revised
skill (below) lost 6 more of 24 answers (2 per run) with the same trigger: 12 of 48 live turns in all. The
compact skill's two runs (16 Dec, last section) lost 3 more of 16, the same way: 15 of 64.

**Likely cause** (first reported on #719). In the `respond` schema OpenMinion sends to the model, `task_update.required` is
`["operation", "expected_revision", "user_quote"]`. `objective` is optional in the schema; only the
description says "start/replace requires a resolved objective". A model that follows the schema may
leave it out.

**Maintainer response on #719 (15 Dec, dev `9240d6d7`).** An OpenMinion team member traced our case
through the task-entry code. With the same first-turn input, no `task_update` keeps the answer; a `start`
update with a valid revision and quote but no `objective` raises "A new task requires an objective", and
OpenMinion turns that into its clarification reply; adding the `objective` keeps the answer. They wrote
that this "supports the operation-specific schema/validator gap". They did not confirm that the missing
field was the only difference across all 24 requests: our frequencies and replay remain our evidence.
For a fix they ruled out making `objective` always required (it is optional for update and cancel) or
filling it in silently, and asked that it stay in the existing task-update code; brain/core changes are on
hold, so this is evidence review, not approval of a fix.

**Typed agents fail differently (known: #1087; our evidence is on #1170).** The judge is
`Agent(output_type=JudgeReport)` with instructions that end "Return JSON only, matching the schema." In 1 of
3 gradings in runs 2 and 3, the judge model's reply was valid `JudgeReport` JSON, and the closure judge
returned it as a string in `final_answer`. OpenMinion's argument decoder (`_decode_bridge_json_like`)
turned that string into a dict, so `ClosureJudgment` failed (`final_answer: Input should be a valid
string`); the turn ended with "[act] closure judgment unavailable; turn marked unverified and stopped. …"
and `Agent.run` raised `AgentOutputValidationError` on that text (telemetry:
`brain.closure_gate.invalid_structured_output`, then `brain.fail_closed.judge_invalid_output`). The
recorded reply reproduces it offline; details in [our comment on #1170](https://github.com/openminion/openminion/issues/1170#issuecomment-7735945594). We first put it down to
#720 (a truncated copy), then to #1170's raw-JSON instructions, until the recording showed the cause.

**Maintainer response on #1170 (15 Dec).** An OpenMinion team member independently checked our recording
(commit `8e43c58`, line 16) against their current code: the raw `submit_output` arguments validate as
`ClosureJudgment`, and the real normalisation step turns the JSON-text `final_answer` into a dict, which
then fails validation. They wrote that this "substantiates the adapter-decoding mechanism for this
recorded case and belongs with #1087". It does not establish the cause of every earlier #1170 report, and
our replay, the 2-of-9 frequency and the manifest figures remain our evidence (they did not rerun a
model). The same day another contributor opened fix PR
[openminion#1194](https://github.com/openminion/openminion/pull/1194) (`Refs #1170`, `Refs #1087`). On
16 Dec the team member requested changes (two schema cases still lose valid data, a format check fails,
and they want the smallest correction in the existing code) and said provider/brain/core scope stays on
hold. We have not opened a fix PR of our own.

**Suggested fix.** Make `objective` required for `start`/`replace` only, in the schema (or split the
operations); it is optional for update and cancel, and the review above ruled out making it always
required or filling it in silently. Keep the answer and drop an invalid `task_update` rather than
discarding the reply; at minimum, report the replacement in run metadata.

**How Rehearsal handles it.** It compares the `answer` in the model's last `respond` call with
`result.text`, marks the case "canned reply" with the reason, grades what the model wrote, and lists
it as an OpenMinion problem rather than the skill's. When the judge's verdicts are dropped, it reads
them from the judge model's reply in the recording.

**Reproduce.** `rehearse replay examples/rehearsals/plan-checkpoints.yaml examples/recordings/plan-checkpoints.jsonl`
shows "canned reply" for `onboarding-redo` and `release-notes`; the recording holds the model's original
`respond` calls.

## F7 — The user sometimes sees the model's raw tool call instead of its answer (new; filed as openminion#1219)

We searched OpenMinion's issues on 15 Dec 2026 ("raw JSON", "tool call as text", "respond not called" and
similar) and found no report of this. Searching again before filing on 16 Dec, we found a related report,
[openminion#1141](https://github.com/openminion/openminion/issues/1141) (13 Dec): Gemma 4's own
`call:respond{…}` syntax leaking in subagent runs. Ours is a different shape from a different model in a
plain `Agent` turn, so we filed it separately as [#1219](https://github.com/openminion/openminion/issues/1219) and linked the two.

**What happens.** On the answer turn OpenMinion offers the model its `respond` tool with
`tool_choice: "auto"`. `gpt-oss-120b` often answers in text instead of a native tool call, and OpenMinion
handles that when the text is its unified-entry form, `{"tool_calls": [{"name": "respond", "arguments":
{…}}]}`. But three times the model wrote only the tool's arguments: `{"answer": "Here's a concise
step-by-step plan…\n\n## Checkpoint 1: …", "freshness": {…}, "task_update": {…}}` (one had `answer`
alone), with `finish_reason: "stop"` and no `tool_calls`. OpenMinion did not recognize these and returned
the text as `result.text`, so the user saw braces, literal `\n` sequences and, in two of the three, the
`freshness` and `task_update` blocks around the plan. `run_state` is `completed` and nothing is raised.
The model is at fault for the wrong shape, but OpenMinion passes on text that parses as the `respond`
arguments without a check.

**Evidence (live, 48 turns in six runs).** The answer turns held 30 native `respond` calls and 15 text
replies in the unified-entry form (one of them malformed), all read correctly (apart from F6's canned
replies), and 3 replies with the bare arguments, all 3 shown to the user as raw JSON: `sqlite-to-postgres`
in run 3 of the original skill, and `onboarding-redo` in the 0.0.2 and 0.0.4 runs of the revised copy.
Each held a complete plan inside the JSON (1,632 to 3,537 characters). In the 0.0.4 one the `task_update`
had no `objective`; because OpenMinion never read it as a tool call, F6's canned reply did not replace it.

**Suggested fix.** When an answer turn ends without a tool call and its text parses as the `respond`
arguments, unwrap it (show `answer`, check `task_update` as usual) or ask the model to retry with the
tool; at the least, say so in run metadata.

**How Rehearsal handles it.** "answer shown" says "raw JSON" for the case, the scorecard counts it, and
a warning explains it. The judge grades the text the user saw.

**Reproduce.** `rehearse replay examples/rehearsals/plan-checkpoints-revised.yaml examples/recordings/plan-checkpoints-revised.jsonl`
shows "raw JSON" for `onboarding-redo`; the model's reply is in lane `case:onboarding-redo`, seq 14, of
the recording (line 15). Without a model: OpenMinion's own text parser reads the wrapped form
`{"tool_calls": [...]}` as a `respond` call but returns no call for the bare arguments, and its leak
detector does not flag them; the ten-line script is in #1219. In `modules/llm/providers/tool_calling/contracts.py`,
`_infer_single_tool_call_from_schema_payload` infers only `file.write` and `exec.run` from bare arguments.
These functions are the same on OpenMinion's `main` and `dev` branches as of 16 Dec.

## Already known (seen again, not counted as ours)

- openminion#1022: `result.text` is prefixed with the agent's name ("rehearsal-actor: …").
- openminion#811: long `Agent(instructions=…)` is truncated silently. We kept judge instructions short.
- openminion#1074: one-line turns send very large prompts. Measured from the provider's usage in the live
  runs: ~8,600–8,800 prompt tokens per request (the picker ~500, the answer turn ~8,000) with memory off.
- openminion#719, #895: see F6.
- openminion#1087 (cause) and #1170 (symptom): "closure judgment unavailable" when the closure judge's
  `final_answer` is JSON; seen in the judge (see F6).

## Filed upstream (15–16 Dec 2026, as Nailer)

All four issues were triaged by an OpenMinion team member on 15 Dec and labelled
`status:maintainer-investigation`; their replies are summarised under F1–F4. None is approved for a fix
yet (they asked for bounded proposals, and brain/core changes are on hold), so we have opened no fix PRs.
The same team member also checked our evidence on #719 and #1170 against their code and confirmed both
mechanisms (see F6); for #1170, another contributor has since opened fix PR #1194, which is under review.
F7 was filed on 16 Dec as [#1219](https://github.com/openminion/openminion/issues/1219).

On 16 Dec we corrected our own figures in public: [on #1184](https://github.com/openminion/openminion/issues/1184#issuecomment-7770940017) (the block is ~120 tokens, not
~150, with the corrected sizes and counts) and [on #1185](https://github.com/openminion/openminion/issues/1185#issuecomment-7770941051) (the exact list of 23 skills, with
figures for the 22 examples alone).

- F1: [openminion#1184](https://github.com/openminion/openminion/issues/1184): a selected skill reaches the model cut to about 120 tokens; its Checks section never arrives
- F2: [openminion#1185](https://github.com/openminion/openminion/issues/1185): `skill test` reports "passed" while `portable_conformance.ok` is false
- F3: [openminion#1186](https://github.com/openminion/openminion/issues/1186): the picker is not shown front-matter `when_to_use`, and `description` only as a fallback
- F4: [openminion#1187](https://github.com/openminion/openminion/issues/1187): `AgentRunResult` does not say which skill was selected (enhancement)
- F6: [live numbers added to #719](https://github.com/openminion/openminion/issues/719#issuecomment-7735757067); the mechanism was [confirmed by the team](https://github.com/openminion/openminion/issues/719#issuecomment-7737360072) on 15 Dec
- F6, typed judge: [evidence on #1170](https://github.com/openminion/openminion/issues/1170#issuecomment-7735945594): the recorded request/response, schema and manifest, plus an
  offline check showing #1087's decoder breaks the closure judge's `final_answer`; [confirmed by the team](https://github.com/openminion/openminion/issues/1170#issuecomment-7737358950)
  on 15 Dec, and the subject of another contributor's fix PR [#1194](https://github.com/openminion/openminion/pull/1194)
- F7: [openminion#1219](https://github.com/openminion/openminion/issues/1219): a text reply holding only the `respond` arguments reaches the user as raw
  JSON (16 Dec, with a model-free repro; related to #1141)

## Following our own advice: a revised copy of the skill

F1's advice to skill authors is "put what the model must follow, the checks especially, at the very
start". We tried it on a copy of `plan-checkpoints` (`examples/skills/plan-checkpoints-revised/`; its
`NOTICE.md` lists every change) and rehearsed three revisions live on 15 Dec 2026, with the same 8
requests, the same model and judge, and the same pass mark (75% of the skill's checks). We report every
run we made.

| | original (run 3) | revision 0.0.2 | revision 0.0.3 | revision 0.0.4 (recording in the repo) |
|---|---|---|---|---|
| picked at the right times | 7 of 8 | 8 of 8 | 8 of 8 | 8 of 8 |
| skill block the model received | ~116 tokens | ~117 | ~124 | ~114 |
| recipe parts (5 steps + 3 checks) that arrived word for word | 1 of 8 | 2 of 8 | 4 of 8 | 3 of 8 |
| the skill's 3 checks, word for word | 0 (2 in other words) | 1 | 3 | 3 |
| checks passed | 2 of 9 (22%) | 6 of 12 (50%) | 7 of 12 (58%) | 7 of 12 (58%) |
| answers replaced with a canned reply (F6) | 2 of 8 | 2 of 8 | 2 of 8 | 2 of 8 |
| answers shown as raw JSON (F7) | 1 of 8 | 1 of 8 | 0 of 8 | 1 of 8 |
| verdict | FAIL | FAIL | FAIL | FAIL |

Each check, over the plans that were graded:

| check | original | 0.0.2 | 0.0.3 | 0.0.4 |
|---|---|---|---|---|
| Contains 2-5 checkpoints. | 0 of 3 | 1 of 4 | 1 of 4 | 0 of 4 |
| Every task has Action and Verify. | 1 of 3 | 3 of 4 | 3 of 4 | 4 of 4 |
| Ends with Next action. | 1 of 3 | 2 of 4 | 3 of 4 | 3 of 4 |

What changed between revisions: 0.0.2 added a format line and rules to the Skill Card; 0.0.3 put the three
checks in the Card word for word; 0.0.4 added "2-5 … headings, never more (merge stages if needed)" to the
format line, which pushed Step 1 past the cut.

**What this shows.**

- Putting the checks where the model can see them works for two of the three. Once they arrived word for
  word (0.0.3 and 0.0.4), "Action and Verify" passed 7 of 8 times and "Next action" 6 of 8, against 1 of 3
  each for the original.
- The limit on stages did not work. The plans had 6 to 10 stages even when the block said "2-5 … never
  more". `gpt-oss-120b` writes as many stages as the task seems to need; rewording the skill did not change
  that, and the 120-token cut leaves no room to say more.
- Every revision still fails, so `rehearse admit` refuses each one (exit code 1). We did not lower the
  pass mark or change the judge to get a PASS.
- Limits: four graded plans per run, one model, and the judge is the same model. One run's percentage can
  move by a check or two, so read the trend, not the exact numbers.

## A skill written to fit passes (16 Dec)

F1 says the model sees about 120 tokens of a selected skill, and only its Skill Card and steps, never the
`# Checks` section. So we wrote a short skill to that budget, `examples/skills/release-notes-compact/` (our
own, MIT): two steps and three one-line checks, with the checks repeated in the Skill Card. The whole
block is 104 tokens. `rehearse check` shows all 5 parts reaching the model word for word, and the skill
passes OpenMinion's portable-format check.

Its plan (`examples/rehearsals/release-notes-compact.yaml`) has 8 requests: 4 that should use the skill
(one of them with no release-notes words) and 4 that should not, two of them traps (a planning request,
and standup notes that mention "release notes"). The neighbours are `plan-checkpoints-revised` and
`meeting-notes`. The pass marks are the same as above: 80% right picks, 75% of the skill's checks.

| | run 1 (recording in the repo) | run 2 |
|---|---|---|
| picked at the right times | 8 of 8 | 8 of 8 |
| what reached the model when the skill was picked | the whole skill: 5 of 5 parts, word for word | same |
| answers OpenMinion replaced with a canned reply | 2 of 8 (two the skill should skip) | 1 of 8 (the v2.4 notes) |
| skill checks passed (answers the model wrote) | 11 of 12 | 11 of 12 |
| the check that failed | the v2.4 notes kept "(Project Falcon)" | the request with no release-notes words got a plain list, without New / Improved / Fixed |
| gradings read from the judge model's own reply (#1170) | 1 of 4 | 1 of 4 |
| prompt tokens per request (provider-reported) | ~9,725 | ~8,734 |
| calls the provider throttled (429, retried) | 1 of 30 | 0 of 23 |
| verdict | **PASS** | **PASS** |

Both failed checks are real. In run 1 the v2.4 notes kept "(Project Falcon)", a code name the skill says to
drop; in run 2 the request with no release-notes words got a plain bullet list, without the three headings.
F6 still happened: in run 2 OpenMinion replaced the v2.4 notes with its canned reply, so that user would not
have seen them, although the model's own answer passed all three checks.

With run 1's report as evidence, `rehearse admit` switched the skill on in a throwaway OpenMinion
home, and `openminion skill show release-notes-compact` gives status `verified`. Doing that for real found
a bug in Rehearsal's own `admit`: OpenMinion refuses skill paths containing `..`, which every plan-relative
path has. It is fixed in v0.1.2 (see RELEASE.md).

**What this shows.**

- When a skill fits what OpenMinion delivers, the skill's side works: the picker chose right in all 16
  cases, both traps included, and the answers passed 22 of 24 checks the model could see.
- It does not fix OpenMinion's own problems: canned replies replaced 3 of the 16 answers (F6), and 2 of 8
  gradings had to be read from the judge model's own reply (#1170).
- It also shows the cost of F1. To fit, this skill had to shrink to two steps and three one-line checks,
  and an author cannot see that limit without measuring it. The planning skill above still fails.
- Limits: one skill, two runs, one model, a short and well-defined task, and the judge is the same model.
