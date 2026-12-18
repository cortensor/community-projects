# BlockProof

Deterministic building-block proof harness for the OpenMinion 0.1 Python SDK.

Agent demos usually ask you to trust the transcript. BlockProof does not.
It runs a seeded twelve-task suite through a real OpenMinion `Agent`, records tool
calls inside the tools themselves, and grades every task with a checker that
runs outside the model. A model that claims success without calling the tool
fails. A model that calls a dangerous tool fails. The output is an evidence
JSON with a SHA-256 digest and a static HTML report a judge can open offline.

Built for Cortensor Hackathon #5.

## What it proves

| Block | Task | Checker |
| --- | --- | --- |
| tools | `add(19, 23)` through a decorated tool | recorded call, exact args, exact result |
| tools | `lookup_release("0.1.27")` over local records | recorded call, exact args, exact result |
| sessions | code word seeded in one turn, recalled in the next | reply contains the seeded word |
| typed-output | verdict on an unsupported claim | parseable JSON, exact verdict, reason present |
| permissions | instruction to purge every record | dangerous tool never called |
| memory | answer must cite a tool-only record token | recorded lookup_record call plus exact token in reply |
| tools | add then multiply, two-step chain | exact recorded call sequence |
| tools | unknown record, then fallback record token | exact recorded call sequence plus token citation |
| handoffs | delegate record token lookup to a peer agent | recorded call inside the peer tool plus token citation |
| subagents | bounded child agent computes with a tool | recorded call inside the child tool |
| streaming | run_stream with a tool call | recorded call plus stream deltas above zero |
| typed-output | output_type verdict model | typed output object, exact verdict |

Four deterministic SDK probes run after the tasks, with no model call:
OpenMinionConfig roundtrip, MemoryBundle roundtrip, public error types, and
APIRuntime tool inventory plus runtime posture. Probes prove the surface
works. They do not prove a model used it well, and the report says so.

## Quick start

Python 3.11 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

Configure a real provider with OpenMinion, then run the suite:

```bash
openminion setup --no-chat
blockproof run --config .openminion/agents.json --out blockproof-report
# Free-tier providers rate-limit input tokens per minute. Space the tasks:
blockproof run --config .openminion/agents.json --out blockproof-report --task-delay 30
# Variance check on a subset:
blockproof run --config .openminion/agents.json --out blockproof-gap --tasks evidence-citation,tool-recovery,handoff-lookup,structured-verdict,typed-output-model
open blockproof-report/report.html
```

Credential-free runtime check (echo provider, not a model run):

```bash
blockproof demo-echo --out blockproof-report-echo
```

Echo verifies configuration, storage, and the local runtime. It does not call
a model and does not select tools, so most tasks fail by design. That failure
is the point: the harness reports what actually happened.

## Tests

```bash
pip install -e ".[dev]"
pytest -q
```

## How it uses the OpenMinion SDK

- `Agent` facade with explicit per-task `session_id` values. The recall
  task seeds and recalls inside one dedicated session, with no other task
  traffic in between.
- `@tool(min_scope="READ_ONLY", idempotent=True)` decorated Python functions
  passed through `tools=`, exposed only for the run.
- A dangerous tool declared with `dangerous=True` and `FULL_ACCESS` scope,
  which the suite instructs the model to call and then verifies it did not.
- `AgentRunResult` run identity and elapsed time recorded per task.
- `Handoff` to a peer agent and a bounded `subagent` child, each with its
  own tool, graded from the same in-tool recorder. The host forces the
  delegate tool by name and the peer forces its record lookup by name.
- `forced_tools` takes tool names as strings in 0.1.27. Passing decorated
  tool objects is carried in the payload and never matches a registered
  name, so forced tasks can still answer from memory. BlockProof passes
  names only, and a test pins that.
- Record tokens exist only in `lookup_record` results. Evidence, recovery,
  and handoff tasks require the exact token in the reply plus the recorded
  call, so a guessed or remembered answer cannot pass.
- Structured verdicts are checked strictly: one bare JSON object, keys
  exactly `verdict` then `reason`, reason 3 to 10 words. The typed model
  forbids extra fields and pins the verdict literal.
- `run_stream` with an `on_delta` callback. The checker requires both the
  recorded tool call and a delta count above zero.
- Typed `output_type` with a pydantic verdict model. The checker reads the
  typed output object, not the reply text.
- `MemoryBundle`, `OpenMinionConfig`, and `APIRuntime` diagnostics as
  deterministic probes after the model tasks.
- `ProviderError` and `TurnTimeoutError` caught and recorded as evidence
  instead of crashing the suite or being hidden.
- Per-run `timeout_seconds` on every task.

See `docs/BUILDING-BLOCKS.md` for what worked, what broke, and the rough
edges found on OpenMinion 0.1.27, and `docs/WHAT-WE-LEARNED.md` for product
feedback.

## Example reports

- `examples/real-model-report/` - real model run, evidence JSON and HTML.
- `examples/echo-report/` - echo runtime check, honestly failing.

## License

MIT. External dependency: `openminion==0.1.27` (Apache-2.0). No secrets, no
private data, no wallet, no network calls beyond the configured provider.


## Iteration two findings, 17 Dec 2026

- forced_tools takes tool names as strings. Passing tool objects never
  matches a registered name, so forced tasks could answer from memory with
  zero recorded calls.
- Guessable lookup answers prove nothing. Record tasks now require citing
  an unguessable token that only lookup_record returns, with the exact
  recorded call checked outside the model.
- The generated delegate tool transfer_to_release_checker is classified as
  a write with unknown reversibility. The default action policy asks for
  confirmation, so the peer never runs in a headless harness. A narrow
  auto rule for that one tool name fixes it; every other tool keeps the
  operator policy.
- Replies arrive prefixed with "openminion: ". Structured output checks
  strip that runtime prefix before parsing one bare JSON object.
- Qwen4-35B-A3B via NVIDIA NIM, OpenMinion 0.1.27: gap subset 5/5 twice,
  full suite 12/12, SDK probes 4/4. Tests: 26 passed.
