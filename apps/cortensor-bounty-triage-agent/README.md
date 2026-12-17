# Cortensor Bounty & PR Triage Agent

[DoraHacks Build 55015](https://dorahacks.io/build/55015) · [Watch the 1m 50s demo with English captions](https://youtu.be/wAuELLwObhI) · [Community submission #229](https://github.com/cortensor/community-projects/pull/229) · [Run the offline checks](#setup--run) · [Read the SDK findings](WHAT_WE_LEARNED.md)

A local-first, inspectable AI agent built with **OpenMinion 0.1 Python SDK** (`openminion==0.1.27`) for [Cortensor Hackathon #5 on DoraHacks](https://dorahacks.io/hackathon/2418/detail).

It inspects public GitHub issues/bounties, evaluates competition level (e.g. comment count), and outputs a structured `TriageReport` JSON verdict (`GO` / `SKIP` / `NEEDS_INFO`) so builders can focus on high-ROI tasks.

[Standalone repository](https://github.com/QZIRAN/cortensor-bounty-triage-agent) · [CI](https://github.com/QZIRAN/cortensor-bounty-triage-agent/actions)

In this community checkout, run all commands from `apps/cortensor-bounty-triage-agent/`.

## Can a batch be mistaken for one verdict?

[OpenMinion issue #1218](https://github.com/openminion/openminion/issues/1218) · [Offline reproduction](repro_output_shape.py) · [Results and scope](WHAT_WE_LEARNED.md#single-report-validation)

On SDK 0.1.27, a controlled two-report reply produced SKIP for issue 274. Reversing the records produced GO for issue 541. Both SDK calls succeeded even though the declared output was one report. The application rejects batches and asks for a single report again. After two invalid replies it flags a rule estimate for review.

## Does the tool registry preserve what the host sees?

Run [the offline registry comparison](repro_tool_registry.py) with no model or GitHub credentials. Only GitHub HTTP responses are mocked. The registry and decorated handlers run locally.

| Case | Control | OpenMinion 0.1.27 registry |
|---|---|---|
| Project tool, fixture issue 541 | Direct fetch returns 10 fields | All 10 fields match |
| [Page conversion #1233](https://github.com/openminion/openminion/issues/1233) | Page 3 maps to index 2 | Validator runs again and returns index 1 |
| [Ranked candidates #1234](https://github.com/openminion/openminion/issues/1234) | Renaming keys to `backend` and `regions` keeps both records intact | `provider` and `endpoints` disappear from both records |

The last two cases use small diagnostic tools. The live workflow fetches GitHub data directly. For paginated tools, convert page numbers inside the function once. For ranked results, verify identifying fields survive before using a score. The script accepts both the documented SDK behavior and corrected outputs, and fails on unexpected differences or broken controls.

## Evaluate the two recorded runs

| Issue | Comments | Signals | Model verdict |
|---|---:|---:|---|
| [markdown-oxide #274](https://github.com/Feel-ix-343/markdown-oxide/issues/274) | 27 | 16 | SKIP |
| [markdown-oxide #541](https://github.com/Feel-ix-343/markdown-oxide/issues/541) | 0 | 0 | GO |

[Recorded responses](examples/real-model-transcript.md) · [SDK coverage](BUILDING_BLOCKS_TESTED.md) · [Findings and proposed fix](WHAT_WE_LEARNED.md)

These snapshots reflect the recording date. Live results can change. The demo combines 21 offline tests with excerpts from earlier successful model runs. It shortens waiting time. A [later run](STATUS.md) illustrates why a rule estimate needs a separate label.

A contributor can use the same workflow on an OpenMinion or Cortensor issue before starting a PR. A signal is a comment containing an attempt, claim or PR/bot marker. One person can post several signals. The tool does not verify a payout, assignment or ownership.

| Rule | Competition | Open issue |
|---|---|---|
| At least 3 signals or more than 8 comments | HIGH | SKIP |
| Otherwise, 3 to 8 comments | MEDIUM | NEEDS_INFO |
| Otherwise, 0 to 2 comments | LOW | GO |

Closed issues always return SKIP. GO means low visible competition. Confirm ownership and terms with the maintainer.

## Setup & Run

Tested with Python 3.12 and OpenMinion 0.1.27. Run from the project directory in a virtual environment. Tests and configuration reproduction require no API key after installation.


```bash
pip install -r requirements.txt
python -m pytest -v
python repro_sdk_finding.py
python repro_output_shape.py
python repro_tool_registry.py
```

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

On Windows PowerShell set the same environment variables with $env:OPENMINION_MODEL, $env:OPENMINION_BASE_URL and $env:OPENMINION_API_KEY. Start the dashboard from that shell. Model calls may incur charges. The dashboard listens on localhost. A GitHub error or incomplete comment page stops the run.

## How to inspect a verdict

The application fetches public metadata and paginated comments directly. It supplies the issue title and counts to OpenMinion with the Agent instructions. The model returns a JSON report. The host checks the schema, repository and issue number, retries an invalid reply once, then compares the verdict with independent rules.

- **verified** means the model report matches the rules. It does not certify GitHub facts or bounty eligibility.
- **conflict** retains the model report and displays the expected rule result for review.
- **fallback** labels a rule estimate after two unsuccessful parses or mismatched issue identities.

Use the CLI flag --details to inspect the source, reply excerpt and verification. A conflict or fallback prints the details and exits with code 2. The web dashboard flags both in amber.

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
