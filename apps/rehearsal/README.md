# Rehearsal

[![tests](https://github.com/Nailer/rehearsal/actions/workflows/tests.yml/badge.svg)](https://github.com/Nailer/rehearsal/actions/workflows/tests.yml)

**Dress rehearsals for OpenMinion agent skills.**

A *skill* is a recipe you give an agent: a `SKILL.md` with steps and checks. Before you switch one on,
Rehearsal plays practice requests through a real [OpenMinion](https://github.com/openminion/openminion)
agent and answers three questions:

1. **Does the agent pick the skill at the right moments**, and leave it alone when it should?
2. **Does the whole recipe reach the model**, or only part of it?
3. **Does the answer follow the recipe**, judged against the skill's own checks?

It prints a scorecard, keeps a recording you can replay with no key, and can switch the skill on
with the passing report attached as evidence.

Built for Cortensor Hackathon #5 on `openminion==0.1.26`. MIT licensed. Entry: [DoraHacks BUIDL](https://dorahacks.io/build/54957) ·
[community-projects PR #213](https://github.com/cortensor/community-projects/pull/213).

**Demo video (4 min 47 s, narrated):** [watch it in the browser](https://cdn.jsdelivr.net/gh/Nailer/rehearsal@c59a271/docs/demo/rehearsal-demo.mp4) (served from this repo by the
jsDelivr CDN; the file is [docs/demo/rehearsal-demo.mp4](https://github.com/Nailer/rehearsal/blob/main/docs/demo/rehearsal-demo.mp4)). Real terminal recordings of a free
check, a replayed live run, a live run of our revised skill and `admit` refusing it, then the short skill
that passes (replayed with no key) and `admit` switching it on. Captions and a computer voice (macOS `say`)
were added afterwards; [docs/DEMO.md](docs/DEMO.md) says how it was made.

## Try it

No key, and nothing is sent to a model. A few minutes the first time, install included (2½ in CI on
Linux, 4½ on an Intel Mac).

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/Nailer/rehearsal?quickstart=1)

- **In your browser:** click the button. You need a GitHub account; the Codespace runs on the free monthly
  hours of whoever opens it. It installs Rehearsal while it starts; then type `./try.sh` in its terminal.
- **On your machine** (macOS or Linux, Python 3.11 or newer):

  ```bash
  git clone https://github.com/Nailer/rehearsal && cd rehearsal && ./try.sh
  ```

[`try.sh`](try.sh) installs Rehearsal into `.venv` the first time, then runs three steps: the free check (how
much of three skills reaches the model), a replay of a recorded live run that PASSED, through the real
OpenMinion runtime, and `rehearse admit` switching that skill on in a throwaway OpenMinion home (yours is never
touched). `./try.sh --all` also replays the two recorded runs that FAIL. CI runs `./try.sh --all` on every
push, in the same image a Codespace uses. To rehearse your own skill, see [Quick start](#quick-start).

## What it found

**Three live rehearsals** of OpenMinion's own `plan-checkpoints` skill on Cerebras `gpt-oss-120b`
(8 practice requests each, 24 turns):

- **The skill picker did well**: 22 of 24 decisions right, no false alarms. Both misses were the same
  request, one the skill's `when_to_use` covers; the picker is never shown `when_to_use` (we have not
  shown that this caused the misses).
- **The model got the skill's summary card and Step 1 of 5, every time.** The one check that never
  reached it ("2–5 checkpoints") failed in all 7 graded answers, which had 7 to 19 checkpoints. The two
  rules the summary card repeats did arrive, and were followed in 2 of 7.
- **OpenMinion swapped 6 of 24 answers for a canned reply**, "I could not safely update the task
  conditions. Please restate the current task…", while the SDK reported the turn as completed. Every
  swapped answer had a `task_update` without `objective`; every kept one had it. This is known upstream
  (#719, #895); Rehearsal flags it and grades what the model actually wrote.
- **Typed output is hit too, differently**: in 2 of 9 gradings OpenMinion replaced the judge's valid
  verdicts with a canned "closure judgment unavailable" line (an argument-decoding bug, #1087); Rehearsal reads them from
  the judge model's own reply.
- **Sometimes the user gets the model's raw tool call** (new; filed as [#1219](https://github.com/openminion/openminion/issues/1219)): in 3 of 48 live turns (all six
  runs, below included) the model wrote its `respond` arguments as bare JSON text, and OpenMinion showed the
  user that JSON instead of the plan inside it.

**Following our own advice.** We moved the three checks into the Skill Card of a copy of the skill
(`examples/skills/plan-checkpoints-revised/`) and rehearsed three revisions live (24 more turns):

- From the second revision on, all three checks reach the model word for word; the picker was right 24 of
  24 times.
- Checks passed rose from 22% to 50%, 58% and 58%. Once the checks arrived word for word, "Every task has
  Action and Verify" passed 7 of 8 times and "Ends with Next action" 6 of 8 (1 of 3 each before).
- **It still fails** the 75% pass mark: the plans had 6 to 10 stages against "2-5 checkpoints", even when
  the block said "never more". So `rehearse admit` refuses it. We did not lower the bar or change the judge;
  every run is in [docs/FINDINGS.md](docs/FINDINGS.md).

**A skill written to fit passes.** Then we wrote a short skill to OpenMinion's budget from the start,
`examples/skills/release-notes-compact/`: two steps and three one-line checks, with the checks repeated in
its Skill Card, 104 tokens in all, so `rehearse check` shows all of it reaching the model. Its plan has 8
requests, 4 of them off-topic or traps. Live on 16 Dec, with the same pass marks, it **passed twice**: both
runs picked right 8 of 8 times and passed 11 of 12 checks. The two misses are real: one answer kept the code
name "Project Falcon", another left out the New / Improved / Fixed headings. OpenMinion still swapped 3 of
the 16 answers for its canned reply (the problem above); the judge graded what the model wrote. `rehearse
admit` then switched the skill on in a throwaway OpenMinion home (status `verified`); doing that for real
exposed a path bug in our own `admit`, fixed in v0.1.2.

Three recordings are in the repo (run 3 of the original skill, the last revised run and the passing
compact skill below), so you can replay them with no key (see Quick start, step 2). Five new
findings are filed upstream: [#1184](https://github.com/openminion/openminion/issues/1184), [#1185](https://github.com/openminion/openminion/issues/1185), [#1186](https://github.com/openminion/openminion/issues/1186), [#1187](https://github.com/openminion/openminion/issues/1187) (15 Dec) and [#1219](https://github.com/openminion/openminion/issues/1219) (the raw-JSON one, 16 Dec).
An OpenMinion team member triaged all four on 15 Dec (labelled "maintainer-investigation"): they confirmed
the 120-token cut and found a second cause of missing checks, and they disagreed in part on #1185 and
#1186. They also checked our evidence on #1170 (the judge's decoding bug) and #719 (the canned reply)
against their code and confirmed both mechanisms; another contributor has since opened a fix PR for the
first, [#1194](https://github.com/openminion/openminion/pull/1194). Their replies are summarised in
[docs/FINDINGS.md](docs/FINDINGS.md).

**A free check** (`rehearse check`, no key) over 23 skills from OpenMinion's repo (commit `737d479`): its
22 example skills in `examples/skills/` and the `blockchain-evm` skill in `docs/skills/`:

- **All 23 load, and OpenMinion stores their recipes**: in full for 19 of the 22 that have steps or checks
  (the other 3 lose sections OpenMinion does not read, such as "Stop Conditions").
- **But the model gets a capped excerpt.** In a plain SDK turn the chosen skill arrives as a block of
  about 120 tokens, OpenMinion's skills budget for that turn (`skills_tokens=120`), however long the skill
  is: **21 of 23** are cut off with `[truncated]` (20 of the 22 examples), at 104–124 tokens. The
  largest, `blockchain-evm`, is ~2,321 tokens, and 124 of them reach the model.
- **17% of the recipe arrives word for word**: 27 of 159 steps and checks. 9 skills deliver none.
- **No check reaches the model word for word**: 0 of 55, across the 20 skills that have checks. 6 arrive
  in other words, because 4 skills restate them in their Skill Card; the other 49 never arrive in any form.
- **`openminion skill test` says "passed" for 21 skills that fail its own portable-format check.** That is
  the default by design (`--require-portable` makes it fail); the maintainers treat the output as unclear,
  not the check as broken.
- **The skill picker rarely sees what authors wrote about when to use a skill**: the front-matter
  `description` is shown for 2 of 20 skills that have one (only where there is no Skill Card), and
  `when_to_use`, dropped at ingest as an unknown key in 14 skills, for 1 of 14.

Sweep table: [docs/sweep-openminion-examples.md](docs/sweep-openminion-examples.md) (reproduce with
`scripts/sweep_openminion_examples.sh`, no key, about 10 minutes) · findings with reproduction steps,
including the live runs: [docs/FINDINGS.md](docs/FINDINGS.md)

## Quick start

The same steps as [`try.sh`](#try-it), by hand, and then how to rehearse a skill of your own.

```bash
git clone https://github.com/Nailer/rehearsal && cd rehearsal
python3 -m venv .venv && source .venv/bin/activate   # Python 3.11+
pip install --prefer-binary -e ".[dev]"   # --prefer-binary: no Rust build of `cryptography` on Intel Macs
```

**1. Free check, no key.** What OpenMinion keeps from a skill and how much reaches the model:

```bash
rehearse check examples/skills/plan-checkpoints examples/skills/plan-checkpoints-revised
```

**2. Watch a real rehearsal, no key.** The repo includes recordings of three live runs
(Cerebras, `gpt-oss-120b`). Replaying one runs the real OpenMinion runtime against the recorded model
replies and checks that it reproduces the recorded result. The first two FAIL; the third, a short skill
written to fit what OpenMinion delivers, PASSES:

```bash
rehearse replay examples/rehearsals/plan-checkpoints.yaml examples/recordings/plan-checkpoints.jsonl
rehearse replay examples/rehearsals/plan-checkpoints-revised.yaml examples/recordings/plan-checkpoints-revised.jsonl
rehearse replay examples/rehearsals/release-notes-compact.yaml examples/recordings/release-notes-compact.jsonl
```

Each replay takes about a minute and starts OpenMinion for real, so it needs no network but does need
the install above.

**3. Try the whole flow offline.** A built-in stub model stands in for a real one (no key, no cost;
it proves the plumbing, not the quality):

```bash
rehearse run examples/rehearsals/plan-checkpoints.yaml --stub
```

**4. Rehearse against a real model.** Copy `.env.example` to `.env` and put one provider key in it.
Check the key, the model, and that the provider accepts the requests OpenMinion sends (about a minute):

```bash
rehearse ping --provider cerebras
```

Then rehearse:

```bash
rehearse run examples/rehearsals/plan-checkpoints.yaml --provider cerebras
```

Every model call is recorded to `.rehearsal/runs/<run>/recording.jsonl` (no key, no local paths).
Replay it any time, with no key; the replay says whether it reproduced the recorded result:

```bash
rehearse replay examples/rehearsals/plan-checkpoints.yaml .rehearsal/runs/<run>/recording.jsonl
```

**5. Switch the skill on**, only if it passed, with the report as its verification evidence:

```bash
rehearse admit .rehearsal/runs/<run>/report.json
```

## Commands

| command | key needed? | what it does |
|---|---|---|
| `rehearse check SKILL…` | no | loads each skill into a throwaway OpenMinion and shows what was stored, what reached the model, load warnings and portable-format errors; `--markdown` adds exactly what the skill picker is shown |
| `rehearse ping` | yes | checks the key and model, and sends one of each kind of request OpenMinion makes (picker, answer turn with tools, classifier) |
| `rehearse init SKILL [--draft]` | only with `--draft` | writes a practice plan; `--draft` asks a model for realistic should-use / should-skip requests |
| `rehearse run PLAN` | yes (or `--stub`) | the rehearsal: picks, delivery, graded answers, cost, verdict; exit code 0 = PASS, 1 = FAIL, 3 = INCONCLUSIVE, 2 = bad input |
| `rehearse replay PLAN RECORDING` | no | re-runs a rehearsal from a recording; exit code 0 if it reproduced the recorded result with the same skill and plan, 1 if not |
| `rehearse admit REPORT` | no | `openminion skill ingest` + `skill admit` in your own OpenMinion, with the report as evidence; refuses failed, stub or out-of-date reports, and replays that did not reproduce a recording of the same skill and plan |

**Verdicts.** PASS: the picks and the checks meet the plan's thresholds even if every pick Rehearsal could
not read went the wrong way. FAIL: they miss even if every such pick went the right way. INCONCLUSIVE: in
between, so run it again. A case that ends in a provider error or timeout counts as unknown, not failed.

## A practice plan

```yaml
skill: ../skills/plan-checkpoints
neighbors:                 # similar-topic skills, so the picker has a real choice
  - ../skills/meeting-notes
  - ../skills/release-notes
cases:
  - id: billing-rollout
    request: "We're shipping a new billing page next month. Break the rollout into stages I can tick off."
    expect: use
  - id: standup-summary
    request: "Summarize these standup notes: Ana fixed the login bug; Bo is blocked on API keys."
    expect: skip             # mentions work items, but belongs to meeting-notes
thresholds:
  trigger_accuracy: 0.8      # share of cases where the pick was right
  checks_pass_rate: 0.75     # share of the skill's checks the answers passed
```

The checks come from the skill's own `# Checks` section unless you list them in the plan.

## How it works

```
rehearse run plan.yaml
 ├─ throwaway OpenMinion home ........ openminion setup · skill test · skill ingest · skill admit · skill show
 ├─ recorder on 127.0.0.1 ............ OpenMinion's model calls go through it; the key is added on the way out
 ├─ Agent(agent_id="rehearsal-actor") ...... one SDK turn per practice request, approval callback on
 ├─ observe .......................... which skill was picked · how much recipe reached the model ·
 │                                     whether the user saw the model's answer · cost
 ├─ Agent[str, JudgeReport] .......... typed judge grades each answer against the skill's checks
 └─ scorecard ........................ report.json · report.md · recording.jsonl
```

Details, including why a recorder is needed and how the judge is kept from seeing the skill it grades:
[docs/SDK_WORKFLOW.md](docs/SDK_WORKFLOW.md).

## Providers

| `--provider` | default model | notes |
|---|---|---|
| `cerebras` (default) | `gpt-oss-120b` | free trial works; calls are paced 15 s apart (the limit is 5 requests/min) and retried when the provider is busy |
| `groq` | `openai/gpt-oss-20b` | the open model Cortensor's network serves; Groq's **free** tier allows 8K tokens/min, below one OpenMinion answer turn (~8K prompt tokens measured), so it needs a paid key |
| `cortensor-portal` | `oss-20b` | Cortensor's hosted OpenAI-compatible gateway; key from the Portal (untested: no access yet) |
| `gemini`, `openrouter`, `openai` | pass `--model` | any OpenAI-compatible endpoint works |
| `custom` | pass `--model` | with `--base-url` and `REHEARSAL_API_KEY` |

Keys are read from the environment or `.env` and only ever sent to the provider. They are never
written into OpenMinion's config or into recordings.

## Honest limits

- The stub model checks plumbing and delivery, not quality; only a real model can show whether a skill works.
- Picks and delivered recipes are recognised by OpenMinion 0.1.26's prompt wording, so the version is pinned.
  OpenMinion 0.1.27 (15 Dec) changes only how the brain recovers when a plan is missing, none of the code
  behind our skill findings (see [docs/FINDINGS.md](docs/FINDINGS.md)); we have not run Rehearsal on it yet.
  On another version Rehearsal warns, and if the wording no longer matches, picks show as unknown and the
  verdict as INCONCLUSIVE rather than wrong.
- Live runs are slow and cost tokens: 8 practice requests took 23–33 model calls, ~120–200K tokens (judge
  included) and 6–10 minutes on Cerebras' free trial at 15 s pacing. Calls run one at a time.
- One turn per practice request; skills that need a back-and-forth are not covered yet.
- A live run is a sample, not a measurement: the same plan gave 7, 8 and 7 right picks, and 3, 1 and 2
  swapped answers, in three runs. Run it more than once before trusting a borderline verdict.
- Our PASS is one short skill, two live runs, one model, and a judge that is the same model. It shows a skill
  can pass when it fits what OpenMinion delivers, not that most skills will.
- Rehearsal measures; it does not fix a skill for you. Our own revision found the limit of what a skill can
  change: the model followed two of the three checks once they arrived, but never the stage limit.
- Token counts come from the provider's `usage` when present, otherwise they are estimated (marked `~`).
- The judge is a model too, by default the same one as the agent, and it has not been checked against
  human grading. Every verdict carries an evidence quote you can check.
- "Reached the model" is measured on the text: a step or check counts when its words appear in the skill
  block the model received. A rule restated elsewhere in the skill (often the Skill Card) is shown as
  "only in other words", and a failed check is only blamed on delivery when its words never arrived.

## More

- [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md): each OpenMinion building block we used and what happened
- [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md)
- [docs/FINDINGS.md](docs/FINDINGS.md): issues found, with reproduction steps
- [docs/DEMO.md](docs/DEMO.md): the demo script

## How this was built

With AI assistance, which the hackathon allows: Claude Code (Anthropic's Claude) proposed the idea, wrote
most of the code, tests and docs, and ran the experiments; the author set the goal, reviewed the work and
approved every public step (this repo, the upstream issues and comments, the submission). Commits carry a
`Co-Authored-By: Claude` line. Before submitting, a strict review and the checks after it found 30 bugs in v0.1.0, all fixed in
v0.1.2 ([RELEASE.md](RELEASE.md)). The demo video was rendered by a script from real terminal recordings
(`docs/demo/`); no footage was edited beyond shortening waits.

## License

MIT. `examples/skills/plan-checkpoints/SKILL.md` is OpenMinion's own example and
`examples/skills/plan-checkpoints-revised/SKILL.md` is our modified copy of it; both are Apache-2.0 (see
each folder's NOTICE.md and `examples/skills/LICENSE-APACHE-2.0.txt`).
