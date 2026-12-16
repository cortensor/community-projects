# AI Missy CareRelay

CareRelay turns a family’s logistics request into a caregiver handoff. One
OpenMinion agent interprets the request and queries a synthetic roster. The
family reviews the proposed work before assignment. Each caregiver’s acceptance
and completion can be recorded on a local SQLite board.

This prototype models one household, two named weekdays, and three task kinds.
The fixture stands in for pre-authorized availability. Operator commands
simulate the family and caregiver roles in one trusted terminal. Pending rows
automatically show a reminder each time the board is refreshed. There are no
external notifications, real appointments, patient records, or medical decisions.

## Run locally

Use Python 3.11 or later. The tested runtime is Python 3.12 on Linux.

```sh
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Start a tool-capable OpenAI-compatible model server. The CPU reference uses
[llama.cpp b13146](https://github.com/ggml-org/llama.cpp/releases/tag/b13146)
and [Qwen2.5-1.5B-Instruct Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF):

```sh
llama-server -m qwen2.5-1.5b-instruct-q4_k_m.gguf \
  --alias qwen2.5-1.5b-instruct --jinja --host 127.0.0.1 \
  --port 8088 -c 4096 -np 1 -t 2
curl -fsS http://127.0.0.1:8088/health
export CARERELAY_API_KEY=local
```

Set `CARERELAY_BASE_URL`, `CARERELAY_MODEL`, and `CARERELAY_API_KEY` for
another compatible endpoint. The sample token is for the local server. Keep real
provider credentials in the environment.

## Example

```sh
python care_relay.py --state .care-relay-demo propose
# Read the proposal and type APPROVE at the prompt to commit the assignments.
python care_relay.py --state .care-relay-demo board
python care_relay.py --state .care-relay-demo accept 1
python care_relay.py --state .care-relay-demo complete 1
python care_relay.py --state .care-relay-demo board
```

Expected `propose` output on success:

```text
Request: Mom has a follow-up on Wednesday. ...
OpenMinion → qwen2.5-1.5b-instruct
SDK tool lookup_availability(wednesday, transport, escort, shopping)
SDK session <32 hex chars> | state completed
SDK tools executed 1 | verified true
Proposed assignments for Wednesday
  Clinic transport (round trip) → Alex
  Clinic accompaniment → Morgan
  Afternoon essentials shopping → Jamie
Type APPROVE to assign these tasks:
```

## Tests

```sh
python -m unittest -v
```

Eight offline tests cover the board state machine and the SDK result gate
(`evaluate_result`), which rejects a `completed` turn that did not actually
execute and verify the availability lookup. CI runs the suite on Python 3.11
and 3.12 (`.github/workflows/ci.yml`).

The CPU run may take several minutes. The CLI shows model and tool progress
while the SDK is running.

Choose a fresh state directory to repeat the example with task IDs starting at
1. The default request asks for Wednesday clinic transport, an escort and
afternoon shopping. You can pass your own request after `propose`. A failed
model run, an ambiguous lookup, an uncovered task or a declined proposal creates
zero assignments.

## OpenMinion SDK workflow

`APIRuntime.from_config_path` configures the model and isolates runtime files
under the state directory. Python validates the named weekday. `Agent.run`
receives the request. The model supplies arguments to the read-only `@tool`
handler `lookup_availability`. Python resolves names from the fixture, and the
CLI prints the proposed assignments from the actual lookup results. Python and
SQLite enforce approval, acceptance and completion. The model has no task
board writer.

A completed turn alone is not trusted. `evaluate_result` cross-checks the
SDK's own turn metadata (`tool_execution_count`, `tool_verified`) against the
tool invocation recorded in the app, then rejects the proposal unless both
agree. Per the #1095 upstream review, the metadata records *observed
activity*, not business success — so the app validates the required effect in
its own tool handler and treats the metadata as corroborating evidence. See
Finding 3 in BUILDING_BLOCKS_TESTED.md.

Watch the [captioned demo](demo/care-relay-demo.mp4) and read the
[original CLI transcript](demo/transcript.txt).

See [Building Blocks Tested](BUILDING_BLOCKS_TESTED.md) and
[What We Learned](WHAT_WE_LEARNED.md).

Adversarial validation: because this handoff must fail closed, we probed the
three SDK blocks the app depends on (tool permission model, `forced_tools`,
result metadata) before trusting them. See the
[probe matrix](PROBE_MATRIX.md) — 8 deterministic offline probes, 3 filed
upstream ([#1095](https://github.com/openminion/openminion/issues/1095),
[#1104](https://github.com/openminion/openminion/issues/1104),
[#1105](https://github.com/openminion/openminion/issues/1105)), 1 fixed by our
[PR](https://github.com/openminion/openminion/pull/1096).

## Troubleshooting

| Symptom | Likely cause and fix |
| --- | --- |
| `SDK tools executed 0 | verified false` and "turn completed without executing the availability lookup" | The provider failed to parse the native tool grammar (see Finding 2). Upgrade llama.cpp past b13146 or switch `tool_call_strategy`. |
| `Model request failed (...)` | Check `curl http://127.0.0.1:8088/health`, `CARERELAY_BASE_URL`, and that `CARERELAY_API_KEY` is set. |
| The run hangs then reports a timeout | Small CPU boxes can exceed the per-turn budget; the CLI aborts cleanly and saves nothing. Retry or use a faster endpoint. |
| `Name one supported weekday ...` | Requests must name exactly one of Wednesday or Thursday. |

## Dependencies

CareRelay and llama.cpp are MIT-licensed. OpenMinion and Qwen2.5 are
Apache-2.0-licensed. Install the SDK from PyPI and download the model and
serving binary separately.
