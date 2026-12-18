# Release notes — `rehearsal`

## v0.1.2 (2026-12-16)
The first live PASS, and the bug it found.
- **Fixed: `rehearse admit` on real reports.** A plan names its skill relative to itself (`../skills/...`),
  and the report kept that path. OpenMinion's `skill ingest` refuses any path containing `..` ("Path contains
  traversal sequences"), so `admit` failed on every passing report from `rehearse run` with plans laid out
  like the bundled ones. Reports now store the resolved path, and `admit` resolves older ones. The admit test
  passed before only because it used a clean absolute path; it now uses one with `..`.
- **New example that passes.** `examples/skills/release-notes-compact` is a short skill written to fit
  OpenMinion 0.1.26's ~120-token skill block, with its three checks repeated in the Skill Card;
  `rehearse check` shows all of it reaching the model. Two live rehearsals on Cerebras `gpt-oss-120b`
  (16 Dec) passed: each picked the skill right in 8 of 8 cases, and the answers passed 11 of 12 checks each
  time (both failures are real: one answer kept the code name "Project Falcon", another left out the
  headings). `rehearse admit` then switched it on, status `verified`. The first run's recording is in
  `examples/recordings/` and replays to PASS with no key.
- **Demo video (18 Dec).** Two new scenes, recorded the same way: the passing skill replayed with no key,
  and `rehearse admit` switching it on in a throwaway OpenMinion home. It is now narrated, too: a computer voice
  (macOS `say`) speaks each card and caption, and a caption stays on screen until its line is spoken. The video is
  now 4 minutes 47 seconds.
- **Try it in one command (18 Dec).** `./try.sh` installs Rehearsal into `.venv`, then runs the free check, a
  replay that PASSES and `admit` in a throwaway OpenMinion home, with no key; `--all` adds the two replays that
  FAIL. A dev container makes it one click in GitHub Codespaces, and CI runs `./try.sh --all` in that image on
  every push. The package itself is unchanged.

## v0.1.1 (2026-12-15)
A strict review before submission found 27 bugs; checking the fixes found two more, and CI one more. All 30
are fixed, each with a test (49 tests now, 6 of them through the real OpenMinion runtime).
- **Measurement.** The skill block Rehearsal measures now ends with its own message. Before, it ran into the
  user's request, which overstated the block (~150 tokens; it is ~120, OpenMinion's `skills_tokens`) and, in
  `check`, could count words of the skill's own description as delivered. The published sweep moves from 7 to
  6 checks "in other words"; the word-for-word figures do not change. The block also stops at OpenMinion's
  own end mark, so on a retried turn it no longer takes in OpenMinion's retry instruction (~226 tokens).
- **Raw JSON answers.** New "raw JSON" in the "answer shown" column, a scorecard line and a warning when
  OpenMinion shows the user the model's `respond` call as text (finding F7). Older recordings still replay as
  matching.
- **Verdicts.** New verdict INCONCLUSIVE (exit code 3) when the result depends on picks Rehearsal could not
  read or on cases that ended in an error. Before, unreadable picks were left out of the accuracy (1 right of
  8 could PASS), and a provider error made the skill FAIL.
- **Judge.** Verdicts are matched to checks by their text, not their position, and a check the judge skipped
  counts as failed. The answer is fenced with a random marker so it cannot talk to the judge. A blank answer
  on a picked case fails its checks.
- **Replay.** Recordings carry a fingerprint of the skill, neighbours, requests and checks, and a replay with
  changed inputs says so. Unused or out-of-order calls are reported. `replay` exits 0 when it reproduced the
  recording, 1 when not, whatever the recorded verdict.
- **`admit`.** A replay report counts only if it reproduced a recording made with the same skill and plan.
  A moved or changed skill file gets a message, not a traceback.
- **Recorder.** It needs a per-run local key, so other programs on the machine cannot spend your provider key.
  Paths written in JSON's escaped form (non-ASCII user names, Windows paths) are scrubbed too.
- **Skill files.** Steps and checks under `##` headings, "Checklist" / "Validation"-style headings, a UTF-8
  byte-order mark and Windows line ends. The 23 OpenMinion skills in the sweep parse exactly as before.
- **Observation.** Skill ids match exactly (`release-notes` is no longer read as skill `notes`). An
  unrecognised picker prompt makes picks unknown, with a warning, instead of "not picked". Rehearsal warns
  when OpenMinion is not 0.1.26.
- **Runs.** Two versions of one skill in one `check`; a neighbour that is the skill itself; a malformed
  plan, a slow `openminion` step (900 s, `REHEARSAL_OPENMINION_TIMEOUT`) and a missing `--markdown` folder
  give a message instead of a traceback. The process environment is restored after a run, and `init
  --draft` / `--stub` no longer leaves a temp folder behind.
- **Reports.** Text in [brackets] is kept; recipe parts cut off part-way are shown (½); "reached model" also
  shows what arrived only in other words (+≈), with a legend; paths are printed relative to the current
  folder, or with `~` for the home folder.
- **`.env`.** `export KEY=…` lines and inline comments.
- **Errors.** An input error is printed on one line whatever the terminal width; on CI's 80 columns it was
  split mid-sentence.
- **README.** `python3` in the setup line (macOS has no `python`).
- **Examples.** A revised copy of `plan-checkpoints` with its checks in the Skill Card
  (`examples/skills/plan-checkpoints-revised/`), its plan, and the recording of its last live run
  (`examples/recordings/plan-checkpoints-revised.jsonl`, verdict FAIL at 58%; see `docs/FINDINGS.md`).
- **Demo.** A 3-minute captioned video rendered from real terminal recordings (`docs/demo/`).

## v0.1.0 (2026-12-15)
- First release for Cortensor Hackathon #5, built on `openminion==0.1.26` (Python 3.11+).
- `rehearse check`: free, key-free check of what OpenMinion keeps from a SKILL.md and how much of it reaches the model.
- `rehearse init` / `run` / `replay`: practice plans, live rehearsals through the SDK `Agent`, a typed judge
  (`Agent[str, JudgeReport]`), a recording proxy with pacing and retries, and key-free replay.
- `rehearse admit`: switches a skill on in your OpenMinion only with a passing report as verification evidence.
- `rehearse ping`: checks a provider key and model with one small call before a live run.
- Catches OpenMinion replacing the model's answer with a canned reply, grades what the model actually wrote, and
  reads a typed judge's verdicts from the model's reply when OpenMinion drops them.
- Recordings are scrubbed of local paths and carry the run's result, so `replay` confirms it reproduces it. A live
  Cerebras `gpt-oss-120b` run is included: `examples/recordings/plan-checkpoints.jsonl`.
- Sweep of 23 skills from OpenMinion's repo, its 22 examples and `docs/skills/blockchain-evm` (`scripts/sweep_openminion_examples.sh`), findings in `docs/FINDINGS.md`.
