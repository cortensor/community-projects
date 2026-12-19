# Preflight


> This folder mirrors the standalone repository for Hackathon #5 review: https://github.com/qkrrkdhzdl-arch/preflight-openminion  
> Demo video (2:42): https://github.com/qkrrkdhzdl-arch/preflight-openminion/blob/main/docs/demo.mp4 — Submission notes: [docs/SUBMISSION.md](docs/SUBMISSION.md)

A small OpenMinion 0.1 agent that reviews a submission repository before you ship it.

Preflight scans one repository with deterministic tools, asks a real model to judge nine submission-readiness criteria against the collected evidence, prints the verdict, and saves a Markdown report after an explicit approval step.

Built for **Cortensor Hackathon #5** (DoraHacks 2418). Runtime: `openminion==0.1.27`, Python 3.12.

- Demo video: [`docs/demo.mp4`](docs/demo.mp4) (2 min 42 s, 1280x720, recorded run)
- Sample report: [`examples/sample-report.md`](examples/sample-report.md)
- Building blocks tested: [`BUILDING_BLOCKS_TESTED.md`](BUILDING_BLOCKS_TESTED.md)
- Product feedback: [`WHAT_WE_LEARNED.md`](WHAT_WE_LEARNED.md)

## What it does

One repeatable workflow: `python -m preflight <repo> --out PREFLIGHT_REPORT.md`.

1. Collects deterministic facts from the repository (README, LICENSE, .gitignore, tests, example entrypoints, pinned `openminion` version, demo video links, secret-scan hits).
2. Sends those facts to an OpenMinion `Agent` with two read-only tools. The model calls `collect_repo_facts`, optionally calls `read_repo_file` for ambiguous items, then returns one validated `SubmissionReview` JSON object.
3. Prints the verdict, score, per-criterion evidence and up to three top fixes.
4. Renders a Markdown report and asks an approval callback before the write tool `write_report` touches disk.

The nine criteria: README setup/run/workflow, license, secrets and `.gitignore`, tests, working example, demo video, Building Blocks Tested note, What We Learned note, OpenMinion 0.1 SDK usage.

## Install

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt          # openminion==0.1.27
pip install -r requirements-dev.txt      # pytest (tests only)
```

## Configure a model

Preflight uses a normal OpenMinion `agents.json`. Copy the example and edit it:

```bash
mkdir -p .openminion
cp examples/agents.example.json .openminion/agents.json
export OPENAI_API_KEY="sk-..."           # or point api_key_env at your own variable
```

`examples/agents.example.json` uses the built-in `openai` provider preset. To use any OpenAI-compatible endpoint, set `base_url` and `model` in the agent's `provider_config_overrides` and in `providers.openai`.

If your gateway needs an extra header besides `Authorization` (for example `X-Relay-Token`), `openminion 0.1.27` does not forward the `headers` field of a provider config. Run the small local relay in `scripts/relay_proxy.py` and point `base_url` at it:

```bash
export RELAY_UPSTREAM_URL="https://your-gateway.example"
export RELAY_UPSTREAM_TOKEN="..."        # sent as X-Relay-Token
export RELAY_UPSTREAM_KEY="..."          # your upstream API key
python scripts/relay_proxy.py --port 8765 &
# base_url: http://127.0.0.1:8765/v1, api_key_env: PREFLIGHT_LOCAL_KEY=local-relay
```

## Run

```bash
# review the bundled sample repository and save the report after approval
python -m preflight examples/sample-submission --out PREFLIGHT_REPORT.md --approve

# interactive approval prompt (y/N) instead of --approve
python -m preflight examples/sample-submission --out PREFLIGHT_REPORT.md

# dry run of the permission gate: the write is refused
python -m preflight examples/sample-submission --out PREFLIGHT_REPORT.md --deny

# machine-readable review
python -m preflight examples/sample-submission --json --quiet
```

Flags: `--config PATH`, `--model NAME`, `--session ID`, `--max-attempts N` (default 3), `--timeout SECONDS` (default 240), `--json`, `--quiet`.

Exit codes: `0` reviewed (and written when `--out` is given), `2` review failed, `3` report not written (approval denied or write turn failed).

## OpenMinion SDK workflow

Preflight is two OpenMinion turns per review.

**Turn 1: analysis**

```python
with Agent(
    config_path=config_path,
    instructions=IDENTITY_LINE,                 # kept short on purpose, see below
    tools=[collect_repo_facts, read_repo_file], # @tool(min_scope="READ_ONLY", idempotent=True)
    forced_tools=["collect_repo_facts"],
    output_type=SubmissionReview,               # Pydantic model, validated by Agent.run
    session_id=session_id,
) as agent:
    result = agent.run_stream(prompt, timeout_seconds=240, on_delta=on_delta)
review = result.output
```

The rubric and the output JSON contract are sent in the user message, and the rubric is repeated inside the `collect_repo_facts` tool result. The SDK truncates `Agent(instructions=...)` to a small identity budget (about 200 tokens by default), so the identity line stays to one sentence. `BUILDING_BLOCKS_TESTED.md` has the details.

**Turn 2: approval-gated write**

```python
@tool
def write_report() -> str:        # no min_scope: WRITE_SAFE, not idempotent -> needs approval
    target.write_text(report_markdown, encoding="utf-8")
    return f"wrote {len(report_markdown)} chars to {target}"

with Agent(config_path=config_path, instructions=write_instructions,
           tools=[write_report], forced_tools=["write_report"]) as agent:
    agent.run(write_prompt, approval_callback=approval_callback)
```

`approval_callback(tool_name, args, approval_id)` returns True for `--approve`, asks y/N interactively, or returns False for `--deny`. The approval id is printed so an operator can see exactly which call was allowed.

**Reliability wrapper.** OpenMinion's closure gate occasionally ends a turn with `"closure judgment unavailable; turn marked unverified"` instead of the model's answer. Preflight detects that error, treats an answer that skipped the review JSON (for example a `{"status": "blocked"}` reply) as a failure too, and retries the turn on a fresh session id up to `--max-attempts` times. The successful attempt's run id and token counts are printed with the review.

## Repository layout

```text
preflight/
  checks.py     deterministic repo facts, secret scan, path-safe file reader
  schema.py     SubmissionReview Pydantic model and rubric
  report.py     Markdown renderer
  agent.py      OpenMinion tools, two-turn workflow, retry on closure-gate failure
  cli.py        argparse entry point
examples/
  agents.example.json   OpenMinion provider profile template
  sample-submission/    deliberately incomplete repo used in the demo
  sample-report.md      report produced from the sample repo (real run)
scripts/
  relay_proxy.py        optional local relay for gateways needing an extra header
tests/
  test_preflight.py     5 unit tests for checks, schema coercion and report
docs/
  demo.mp4              demo video (2 min 42 s)
```

## Tests

```bash
python -m pytest -q tests
# 5 passed
```

The tests cover the deterministic layer only. Model behavior is exercised by the live run recorded in `examples/sample-report.md` and `docs/demo.mp4`.

## Configuration notes

- `config_path` defaults to `.openminion/agents.json` (or `PREFLIGHT_CONFIG`). `.openminion/` is gitignored; never commit API keys.
- Secret hits from the target repository are reported as redacted samples (`API_KE...`) and the SDK redacts the raw line before it reaches the model.
- `read_repo_file` refuses paths outside the reviewed repository, binary files, and files over 1 MB.

## Disclosure

- OpenMinion version tested: `0.1.27` on Python 3.12, Linux.
- Model used for the recorded runs: `gpt-6-astra` through an OpenAI-compatible relay endpoint.
- External dependencies: `openminion` (Apache-2.0), `pydantic` (MIT, installed with openminion), `pytest` for tests.
- Cortensor Portal and Gemma4 were not used. Portal access requires Discord coordination and was optional for qualification.
- AI-assisted development was used. Both authors can explain and demonstrate the code in this repository.

## License

MIT. See [LICENSE](LICENSE).
