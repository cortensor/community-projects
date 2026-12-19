# Cortensor Bounty & PR Triage Agent

[DoraHacks Build 55015](https://dorahacks.io/build/55015) · [Watch the 2m 04s demo with English captions](https://youtu.be/QD_oBjQeXTE) · [Community submission #229](https://github.com/cortensor/community-projects/pull/229) · [Run the offline checks](#setup--run) · [Read the SDK findings](WHAT_WE_LEARNED.md)

A local-first, inspectable AI agent built with **OpenMinion 0.1 Python SDK** (`openminion==0.1.27`) for [Cortensor Hackathon #5 on DoraHacks](https://dorahacks.io/hackathon/2418/detail).

It inspects public GitHub issues/bounties, evaluates competition level (e.g. comment count), and outputs a structured `TriageReport` JSON verdict (`GO` / `SKIP` / `NEEDS_INFO`) so builders can focus on high-ROI tasks.

[Standalone repository](https://github.com/QZIRAN/cortensor-bounty-triage-agent) · [CI](https://github.com/QZIRAN/cortensor-bounty-triage-agent/actions)

In this community checkout, run all commands from `apps/cortensor-bounty-triage-agent/`.

## Quick evidence check

From the project directory, use a Python 3.12 virtual environment. Installation needs package access. The check itself runs offline with no API key.

```bash
python -m pip install -r requirements.txt
python verify.py
```

Two offline controls separate the model's decision from the application's rules. For **#1236**, hold the newer snapshot at two comments and zero signals. The rule gives GO without an assignee and NEEDS_INFO with one. For **#418**, keep the recorded GO and compare the action before and after adding the timeline. Open PR #609 changes Investigate to Coordinate. Neither comparison calls a model or adds a recorded run.

Prefer the dashboard? Run `python web.py`, open [the local page](http://127.0.0.1:8765) and select **Verify recorded runs and SDK findings** under **Offline checks**. The summary shows the replay count and any platform skip. Expand **Inspect command output** to see each decision.

Look for **#1236** changing from GO to NEEDS_INFO after assignment, and **#418** retaining the model's GO while the timeline changes the action to Coordinate. The command validates 22 saved decisions across 15 issues (16 dashboard replays, four suggestion samples and two scope checks), compares both HTML pages with their source records and runs the SDK reproductions. A mismatch exits with a nonzero status and shows the difference. Report #1240 requires Windows with China Standard Time. On other hosts, expect an explicit skip and **19 of 20**. Passing means the recorded behavior was reproduced, including known SDK problems. It does not authenticate model calls or measure accuracy.

## Can the model suggest a useful test?

Run `python verify.py` to see the [earlier](examples/assigned) and [revised](examples/suggestions) replies together in the output. For #1268–#1270 the saved issue fields, SDK version and model name match across prompts. #1262 is an additional case. The host checks the verdict and competition level against local rules. The model’s explanation can still be wrong.

**Try #1269.** The model suggested comparing omitted and empty expected checks. Both return `pending` on a completed Actions check with no legacy statuses. Naming the passing check explicitly returns `success`. Run `python repro_pr_review.py` and find #1269 to repeat this offline. [See all four comparisons and their limitations](STATUS.md#testing-the-model-suggestions).

### When a plausible test misses the scope

Run `python triage_queue.py --history examples/scope` offline. Both decisions match the competition rules. The technical suggestions still need review.

- [#1279](examples/scope/issue-1279.json) asks for an option. The model suggests toggling it without establishing that it exists. For issues labeled `enhancement` routed to Investigate or Coordinate, the queue now asks you to check the installed version first.
- [#1275](examples/scope/issue-1275.json) has a narrower documentation fix than the title suggests. Follow the team comment and inspect PR #1282 before starting work.

These captures retain the original model replies. We refreshed the discussion links against matching issue fields and checked the GitHub timelines separately. The model did not see those links or the PRs.

## Which issue should I investigate first?

Open [the contributor queue](examples/queue.html) locally or use **Contributor queue** in the dashboard. Each card links to GitHub. Expand the evidence for timestamps, model explanations, owners and SDK run IDs. The first three examples in the video remain available below.

- **Ownership changed.** Compare [the first #1236 snapshot](examples/issue-1236.json) with [the refresh](examples/queue/issue-1236.json). A maintainer was assigned after the original GO. The new model decision is NEEDS_INFO.
- **Open but already fixed on dev.** [#875](examples/queue/issue-875.json) has an awaiting-release label. The queue suggests checking the published package, preserving the original model verdict.
- **Zero comments can hide active work.** [#1268](examples/assigned/issue-1268.json), [#1269](examples/assigned/issue-1269.json) and [#1270](examples/assigned/issue-1270.json) stayed open with zero comments and zero claim signals. After assignment, all three moved from GO to NEEDS_INFO. The queue now recommends coordinating with the maintainer. Compare the [earlier captures](examples/queue) with the [refresh](examples/assigned) using the second command below. Run `python repro_pr_review.py` for the underlying SDK checks.

After [setup](#setup--run), try the first two commands offline. The last one uses GitHub and a configured model. Pick a fresh output directory and file for each run.

```bash
python triage_queue.py
python triage_queue.py --history examples/queue examples/assigned --json
python triage_queue.py --repo openminion/openminion --issues 1236 1269 875 --history examples/queue --save captures/today --check-prs --html today.html
```

Keep redirected `--json` summaries outside the `--save` folder. Pass the folder of original issue captures to `--history`. The queue checks that history before contacting GitHub or requesting a model response.

### Who is already working on this?

Run `python triage_queue.py --history examples/workflow` offline, or open the contributor queue and find **#1245**. One comment and zero claim signals can still mean work is in progress. Compare the [assignee's comment](https://github.com/openminion/openminion/issues/1245#issuecomment-7806224857) with [PR #1246](https://github.com/openminion/openminion/pull/1246). On [#1256](https://github.com/openminion/openminion/issues/1256#issuecomment-7809932375), the maintainer invited a specific reporter. [Cortensor installer #73](examples/workflow/issue-73.json) had zero comments and no owner but was already closed.

New captures link to the latest repository team comment (GitHub OWNER, MEMBER or COLLABORATOR), the last comment by a current assignee, the last competition signal and the latest comment when available. A comment serving multiple roles gets one link. Compact exports keep numeric comment IDs and omit excerpts. These links open GitHub and can become stale. Read the discussion before requesting a handoff. Neither assignment nor GitHub association grants permission to open a PR.

For example, on [#1275](https://github.com/openminion/openminion/issues/1275) two assignees replied. The [team comment](https://github.com/openminion/openminion/issues/1275#issuecomment-7834072462) narrowed the work to documentation after testing repository-qualified listing. The [later assignee reply](https://github.com/openminion/openminion/issues/1275#issuecomment-7838518205) confirmed that scope. A model using the original issue title can still suggest testing the broader claim. Check both links before acting.

### Check for work already in progress

**A quiet issue with an open PR.** [markdown-oxide #418](https://github.com/Feel-ix-343/markdown-oxide/issues/418) had no comments and no assignee. The model returned GO. The public timeline showed [PR #609](https://github.com/Feel-ix-343/markdown-oxide/pull/609) referring to the issue, so the final action changed to **Coordinate**. The PR author was unsure whether the implementation matched the request. A contributor should check scope before duplicating the work.

Select **#418 · unassigned · markdown-oxide** in the dashboard and click **Replay snapshot**, or run `python triage_queue.py --history examples/overlap` offline. The [recorded evidence](examples/overlap/issue-418.json) separates the model reply from the later timeline lookup. For fresh runs, the dashboard checks the public timeline by default. Clear the checkbox to skip that extra request.

The optional `--check-prs` flag reads GitHub timeline pages for each verified issue in a live batch. A same-repository mention by an open or merged PR changes **Investigate** to **Coordinate**. The model verdict is preserved. Fresh checks mark open drafts when GitHub supplies that status. A draft may already cover the work, so check with its author before starting. Older captures without a draft flag show only the recorded state. Read the linked PR before deciding whether the work overlaps. External PR mentions are counted separately because a project submission can link an issue without proposing a fix.

The [original seven timeline checks](examples/pr-references.json) are supplemented by three [assignment refreshes](examples/assigned), [four workflow cases](examples/workflow) and the [#418 timeline](examples/overlap/issue-418.json). For #875, the timeline showed [merged PR #1241](https://github.com/openminion/openminion/pull/1241) and two external PRs. For #1236, the only PR mention was external. Each check has its own timestamp. The tool sees public cross-references only and can miss work in progress. It reads up to five pages of 100 events per issue. A rate limit, failed request or incomplete pagination sends that issue to manual review.

The host processes distinct issue numbers sequentially. Each model report must pass replay. The newest timestamp wins per repository and issue. Actions follow a local order of investigation, coordination, release verification and skip. Ties use fewer signals, fewer comments, repository and issue number. These priorities estimate competition and workflow state. They cannot establish eligibility, payout or permission.

For open OpenMinion issues, `status:awaiting-release` takes priority over other labels and points to package verification. A maintainer investigation calls for coordination. For issues still worth pursuing, `status:contributor-in-progress` means someone has claimed the work. Check their ETA. With `status:awaiting-contributor`, read the invitation first. It may name a specific reporter, as in [#1256](https://github.com/openminion/openminion/issues/1256). Both contributor labels prompt coordination even when the assignee list is empty. The saved model verdict stays intact.

A partial run exits with code 2 and saves verified records plus a manual review list. A failed refresh removes that issue's previous recommendation from the current output. Partial directories are rejected as history. Review any local captures before sharing them.

### Resume a batch after a timeout or rate limit

When GitHub returns HTTP 429 or a 403 with quota exhaustion or a retry header, the dashboard and single-issue CLI show the retry delay or UTC reset time when available. The single-issue CLI returns a `GitHubRateLimit` error and exits with code 2. You can still replay saved captures offline. The batch CLI stops making requests. It lists every untouched issue as `Deferred` in `manual-review.txt` and gives the wait time or UTC reset time when available. An ordinary 403 affects only that issue. The queue excludes stale results for deferred issues.

If OpenMinion reports authentication failure, a model quota block or HTTP 502/503/504, the batch defers further inference. During `--resume`, unchanged checkpoints can still be verified against GitHub and receive fresh timeline checks. The single-issue CLI returns an error object and exits with code 2 on a provider failure. No model verdict is recorded for that failure.

A timeline request can fail after a model has already returned a valid answer. With `--check-prs`, the CLI keeps that answer in a local `.pending` file outside the ranked results. After GitHub is available, repeat the issue list with the old directory as `--resume` and a fresh destination.

```bash
python triage_queue.py --repo openminion/openminion --issues 1236 1269 875 --check-prs --resume captures/today --save captures/recovered
```

The CLI validates each saved answer, fetches current GitHub evidence and reuses the answer only if all recorded issue fields still match. It always refreshes the PR timeline. New or changed issues require model access and may incur costs. Invalid saved evidence stays in manual review. The original directory is preserved. If GitHub becomes unavailable during recovery, use the latest partial folder for the next `--resume`. It keeps previously validated answers pending until their issue data and PR timelines can be checked again. Pending answers never enter the queue. Using the same model record with a newer timeline counts as one inference. When combining batches, the queue uses the newest model capture and the latest PR check for that issue taken at or after the capture. This also works when resuming an older run produces the freshest PR evidence. Conflicting checks at the same instant stop the merge.

### Replay an ownership change in the dashboard

Start `python web.py` and open [the local dashboard](http://127.0.0.1:8765). The replay menu includes 14 OpenMinion snapshots, one Cortensor installer snapshot and one markdown-oxide snapshot. Try these steps without a provider key.

1. Select **#1236 · unassigned** and choose **Replay snapshot**. The earlier model returned GO. The amber banner warns that a newer capture exists.
2. Choose **Replay latest saved snapshot**. With an assignee recorded, the model and local rule both return NEEDS_INFO. Compare the owner, model suggestion and SDK run ID. This button reads saved evidence and does not refresh GitHub.
3. Replay **#875** to see why release verification takes priority, then **#418** to see how a PR mention changes the action while the model verdict stays GO.

For the four additional suggestion samples, select **Verify recorded runs and SDK findings** under **Offline checks**, then expand **Inspect command output**. Find `Suggestion #1269` to compare the two answers. The live form also takes the selected issue. Only use **Run Live OpenMinion Triage Agent** when you want a new model call.

## Check three OpenMinion decisions offline

Open [examples/review.html](examples/review.html) on GitHub, select **Download raw file**, then open the saved HTML file in a browser. In a checkout, double-click the file. Expand any card to inspect the assistant reply, run IDs and independent rule comparison. The file works offline. Links to GitHub open live pages.

After [setup](#setup--run), run `python replay.py`. No API key is needed. Each JSON file contains the GitHub fields used for the decision, full assistant reply, parsed report, rule comparison and SDK run ID.

| Live issue | Recorded evidence | Model verdict | What to do |
|---|---|---|---|
| [#1218](https://github.com/openminion/openminion/issues/1218) | [1 comment, 1 assignee](examples/issue-1218.json) | NEEDS_INFO | Coordinate with the assigned maintainer before coding. |
| [#1236](https://github.com/openminion/openminion/issues/1236) | [0 comments, unassigned](examples/issue-1236.json) | GO | Reproduce the vector configuration loss and confirm scope. |
| [#327](https://github.com/openminion/openminion/issues/327) | [Closed, 8 comments](examples/issue-327.json) | SKIP | Read the resolution before starting related work. |

These are December 17 snapshots. A quiet issue can already have an owner. On #1218 the previous workflow returned GO. Including the assignee count changed that decision to NEEDS_INFO. The host supplies the rubric and the model explains the evidence and proposes a check specific to the issue. A recommendation never grants permission to contribute.

To compare with current data after configuring a model, run the following from the project directory in Bash or PowerShell 7.4+.

```bash
python agent.py --repo openminion/openminion --issue 1218 --details > current.json && python replay.py current.json
```

Use a fresh filename. If triage exits with code 2, inspect the error or review status in the saved JSON. The command skips replay when triage fails.

Replay checks internal consistency offline. It cannot authenticate an endpoint or reconstruct earlier GitHub activity. A fresh run may differ. Review local captures before sharing because they include public issue excerpts and a session ID. Published fixtures omit these fields.

## Reproduce 20 SDK reports offline

For [ten GitHub review and CI cases](WHAT_WE_LEARNED.md#ten-github-review-and-ci-checks), run `python repro_pr_review.py` after setup. Check what happens when a listing fails, a closed PR appears in mixed results, a closure repeats or a discussion spans multiple pages. The remaining cases cover partial PR listings, duplicate findings, unknown PRs, incomplete CI results, Actions-only builds and repeated reviews of unchanged commits.

### Ten additional SDK checks

After [setup](#setup--run), run `python repro_sdk_matrix.py`. For the GO decision on #1236, compare vector settings before and after saving a temporary config. See the [observations and recommendations](WHAT_WE_LEARNED.md#ten-offline-comparisons) or [captured Windows output](examples/sdk-checks.txt). The timezone case skips on other platforms.

Follow the [GO decision through 29 configuration checks](WHAT_WE_LEARNED.md#from-a-go-decision-to-a-reproducible-report). A [separate upstream contribution](WHAT_WE_LEARNED.md#separate-upstream-contribution) fixed six configuration error messages in [merged PR #1241](https://github.com/openminion/openminion/pull/1241).

## Can a batch be mistaken for one verdict?

[OpenMinion issue #1218](https://github.com/openminion/openminion/issues/1218) · [Offline reproduction](repro_output_shape.py) · [Results and scope](WHAT_WE_LEARNED.md#single-report-validation)

On SDK 0.1.27, a controlled two-report reply produced SKIP for issue 274. Reversing the records produced GO for issue 541. Both SDK calls succeeded even though the declared output was one report. The application rejects batches and asks for a single report again. After two invalid replies it flags a rule estimate for review.

## Does the tool registry preserve what the host sees?

Run [the offline registry comparison](repro_tool_registry.py) with no model or GitHub credentials. Only GitHub HTTP responses are mocked. The registry and decorated handlers run locally.

| Case | Control | OpenMinion 0.1.27 registry |
|---|---|---|
| Project tool, fixture issue 541 | Direct fetch returns 12 fields | All 12 fields match |
| [Page conversion #1233](https://github.com/openminion/openminion/issues/1233) | Page 3 maps to index 2 | Validator runs again and returns index 1 |
| [Ranked candidates #1234](https://github.com/openminion/openminion/issues/1234) | Renaming keys to `backend` and `regions` keeps both records intact | `provider` and `endpoints` disappear from both records |

The last two cases use small diagnostic tools. The live workflow fetches GitHub data directly. For paginated tools, convert page numbers inside the function once. For ranked results, verify identifying fields survive before using a score. The script accepts both the documented SDK behavior and corrected outputs, and fails on unexpected differences or broken controls.

## Evaluate the two recorded runs

| Issue | Comments | Signals | Model verdict |
|---|---:|---:|---|
| [markdown-oxide #274](https://github.com/Feel-ix-343/markdown-oxide/issues/274) | 27 | 16 | SKIP |
| [markdown-oxide #541](https://github.com/Feel-ix-343/markdown-oxide/issues/541) | 0 | 0 | GO |

[Recorded responses](examples/real-model-transcript.md) · [SDK coverage](BUILDING_BLOCKS_TESTED.md) · [Findings and proposed fix](WHAT_WE_LEARNED.md)

These snapshots reflect the recording date. Live results can change. The updated demo shows 53 passing tests and three recorded OpenMinion decisions with waiting time shortened. A [later run](STATUS.md) illustrates why a rule estimate needs a separate label.

A contributor can use the same workflow on an OpenMinion or Cortensor issue before starting a PR. A signal is a comment containing an attempt, claim or PR/bot marker. One person can post several signals. The tool checks GitHub assignees. It cannot establish payout eligibility or detect every linked PR. Quoted lines, fenced code and inline examples are ignored when looking for commands.

| Rule | Competition | Open issue |
|---|---|---|
| At least 3 signals or more than 8 comments | HIGH | SKIP |
| Otherwise, any assignee, any signal or 3 to 8 comments | MEDIUM | NEEDS_INFO |
| Otherwise, unassigned with 0 signals and 0 to 2 comments | LOW | GO |

Closed issues always return SKIP. GO means low visible competition. Confirm ownership and terms with the maintainer.

## Setup & Run

Tested with Python 3.12 and OpenMinion 0.1.27. Run from the project directory in a virtual environment. Tests and configuration reproduction require no API key after installation.


```bash
python -m pip install -r requirements.txt
python replay.py
python review.py  # rebuild examples/review.html from validated records
python -m pytest -v
python repro_sdk_finding.py
python repro_output_shape.py
python repro_tool_registry.py
```

To exercise the installed SDK without a provider account, run `python -m pytest -q tests/test_sdk_transport.py`. The test boots the runtime in a temporary workspace, supplies a clarification and then a valid report at the HTTP boundary, and replays the result. Both replies are scripted. The test makes no live inference.

**Before running live**, check your provider's quota. One SDK turn can make multiple provider requests. The agent retries an unusable response once in a fresh session, so the attempt count is not a billing estimate.

To run against a live OpenAI-compatible or Cortensor Portal endpoint:

```bash
export OPENMINION_BASE_URL="https://api.openai.com/v1"
export OPENMINION_API_KEY="your-api-key"
export OPENMINION_MODEL="gpt-4o-mini"

# CLI mode
python agent.py --repo Feel-ix-343/markdown-oxide --issue 274 --details

# Local Web Dashboard mode
python web.py
# Open http://127.0.0.1:8765
```

On Windows PowerShell set the same environment variables with $env:OPENMINION_MODEL, $env:OPENMINION_BASE_URL and $env:OPENMINION_API_KEY. Start the dashboard from that shell. Model calls may incur charges. The dashboard listens on localhost. Paste a GitHub issue URL in the repository field to fill both inputs. Earlier snapshots show the latest saved action and a button to replay that decision offline. Run live triage to check for changes since the last capture. Compare recorded runs opens a separate page that rechecks the local evidence without making model calls. If the number of unique comments fetched differs from the initial count or GitHub advertises another page after the expected last page, triage stops before inference. The CLI reports `GitHubSnapshotError` with exit code 2. Retry with a fresh snapshot so a new claim is included.

## How to inspect a verdict

The application fetches public metadata and paginated comments directly. It supplies the issue title, state, assignee count and discussion counts to OpenMinion with the Agent instructions. The model returns a JSON report. The host checks the schema, repository, issue number and SDK completion evidence. A report must contain exactly the five requested fields, a positive integer issue number and a nonblank summary. Repeated keys, quoted numbers and extra reports trigger the same retry as malformed JSON. The host compares the verdict with independent rules. If neither attempt is usable, the CLI prints a labeled fallback and exits with code 2. SDK console messages go to stderr so stdout remains machine-readable.

- **verified** requires a completed SDK turn with a nonblank run ID, a matching issue and a report consistent with the local rules. It does not certify GitHub facts or bounty eligibility.
- **conflict** retains the model report and displays the expected rule result for review.
- **fallback** labels a rule estimate after two unsuccessful parses or mismatched issue identities.

Use the CLI flag --details to inspect the source, full accepted reply and verification. A conflict or fallback prints the details and exits with code 2. The web dashboard flags both in amber.

## OpenMinion 0.1 Building Blocks Tested
- `OpenMinionConfig.from_dict(...)`: Configured an `openai` provider with workspace isolation and custom OpenAI-compatible/Cortensor endpoints.
- `APIRuntime.from_config(config=..., home_root=..., data_root=...)` + `runtime.run_turn(payload=...)`: Managed the agent turn lifecycle with explicit `runtime.close()`.
- `Agent(..., tools=[fetch_github_issue], output_type=TriageReport)`: Defined structured Pydantic output contracts.
- `@tool(min_scope="READ_ONLY", idempotent=True)`: Declares a read-only tool. The host invokes it directly before the model turn.

## What We Learned (Reproducible SDK Findings)

Run `python repro_sdk_finding.py` to compare provider configuration and reproduce the contradictory migration hint. The [proposed patch](patches/0001-fix-legacy-provider-error-message.patch) corrects the hint in OpenMinion 0.1.27. See [the full report](WHAT_WE_LEARNED.md) for reproduction steps.

- **What worked well**: `OpenMinionConfig.from_dict`, `APIRuntime.from_config`, `@tool(min_scope="READ_ONLY", idempotent=True)`, SQLite session/memory migrations, and Pydantic `TriageReport` ran end-to-end against live OpenAI-compatible model endpoints (`HTTP 200 OK`).
- **Finding #1 — Silent Model Override Drop (`repro_sdk_finding.py`)**:
  - **Reproduce**: Run `python repro_sdk_finding.py`.
  - **Expected**: An unsupported key should trigger a diagnostic.
  - **Observed**: It is silently ignored and falls back to `providers.openai.model = "gpt-4.1-mini"`.
  - **Workaround**: Use `providers.openai.model` for the provider default or `agents.default.provider_config_overrides.model` for a per-agent selection.
  - **Suggested improvement**: Emit a `ConfigValidationError` or warning on unrecognized keys under `agents.<id>`.
- **Finding #2 — SDK Ergonomics & Onboarding Documentation Gap**:
  - **Observed**: `APIRuntime.from_config` requires keyword-only arguments (`config=`, `home_root=`, `data_root=`), does not implement `async with`, and exposes `run_turn(payload=...)` rather than `run(...)`, while minimal Python SDK examples are absent from the PyPI wheel metadata.
  - **Suggested improvement**: Add a 15-line Python SDK quickstart snippet in the PyPI README and optionally support `async with APIRuntime.from_config(...)`.
