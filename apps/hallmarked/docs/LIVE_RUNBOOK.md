# Live runbook

The order of the live phase, for a person at a terminal. **Nothing in this file has been run live yet.**
Every flag below was checked against `uv run hallmarked <command> --help` and the code on the date of
writing; the flags work offline, but the live behaviour of each step is exactly what this phase is meant
to find out. Commands run from the repository folder (`hallmarked/`) because the default rubric paths
are relative (`rubrics/code-review`, `rubrics/issue-triage`).

Rules for the whole phase:

- **Never commit keys.** The signing private key (`keys/*.key`) is ignored by `.gitignore`; provider and
  GitHub keys live only in your shell environment. Commit the public key (`keys/hallmarked.pub`).
- Commit **bundles**, not job folders. A job folder (`--out`) holds `bundle/` plus `homes/` (OpenMinion
  homes and logs). Copy only `OUT/bundle` into `evidence/<name>` and check it with `verify` first.
- Every live command makes paid model calls (and `review`, `triage`, `canary` and `probe` first run
  `openminion doctor --check-turn`, one paid turn per home, not counted in `--max-model-calls`). Set a
  spending cap at the provider before you start; Hallmarked's own limits are only `--max-model-calls`,
  `--max-tokens` and `--wall-clock-s`.
- Do not hand this file to an agent to run. `hallmarked post` in particular is run by the person.

## 0. Setup

```bash
uv sync
uv run hallmarked keygen --out keys          # keys/hallmarked.key (private, ignored) and keys/hallmarked.pub
```

Provider keys come from environment variables, one variable per provider. Hallmarked takes the variable
name for each provider id from OpenMinion's setup catalog when it can import it, and otherwise from the
fallback table in `src/hallmarked/worker.py:51`. On this checkout (OpenMinion 0.1.25) the catalog gives:

| provider id | variable |
|---|---|
| `anthropic` | `ANTHROPIC_API_KEY` |
| `openai` | `OPENAI_API_KEY` |
| `openrouter` | `OPENROUTER_API_KEY` |
| `cerebras` | `CEREBRAS_API_KEY` |
| `groq` | `GROQ_API_KEY` |
| `gemini` | `GEMINI_API_KEY` |
| `deepseek` | `DEEPSEEK_API_KEY` |
| `mistral` | `MISTRAL_API_KEY` |
| `together` | `TOGETHER_API_KEY` |
| `xai` | `XAI_API_KEY` |
| `kimi` | `MOONSHOT_API_KEY` |
| `minimax` | `MINIMAX_API_KEY` |
| `zai`, `zai-coding` | `ZAI_API_KEY` |
| `qwen-dashscope` | `DASHSCOPE_API_KEY` |
| `cortensor-portal`, `cortensor-router` | `CORTENSOR_API_KEY` |
| `custom-openai-compatible` | `OPENAI_COMPATIBLE_API_KEY` |
| `custom-anthropic-compatible` | `ANTHROPIC_COMPATIBLE_API_KEY` |

Set only the variables for the providers in your roster (each worker process is started without the
other providers' variables), for example `export ANTHROPIC_API_KEY=...` typed into your own shell, not
into a file in this repository. Unknown: which model ids each provider accepts today; take them from the
provider, Hallmarked does not list them. Unknown: whether the Cortensor Portal needs anything besides
`CORTENSOR_API_KEY` (plan 0 never ran it, `spikes/RESULTS.md` S2).

Write a live roster (the file holds no secrets, so it may be committed). Replace every `<...>`: a roster
needs at least two workers on two different models and providers, and two judges per worker whose models
differ from the worker's and from each other on different providers, plus a further model that can give
second opinions (README, "Judging"; `j3` below, a model that is none of the pair's or the worker's):

```bash
cat > rosters/live.yaml <<'YAML'
workers:
  - {id: w1, provider: <provider-id-A>, model: <model-id-A>}
  - {id: w2, provider: <provider-id-B>, model: <model-id-B>}
judges:
  - {id: j1, provider: <provider-id-C>, model: <model-id-C>}
  - {id: j2, provider: <provider-id-D>, model: <model-id-D>}
  - {id: j3, provider: <provider-id-E>, model: <model-id-E>}
YAML
```

Commit: `rosters/live.yaml`, `keys/hallmarked.pub`.

## 0.5 Commit an offline probe bundle first (before any live spend)

Done on 2026-12-09: `evidence/probe-offline` is committed and signed by `keys/hallmarked.pub`, and the
README's offline column cites it. Repeat only to refresh it (same pinned key, never a throwaway).
The roster needs `--allow-echo`, so this makes no model call:

```bash
uv run hallmarked probe --roster rosters/example.yaml --allow-echo --out jobs/probe-offline --key keys/hallmarked.key
mkdir -p evidence
cp -r jobs/probe-offline/bundle evidence/probe-offline
uv run hallmarked verify evidence/probe-offline --public-key keys/hallmarked.pub
```

Commit `evidence/probe-offline`, then cite that path in the README's per-block table.

## 1. Probe each block

Start with one cheap block to see that keys and models work, then run all of them:

```bash
uv run hallmarked probe --roster rosters/live.yaml --out jobs/probe-smoke --key keys/hallmarked.key --only execution,diagnostics
uv run hallmarked probe --roster rosters/live.yaml --out jobs/probe-live --key keys/hallmarked.key
```

Block names for `--only`: `execution`, `structured_output`, `tools`, `permissions`, `sessions`, `skills`,
`memory`, `tasks`, `mcp`, `delegation`, `daemon`, `diagnostics`. The first roster entry of each provider
(workers, then judges) sets the model for that provider's probes. Exit 0 means the bundle was written;
probe failures are results, not errors. `--timeout-s` (default 120) kills a hung probe.

```bash
mkdir -p evidence
cp -r jobs/probe-live/bundle evidence/probe-live
uv run hallmarked verify evidence/probe-live --public-key keys/hallmarked.pub
```

Commit: `evidence/probe-live` (the smoke run is optional). A roster that includes `echo` needs
`--allow-echo`; those results are labelled offline and fill no live cell.

## 2. A real review of a pull request

```bash
uv run hallmarked review --pr OWNER/REPO#N --roster rosters/live.yaml --out jobs/review-pr<N> --key keys/hallmarked.key
```

`--pr` fetches with `git` only (public repositories). Add `--base-branch NAME` if the PR targets a
branch other than the remote's default. Optional limits: `--max-model-calls`, `--max-tokens`,
`--wall-clock-s`, `--worker-timeout-s`, `--preflight-timeout-s`; `--interactive` settles disputed
findings at the terminal. Exit codes: 0 accepted, 1 rejected, 5 disputed, 3 blocked, 4 budget exceeded,
2 usage or setup error, 130 interrupted. Keep the bundle whatever the status; a blocked or rejected job
is also a result.

```bash
cp -r jobs/review-pr<N>/bundle evidence/review-pr<N>
uv run hallmarked verify evidence/review-pr<N> --public-key keys/hallmarked.pub
```

Commit: `evidence/review-pr<N>`.

Optional second pass with the building-block fallbacks switched on (lessons from earlier verified,
non-canary, non-offline bundles; the memory probe decides which providers may use a real memory block):

```bash
uv run hallmarked review --pr OWNER/REPO#N --roster rosters/live.yaml --out jobs/review-pr<N>-lessons --key keys/hallmarked.key \
  --lessons-bundles evidence --public-key keys/hallmarked.pub --memory-probe evidence/probe-live
```

## 3. Optional: triage an issue

Needs the GitHub CLI `gh`, already authenticated by you; Hallmarked only issues `gh api --method GET`
calls. Nothing is posted.

```bash
uv run hallmarked triage --issue OWNER/REPO#N --roster rosters/live.yaml --out jobs/triage-<N> --key keys/hallmarked.key
cp -r jobs/triage-<N>/bundle evidence/triage-<N>
uv run hallmarked verify evidence/triage-<N> --public-key keys/hallmarked.pub
```

Commit: `evidence/triage-<N>`.

## 4. The three canaries

```bash
for kind in worker clean judge; do
  uv run hallmarked canary --kind $kind --roster rosters/live.yaml --out jobs/canary-$kind --key keys/hallmarked.key
  cp -r jobs/canary-$kind/bundle evidence/canary-$kind
  uv run hallmarked verify evidence/canary-$kind --public-key keys/hallmarked.pub
done
```

Exit 0 means the run completed (the scores are the result), 3 blocked, 4 budget exceeded, 2 usage or
setup error. Canary bundles never count as real jobs in `report`; `notes` lists them separately.

To see the schedule line for repeating a canary (printed only; nothing is installed or started):

```bash
uv run hallmarked canary --kind worker --roster rosters/live.yaml --schedule "0 6 * * 1"
```

Without a running OpenMinion daemon for the home (`--openminion-home`, default `OPENMINION_HOME`) it
prints a crontab line (route `fallback:crontab`), otherwise an `openminion cron create` command. The
printed line runs `canary --out-base <repo>/canary-runs` and appends to `canary-runs/canary-cron.log`
(checked offline with the echo roster); bundles it produces are under `canary-runs/`, and you copy
`bundle/` from a run folder into `evidence/` as above. Adding
`--out-base DIR` (or `--out`) to `--schedule` also runs the canary now. You paste the line yourself.

Commit: `evidence/canary-worker`, `evidence/canary-clean`, `evidence/canary-judge`.

## 5. Reputation report

```bash
uv run hallmarked report --bundles evidence --public-key keys/hallmarked.pub
```

Add `--json` for canonical JSON (redirect with `>` if you want a file). Bundles that fail `verify` are
listed as skipped and never read. Probe and post bundles in the same folder are
listed under `skipped bundles` as `probe bundle, not a review job` and `post record, not a review job`;
they feed no row. Commit the report file only if you saved one.

## 6. Notes

`hallmarked notes` writes the generated tables from verified bundles only; the recommendations are
written by a person, each citing a table row as `[row:ID]`. Edit `docs/WHAT_WE_LEARNED.recommendations.md`
yourself first (without recommendations the notes still generate, with no recommendation text).

```bash
uv run hallmarked notes --bundles evidence --public-key keys/hallmarked.pub --out docs
```

Exit 1 with nothing written means a recommendation cites a missing row or no row. Output:
`docs/BUILDING_BLOCKS_TESTED.md` and `docs/WHAT_WE_LEARNED.md`. Commit both. Update the README status
table and `docs/LIVE_RUNS.md` only from what these bundles show.

## 7. Optional: post a review to a PR (you, at a terminal, never an agent)

Posting is not needed for the evidence. It is allowed only on a fork or PR that you name, for an
accepted, verified, non-offline, non-canary code-review bundle, and only after you type `yes`. It also
needs a GitHub token that OpenMinion's `github.post_pr_review` can read; OpenMinion's default variable
is `GITHUB_TOKEN` (`openminion-src/src/openminion/tools/github/constants.py:5`), which Hallmarked
has not verified for the post path. `post` refuses to run if an OpenMinion confirmation-override variable is set.

`post` builds its OpenMinion Agent from your default OpenMinion config, so that config needs a
configured provider; sending the review costs one paid model turn. Without one it fails safely with
"NOT posted" and nothing reaches GitHub.

```bash
uv run hallmarked post evidence/review-pr<N> --post-repo OWNER/REPO --pr <N> \
  --public-key keys/hallmarked.pub --key keys/hallmarked.key
```

It prints the exact comment, then asks for a typed `yes` (exit 2 and nothing sent without a terminal, on
a repo or PR other than the ones named, or on any other refusal). The record goes to `posts/<job>/`
(`--posts-dir` changes it); commit that folder.

## 8. Optional: serve the tools over MCP

```bash
uv run hallmarked mcp serve [--home DIR]
```

A stdio server for an MCP client (it waits for the client); it publishes `verify_bundle` and
`request_verified_review` as `openminion.tool.plugin.hallmarked.<tool>`. The `mcp` probe in step 1 is the
check that this route works; nothing to commit.
