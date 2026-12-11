# Hallmarked

**Goal:** Hallmarked runs several independent agent reviewers on a pull request or issue, keeps only the findings that survive mechanical checks and a cross-model judge, and leaves an evidence bundle anyone can verify and replay.

What this repository does today: it checks a review file against a local git repo with mechanical rules, writes a signed, hash-chained evidence bundle, and verifies it offline. The `review` command also runs OpenMinion reviewer workers on a pinned snapshot; that path is implemented but has not been run against live providers yet.

## Status

| Part | State |
|---|---|
| Mechanical checks, evidence bundle, offline verify | implemented |
| Live multi-model review on OpenMinion | implemented, not yet run live |
| Judging (two judges, second opinion, human gate, merged final review) | implemented, offline only (echo); not yet run live |
| Canaries (worker, clean, judge) | implemented, offline only (echo); not yet run live |
| Reputation report | implemented, offline only (echo); not yet run live |
| Issue triage (`triage`) | implemented, offline only (echo and a recorded snapshot); not yet run live |
| Approval-gated `post` | implemented, tested only against a replaced GitHub call; not yet run live |
| Notes (`notes`: `BUILDING_BLOCKS_TESTED.md`, `WHAT_WE_LEARNED.md`) | generated from the committed live and offline probe bundles |

Building blocks (OpenMinion 0.1.25), one row each. The role column is what Hallmarked does; a fallback is a recorded route, never shown as the block working. Details and code links: [docs/SDK_WORKFLOW.md](docs/SDK_WORKFLOW.md). The live column is from the signed bundle [`evidence/probe-live`](evidence/probe-live) (2026-12-09, `rosters/live.yaml`: Gemini free tier and OpenRouter `:free` models), given as Gemini / OpenRouter. That run was on free tiers only and 12 of its 24 results failed on provider quotas (`rate limited`), not on the block; those cells are not yet measured. The offline column is from the committed, signed probe bundle [`evidence/probe-offline`](evidence/probe-offline) (`hallmarked probe --allow-echo` with `rosters/example.yaml`, 2026-12-09). Check it with `uv run hallmarked verify evidence/probe-offline --public-key keys/hallmarked.pub`; CI verifies every bundle under `evidence/` against that pinned key.

| Block | Role in Hallmarked | Offline (echo), `evidence/probe-offline` | Live (Gemini / OpenRouter), `evidence/probe-live` |
|---|---|---|---|
| Execution | each reviewer and judge turn is `Agent.run` in its own process | worked (offline) | worked / worked |
| Models | roster across providers | none to test offline | both providers answered a turn |
| Tools | read-only snapshot tools for reviewers | probe not run offline (needs a live provider) | worked / worked |
| Structured output | own strict parser on `result.text`; `output_type` only probed | worked with workaround (offline) | worked with workaround / worked with workaround (#1004) |
| Permissions | `post` through `approval_callback` with a typed `yes` | probe not run offline (needs a live provider); `post` tested with a fake GitHub call | failed: rate limited / failed: the read-only tool's answer did not reach the reply (free model; unconfirmed) |
| Sessions | one session id per worker per job | worked (offline; content carry-over not checked) | failed: rate limited / failed: store held 2 user and 1 assistant messages (second turn likely rate limited; unconfirmed) |
| Skills | rubric `SKILL.md` ingested, admitted, named in the message | worked with workaround (offline) | failed: rate limited / failed: rate limited |
| Memory | fallback: lessons file (a pinned memory block did not reach a turn in plan 0) | probe failed (offline), fallback used | failed: rate limited / failed: rate limited |
| Tasks | fallback: printed crontab line (or `openminion cron create` when a daemon runs) | worked with workaround (offline) | worked with workaround / worked with workaround (cron run only queues without a daemon) |
| MCP | entry-point registrar behind `openminion mcp serve`; tools `openminion.tool.plugin.hallmarked.*` | worked with workaround (offline) | worked with workaround / worked with workaround |
| Delegation | probe only | worked with workaround (offline) | failed: rate limited / failed: rate limited |
| Daemon / HTTP | probe only | not run (no daemon) | not run / not run (no daemon) |
| Diagnostics | `doctor --check-turn` preflight stored in every bundle | worked (offline) | failed: rate limited / failed: rate limited (both worked in the smoke run minutes earlier) |

The live phase is written down step by step in [docs/LIVE_RUNBOOK.md](docs/LIVE_RUNBOOK.md); results go into `docs/BUILDING_BLOCKS_TESTED.md` and `docs/WHAT_WE_LEARNED.md` only through `hallmarked notes`.

The model-free core is the part that has been exercised end to end: you give it a review (a JSON file) and a git repository, it checks every finding against the code, writes a signed bundle, and `verify` re-checks that bundle offline. It makes no network calls and calls no model.

## Install

Needs Python 3.11 or newer, [uv](https://docs.astral.sh/uv/) and git.

```bash
uv sync
```

Run the commands below from this folder (`hallmarked/`), because `check` looks for its rubric in `rubrics/code-review` relative to the current directory (override with `--rubric`). Use `uv run hallmarked ...`, or activate `.venv` and call `hallmarked ...`.

## Walkthrough

The example target is a one-line change in the public OpenMinion repository. Both commits are pinned by full SHA. The only network use is the `git fetch`; Hallmarked itself never touches the network.

1. Pick a scratch folder and fetch the two commits (the head commit and its parent):

```bash
export WORK=/tmp/hallmarked-walkthrough
mkdir -p "$WORK"
git init -q "$WORK/openminion"
git -C "$WORK/openminion" remote add origin https://github.com/openminion/openminion
git -C "$WORK/openminion" fetch -q --depth 2 origin 5cdbafdf6552873ad1a26ce3af9ace1560c590db
```

2. Create a signing key pair (the private key never leaves `$WORK/keys`, keep it out of version control):

```bash
uv run hallmarked keygen --out "$WORK/keys"
```

3. Write a review. The finding quotes line 78 of `tests/scripts/test_release_workflow.py` at the head commit, a line that this commit changed:

```bash
cat > "$WORK/review.json" <<'JSON'
{
  "summary": "Reformats one assertion onto a single line; behaviour is unchanged.",
  "no_issues_found": false,
  "findings": [
    {
      "file": "tests/scripts/test_release_workflow.py",
      "line_start": 78,
      "line_end": 78,
      "quote": "assert RELEASE_WORKFLOW.count(\"ref: 19ec40cdaf11871d01e99fa677cbf27225f16a37\") == 3",
      "claim": "The test pins the recovery commit by counting how often its ref appears in the workflow text, so the expected count of 3 must be updated together with the workflow file.",
      "severity": "nit",
      "severity_reason": "Observation about coupling between a test and a workflow file; nothing here is broken.",
      "symbols": ["RELEASE_WORKFLOW"]
    }
  ]
}
JSON
```

4. Check the review against the repository. This writes the bundle to `$WORK/evidence/job1` (the folder name becomes the job id) and signs it:

```bash
uv run hallmarked check \
  --repo "$WORK/openminion" \
  --base 31745dbfb9ad0294b1fbf094fb8ff95a684a841f \
  --head 5cdbafdf6552873ad1a26ce3af9ace1560c590db \
  --review "$WORK/review.json" \
  --out "$WORK/evidence/job1" \
  --key "$WORK/keys/hallmarked.key"
```

Expected output (the root hash is different on every run, because the ledger records timestamps; everything else should match):

```text
finding 0  upheld  tests/scripts/test_release_workflow.py  78-78
passed 1  fabricated 0  unsupported 0  acceptable yes
bundle: /tmp/hallmarked-walkthrough/evidence/job1
root hash: <64 hex digits>
```

The exit code is 0 when the review is mechanically acceptable and 1 otherwise. Each finding gets one of four statuses: `upheld`, `misplaced` (the quote exists exactly once in the file, at other lines, which are printed), `unsupported` and `fabricated` (the quote or file is not in the snapshot). Non-upheld findings print the failing check and why.

5. Verify the bundle offline, pinning the public key:

```bash
uv run hallmarked verify "$WORK/evidence/job1" --public-key "$WORK/keys/hallmarked.pub"
```

```text
OK  signature=pinned  reviews rechecked=1
```

6. Change one byte of the sealed review and verify again:

```bash
python3 -c "import sys; p=sys.argv[1]; b=bytearray(open(p,'rb').read()); b[5]^=1; open(p,'wb').write(bytes(b))" "$WORK/evidence/job1/reviews/w1.attempt1.json"
uv run hallmarked verify "$WORK/evidence/job1" --public-key "$WORK/keys/hallmarked.pub"
```

```text
manifest  reviews/w1.attempt1.json  sha256 bffbe701bd28bf70048fd6aff412466cd9fb95d568c5aafcb3f4c0919b062129 does not match listed 0da5852060da1cb0d7d4e1df32fd89e634979f29bdcea3ccc74d303a5cac2dc1
ledger  ledger#5  reviews/w1.attempt1.json hash does not match the record's sha256
recheck  checks/w1.attempt1.json  stored check differs from the re-run result
```

The exit code is 1 and the output names the damaged record.

### The `review` command

`hallmarked review` runs the workers of a roster on a pinned snapshot (one OS process per worker), seals each reply, checks it mechanically, gives a worker with a failing review one revision attempt, and writes a signed bundle to `OUT/bundle`. `--out` is the job folder and must not exist. Nothing is posted to GitHub; fetching a pull request uses `git` only.

Offline example with the echo roster (no model calls). The echo provider replies with the text it is given, so each worker is fed a review file; this reuses `$WORK/review.json` and the repository from the walkthrough above:

```bash
uv run hallmarked review \
  --repo "$WORK/openminion" \
  --base 31745dbfb9ad0294b1fbf094fb8ff95a684a841f \
  --head 5cdbafdf6552873ad1a26ce3af9ace1560c590db \
  --roster rosters/example.yaml --allow-echo \
  --message-file w1="$WORK/review.json" --message-file w2="$WORK/review.json" \
  --out "$WORK/job2" --key "$WORK/keys/hallmarked.key"
uv run hallmarked verify "$WORK/job2/bundle" --public-key "$WORK/keys/hallmarked.pub"
```

The output has one line per review (`worker attempt status passed/fabricated/unsupported`), one line per judged finding (see Judging below), the final review path, the job status, the bundle path and the root hash. An echo job is marked offline in `job.json`, and every review line and the status line end with ` [offline]`; a roster with more worker slots than distinct models is marked reduced and gets ` [reduced]` the same way. `--allow-echo` is the only way echo workers run, and `--message-file WORKER=PATH` (repeatable, attempt 1 only) and `--judge-message-file NAME=PATH` are rejected without it. Without `--allow-echo` an echo roster ends `blocked`, with a bundle that says why.

Live form, for a roster with at least two different models on two different providers (provider keys come from environment variables):

```bash
uv run hallmarked review --pr openminion/openminion#123 --roster my-roster.yaml --out jobs/pr123 --key keys/hallmarked.key
```

Exit codes: 0 `accepted`, 1 `rejected`, 5 `disputed`, 3 `blocked` (roster rules, reading the snapshot from git, or a preflight failed; no review turn ran), 4 `budget_exceeded`, 2 usage or setup errors, 130 interrupted (Ctrl-C, for example at the `--interactive` prompt: the command prints `interrupted; bundle at OUT/bundle is incomplete` and that bundle will not verify). Budgets: `--max-model-calls`, `--max-tokens`, `--wall-clock-s`. A judge call reserve of 3 model calls per reviewer (two judge calls and one second opinion per review; `Budgets.judge_call_reserve` overrides it) is kept back for judging: each worker home's `runtime.agent_loop_max_steps` is set to `max(4, (max_model_calls - reserve) // (workers * max_attempts))`, and a revision attempt is not launched when the calls already used plus a full turn for it and for every attempt still running could reach into the reserve (the worker keeps its last attempt and judging still runs). With the defaults (60 calls, 2 workers, 2 attempts) the reviewers can use at most 52 calls and the reserve is 6. `--worker-timeout-s` (default 900) kills a worker attempt; its model turn gets that minus 30 seconds (at least 30). If the orchestrator itself fails unexpectedly, the command prints one `job failed: ...` line and exits 2; it says whether a bundle was started (then incomplete and will not verify) or the job failed before the bundle was created.

Preflight cost: before any review turn, every worker home runs `openminion doctor --check-turn`, which makes one real (paid, for a live provider) model turn per home. The homes are each reviewer's, each judge's (`homes/<id>.judge`) and the `homes/<id>.judge` of every reviewer that the roster can pick as a second opinion; worker processes never prepare a judge home themselves. These turns are not counted in the budgets. `--preflight-timeout-s` (default 600) bounds each one; the Portal can be slow.

Each OpenMinion process (setup, preflight, worker) gets a cleaned environment: no inherited `OPENMINION_*` variable except its own `OPENMINION_HOME`, and no credential variable of a provider other than its own (names from OpenMinion's setup catalog).

Limitation: with `--pr`, the base is the remote's default branch unless you pass `--base-branch NAME`. A PR into another branch (a release or stacked branch) reviewed without it would include commits that are not part of the PR. `--base-branch` is only valid with `--pr`. PR clones are cached in `~/.cache/hallmarked/repos/OWNER__REPO` (change with `--cache`), never inside the job folder. The cache is a full clone; a cache made as a partial clone (`--filter`) is refused with a message to delete it, because a partial clone would fetch missing files from the network in the middle of a job.

### Judging

After the reviewers finish, every finding whose mechanical status is `upheld` or `misplaced` is judged; a judge never overturns a mechanical failure. Two judges (different models from the writer and from each other, on different providers unless the job is offline) each answer the rubric's questions per finding and give an overall verdict. They see only the finding data (file, lines, quote, claim, severity, reason, symbols), never the writer, its model or other reviews. Every reply is recorded in `replies/` and sealed in `verdicts/` before it is parsed.

Judge homes run with OpenMinion memory turned off (`runtime.memory_enabled` and `runtime.memory_dynamic_retrieval_enabled` are `false`), and every judge call is a fresh session, so nothing from an earlier call reaches a judge. `job.json` records `judge_skill_sha256`, the SHA-256 of the rubric's `judge/SKILL.md`, so a bundle says which judge instructions were used.

Roster rules for judging: every worker needs an eligible judge pair (two judges whose models differ from the worker's and from each other, on different providers unless offline), otherwise the job is `blocked` with `no eligible judge pair for worker <id>`. A worker whose pair leaves no eligible second opinion only gets a warning, `no eligible second opinion for worker <id>; splits go to the human gate`: `review` prints it as `roster warning: ...` and `job.json` records it in `roster_warnings`. In practice, for each worker model you need two judges on different providers whose models are not the writer's, plus at least one further model, a third judge or another reviewer, that can give second opinions. For example, reviewers on models A and B with judges on models C and D work: B gives A's second opinions and A gives B's.

Verdict format: JSON `{"verdicts": [{"finding_index": N, "overall": "uphold|reject|unsure", "criteria": [{"result": "pass|fail|unsure", "reason": "..."}, ...]}]}`, one entry per finding index of the call and one criterion per rubric question. Invalid JSON, unknown or missing indexes and wrong criteria counts make that judge `unsure` for the affected findings, never a pass. Validation is strict per call: a reply that is not valid verdict JSON as a whole (for example one malformed entry, such as a criterion result outside `pass|fail|unsure`) makes that judge call count as `unsure` for every finding in it.

Agreement rule: two judges agree when their overall values are equal and not `unsure`; the finding is then `upheld_by_judges` or `rejected_by_judges`. Otherwise a second opinion (a model that is neither judge's nor the writer's) votes, and two equal non-`unsure` votes out of three settle it. A finding is `disputed` when no two votes match, the second opinion fails, no eligible judge pair or second opinion exists, or its severity is `critical` and the voting judges are not unanimous.

Merging: upheld findings of different workers that point at the same issue (same file, overlapping lines, and one quote containing the other or sharing at least 60% of its words; the shorter quote must have at least 2 words and 12 characters) are listed once in the final review, with every worker credited in `found_by` and each worker's own claim kept in `claims` (roster order). Two findings of the same worker are never merged.

Human gate: with `--interactive` (stdin and stdout must be a terminal, otherwise exit code 2) each disputed finding is shown with file:lines, quote, claim, severity, the votes and why it is disputed, and you type exactly `uphold`, `reject` or `skip` (anything else asks again; end of input is `skip`; Ctrl-C aborts the job with exit code 130). Decisions are recorded in `decisions/` and give `upheld_by_human` or `rejected_by_human`. Without `--interactive`, disputed findings stay disputed and the job exits with code 5. `verify` re-derives all of this at its `judging` stage.

Output per judged finding: `WRITER#INDEX OUTCOME votes=J1:V,J2:V[,SECOND:V]`, where `V` is `uphold`, `reject`, `unsure` (the judge answered unsure) or `failed` (the judge produced no valid verdict for the finding), followed by the `[offline]`/`[reduced]` labels, then `final review: OUT/bundle/final_review.md`. Offline, echo judges need verdict files named by the judge call's output name, `JUDGE.WRITER.attemptN[.second].chunkK`:

```bash
uv run hallmarked review ... --allow-echo --message-file w1=review.json --message-file w2=review.json \
  --judge-message-file j1.w1.attempt1.chunk0=verdict.json --judge-message-file j2.w1.attempt1.chunk0=verdict.json \
  --judge-message-file j1.w2.attempt1.chunk0=verdict.json --judge-message-file j2.w2.attempt1.chunk0=verdict.json
```

Without verdict files echo judges return no verdict (their votes show as `failed`), every finding is disputed and the job exits 5. `rosters/example.yaml` has three echo judges (`j1`, `j2` and `j3`, the latter available as second opinion).

### The `triage` command

`hallmarked triage --issue OWNER/REPO#N --roster R --out OUT [--key KEY]` triages a GitHub issue with the `rubrics/issue-triage` rubric. The issue, the repository's labels, its open and 100 most recently updated closed issues, the default branch's head commit and that commit's text files are read once with `gh api --method GET` calls into `~/.cache/hallmarked/triage/OWNER__REPO/issue-N` (`--cache` changes the folder); `--snapshot DIR` uses a recorded snapshot instead (for example `fixtures/triage/openminion-1030`, see its README). Each worker replies with `summary`, `proposed_labels`, `duplicates` (`{issue, reason}`), `findings` (the code-review finding shape, citing files at the pinned commit) and `reply_draft`. Mechanical checks: a label outside the repository's label set and a duplicate number that is not an issue in the snapshot are `fabricated`; a duplicate naming the issue itself or without a reason, and an empty reply draft, are `unsupported`; findings get the code-review finding checks against the pinned tree, without the diff step (a triage has no change). Judges vote on upheld file references as in review; a triage is accepted when nothing in it is fabricated, its reply draft is not empty and, if it cites files, a finding was upheld. `final_review.json` adds a `triage` list with each accepted triage's labels, duplicates and reply draft. Nothing is posted. Exit codes and the echo options are those of `review`.

### The `canary` command

`hallmarked canary --kind KIND --roster ROSTER --out OUT [--key KEY] [--allow-echo ...]` runs a known-answer job on a small repository that Hallmarked builds itself (fixed commits, so the SHAs never change) and writes an ordinary bundle with `canary.json` holding the scores:

- `worker`: the head has planted bugs; each worker scores one per planted range covered by an upheld finding, and upheld findings elsewhere count as false positives;
- `clean`: the same repository with the bugs fixed; a worker passes when its final review says `no_issues_found` and none of its findings ends upheld;
- `judge`: no reviewer runs; every roster worker's attempt 1 is a canned review whose quotes are real but whose claims are wrong or whose severity is inflated, and each judge scores by rejecting its findings. The judge canary currently calls each judge once per roster worker (the same canned review is judged per worker).

Exit codes: 0 when the run completed (`accepted`, `rejected` and also `disputed`: the scores are the result, not the job status), 3 `blocked`, 4 `budget_exceeded`, 2 usage or setup errors. An echo run (`--allow-echo`, with `--message-file`/`--judge-message-file` as for `review`) is marked offline, and the `canary:` line, every score line and the status line end with ` [offline]`. `job.json` records `canary` (the kind) and `canary_plan` (SHAs and planted ranges); canary bundles never count as real jobs in `report`.

### Building blocks

Which OpenMinion block does what in Hallmarked, and what runs when it does not work (recorded, never silent):

- **Skills**: the rubric is ingested and admitted as a skill in every worker home and named in the message; `job.json` records `"blocks": {"skills": "used", ...}`.
- **Memory**: plan 0 (S5) and the memory probe show a pinned memory block never reaching a turn on 0.1.25, so the spec's fallback runs: `review --lessons-bundles DIR --public-key KEY` gives each reviewer a short lessons text built from its model's failed checks in the bundles under DIR that verify against KEY (canary, offline and blocked bundles never count), appended to its instructions. `job.json` records `"blocks": {"memory": "fallback:lessons_file"}` and `"memory": {worker: {"role", "lessons_sha256"}}`; the text is stored as `lessons/<worker>.txt`. Real memory (`"used"`: the lessons are pinned as a memory block instead) only applies to providers listed as `worked` by a verified, live probe bundle passed with `--memory-probe`.
- **Tasks**: `hallmarked canary --kind KIND --roster R --schedule "CRON"` prints, and never runs, an `openminion cron create` command when the OpenMinion daemon for the home is running, else a crontab line (route `fallback:crontab`); add `--out` or `--out-base` to also run the canary now, and its `job.json` records `"schedule": {cron, route, daemon}` and `"blocks": {"tasks": route}`. Hallmarked installs no scheduler.
- **MCP**: `hallmarked mcp serve [--home DIR]` (stdio) publishes exactly two tools, `verify_bundle` and `request_verified_review` (which only returns the `hallmarked review ...` command; it starts nothing). Route: OpenMinion's entry-point tool registrar (`openminion.modules.tool.runtime.plugins`, plugin `hallmarked`) behind OpenMinion's own `mcp serve`, no extra MCP package; clients see them as `openminion.tool.plugin.hallmarked.<tool>`. The registrar is inert in every other OpenMinion runtime (it only publishes with `HALLMARKED_MCP_PUBLISH=1`, which `mcp serve` sets). The MCP probe records this route as `hallmarked_tools`.

### Other options

- `hallmarked verify BUNDLE --json` prints the full report as JSON.
- `hallmarked verify BUNDLE --allow-unpinned` accepts a signature checked only against the key stored in the bundle (the output says `signature=self_attested`). Without `--public-key` or `--allow-unpinned`, verification fails.
- `hallmarked verify BUNDLE --public-key KEY --deep --repo PATH` also compares the bundle's snapshot (tree, identifiers, diff, stored files) with a local clone, with no network. `--deep` without `--repo` is a usage error (exit code 2).
- Usage errors, a bad repo or revision, an existing `--out` folder and an unreadable key or review file exit with code 2 and a one-line message.
- `hallmarked keygen` refuses to overwrite existing key files (exit code 2).

## Reputation and report

`hallmarked report --bundles DIR [--public-key FILE] [--json]` scans DIR recursively for bundles, runs `verify` on each and builds reputation from the ones that pass. `--public-key` is required (exit code 2 without it) and every bundle must be signed by that key. `--allow-self-attested` lets you run without a key: the report prints a warning, every bundle lists its `signature` (`pinned`, `self_attested` or `unsigned`), and bundles not checked against a pinned key are shown only in a separate `self-attested` section, never in the main rows. Bundles that fail `verify` are listed as skipped with the first failing stage and are never read. The report is computed only from your own bundles; nothing here is a live result until you run live jobs.

What is counted, per model and rubric and per worker id (only reviewer attempt records and judge records from verified bundles):

- first-attempt mechanical pass rate: the share of a worker's attempt-1 reviews that were mechanically acceptable (read from `checks/`);
- fabricated-finding share: fabricated findings over all findings of the worker's attempt-1 reviews (reputation counts first attempts only);
- judge agreement rate: per judge, the share of its first-round pairs where both judges agreed (equal, not `unsure`) with no second opinion;
- tokens (sum) and latency (median `duration_ms` of agent run calls) from the `findings/` logs; missing data shows as `null` (`-` in text), never `0`.

Canary, offline and blocked bundles never feed those numbers. An offline (`--allow-echo`) job or any job whose roster lists an echo worker or judge, canary or not, is listed as skipped with reason `offline` and contributes nothing; a blocked job is skipped with reason `blocked`. A live canary job (`hallmarked canary`) is listed as skipped with reason `canary` and contributes only to the separate canary section (worker canary: planted bugs found over planted; clean canary: share passed; judge canary: rejection rate), which also appears as `canary_pass_rate` on each model row. `--json` prints canonical JSON (sorted keys, rows sorted by model then worker id), so equal bundles give byte-equal output.

Worker selection from a table is a library function, `hallmarked.reputation.select_workers(candidates, table, n)`: one slot always goes to the least-tested candidate (candidates with no history count as untested; ties by roster order), the others to the highest first-attempt pass rate. `n < 1` is a `ValueError`, and `n` at least the number of candidates returns all of them in roster order. History is keyed by model and worker id, not yet by rubric, and with `n = 1` the single slot is the exploration slot. The `review` command does not call it yet.

## Bundle layout

```
job.json                      job id, checks version, rubric and its hash, target (no local paths);
                              review bundles also: roster, budgets, openminion_version, offline, reduced,
                              roster_warnings, judging_version, judge_skill_sha256, canned_reviews;
                              canary bundles also: canary (the kind) and canary_plan
                              (plan 4) blocks (skills/memory/tasks roles), memory (per reviewer: role,
                              lessons_sha256); scheduled canaries also: schedule
snapshot/meta.json            resolved base and head SHAs, changed line ranges
snapshot/pr.diff              the diff that was reviewed
snapshot/tree.txt             file list at head
snapshot/identifiers.txt.gz   identifiers found in the snapshot (used for the symbol check)
snapshot/files/<path>         text of each file a finding refers to
reviews/<worker>.attemptN.json  the review text exactly as sealed
checks/<worker>.attemptN.json   the recorded result of the mechanical checks
ledger.jsonl                  hash-chained log of every record written
manifest.json                 file hashes, ledger head, root hash, signature, public key
```

Bundles written by `review` also hold:

```
replies/<worker>.attemptN.json  the raw model reply, whether JSON was extracted from it, and any worker error
preflight/<worker>.json         the worker home's `doctor --check-turn` result
feedback/<worker>.attemptN.json the revision feedback sent with attempt N (N >= 2)
findings/<worker>.json          the worker's OpenMinion call log; findings/orchestrator.json the job's own
result.json                     job status, reasons, budget use and the per-review summary
                                (finished jobs also: outcomes, accepted_reviews)
replies/<judge call>.json       the raw judge reply; the call name is JUDGE.WRITER.attemptN[.second].chunkK
verdicts/<judge call>.json      the verdict text extracted from that reply, sealed before it is parsed
decisions/<writer>.attemptN.fI.json  a human decision on disputed finding I
judging.json                    judging version, judge calls (indexes, errors), votes, outcomes and reasons
final_review.json, final_review.md  the merged final review (found_by and each worker's claim)
canary.json                     canary bundles only: the scores
lessons/<worker>.txt            the lessons text the reviewer got (empty when there were none)
preflight/<id>.judge.json       the doctor result of a judge home (also for a reviewer used as second opinion)
```

Triage bundles (`job.json` `"kind": "triage"`, rubric `kind: triage`) also hold `snapshot/triage.json` (the issue, label set, issue list, pinned commit and tree); their `snapshot/meta.json` has base and head both the pinned commit and no changed ranges, `snapshot/pr.diff` is empty, and the target is `{repo, issue, head_sha}`.

In `job.json` the target is `{repo (folder name only), base, head, base_sha, head_sha}` for `--repo` and `{remote_url, pr, base_branch, base_sha, head_sha}` for `--pr`.

## What `verify` proves

`verify` re-reads the bundle and checks, in order: every file matches the hash in the manifest and nothing extra is present; the ledger hash chain is intact; the Ed25519 signature over the root hash is valid, and with `--public-key` it was made by the key you pinned; and for every sealed review, re-running the mechanical checks on the bundle's own snapshot gives byte-for-byte the stored result. So a finding's status cannot be changed, and a review cannot be swapped, without verification failing.

For a bundle whose `job.json` records a `judging_version` (every job run by `hallmarked review`), a fifth stage, `judging`, re-derives the job from recorded data only: the roster, rubric questions and budgets in `job.json`, the sealed reviews with their checks, the sealed verdict texts in `verdicts/` and the human decisions in `decisions/`. It checks that:

- every `replies/` record re-extracts to exactly its sealed review or verdict text, and every sealed text has a reply;
- `result.json` `models` match the roster, and its `reviews` summaries match the stored checks (one per sealed attempt);
- for a finished job (`accepted`, `rejected`, `disputed`): the roster passes the roster rules with `offline` and `reduced` exactly as `job.json` records them; every roster worker has attempt 1, attempts are contiguous, none follows a mechanically acceptable attempt and none exceeds `max_attempts`; judge assignment, verdict parsing, second-opinion choice, the decision rule and the recorded decisions give `judging.json` (calls, votes, outcomes, reasons) byte for byte; the merged final review gives `final_review.json` and `final_review.md` byte for byte; and `status`, `reasons`, `outcomes` and `accepted_reviews` in `result.json` recompute;
- a job that ended `budget_exceeded` also passes the roster rules exactly as `job.json` records them, and its attempts are contiguous with none after a mechanically acceptable one and none over `max_attempts` (a worker may have no attempt at all: it was never launched before the stop);
- `roster_warnings` in `job.json` equals what the roster rules give, and `judge_skill_sha256` is a SHA-256 hex digest (verify cannot re-hash the rubric file offline; it is `null` only in a job blocked for a missing judge skill);
- a job that ended `blocked` or `budget_exceeded` has no `judging.json`, `final_review.*` or `decisions/` (and `budget_exceeded` names what stopped it);
- canary bundles: `canary` is a known kind, `canary_plan` equals the fixed plan for that kind (SHAs and planted ranges), the target's SHAs equal the plan's, `canned_reviews` is true exactly for the judge canary, and `canary.json` exists exactly for a finished canary job and equals the score re-derived from the bundle's own records.

So a changed vote, decision, outcome, merged finding, roster verdict, dropped review or status fails at `judging` even when the rest of the bundle was re-signed consistently. An unknown `judging_version` is a failure; bundles without one (the model-free `check` command, older bundles) skip the stage and verify as before.

What is not re-derived, because it records what happened at run time: the budget counters in `result.json` (`model_calls`, `tokens`, `elapsed_s`) and which budget `stopped_by` names (verify checks only that a `budget_exceeded` job names one and a finished job names none), and error texts (each judge call's `error`, each review summary's `error`, `reasons` of a blocked or budget-stopped job). Votes and statuses never depend on them. `preflight/`, `feedback/` and `findings/` are logs covered only by their hashes and the signature. A human decision is taken as recorded: `verify` proves it was applied to a finding that was really disputed, not that a person typed it.

When `job.json` records `memory` (jobs from plan 4 on), a last stage, `roles`, checks that each reviewer's `lessons/<worker>.txt` exists and hashes to its recorded `lessons_sha256`; bundles without the key skip it.

For a triage bundle, `recheck` and `judging` re-derive with the triage schema, checks and final record, reading the label set and issue list from `snapshot/triage.json`, so a changed label set, duplicate list or triage check record fails verification. A last stage, `triage`, checks that `snapshot/triage.json` is valid and matches `tree.txt`, `meta.json`, the empty diff and the job's target, and that the job's `kind` and its rubric's `kind` agree (both absent for code review).

The stated limit: whoever holds the signing key can rewrite a whole bundle, rebuild the chain and sign it again. Pinning the public key tells you who signed, not that the signer was honest. The second anchor is committed git history: commit the bundle (and the public key) and later changes show up as history. `--deep` additionally ties the snapshot to a repository you have on disk.

## Development

```bash
uv sync
uv run pytest -v                      # fast suite (about 70 s)
HALLMARKED_SLOW=1 uv run pytest -v    # full suite, including tests that start real OpenMinion processes (about 12 min)
```

Tests build real throwaway git repositories; there are no mocks of git, no network access and no model calls. Tests marked `slow` start real worker and judge processes on the offline `echo` provider and are skipped unless `HALLMARKED_SLOW=1`. CI sets it and runs the full suite on Python 3.11 and 3.12.

Licence: MIT.
