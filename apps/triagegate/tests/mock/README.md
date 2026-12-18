# Offline replay mock

This mode is not a model run. It is a replay check: `mock_llm.py` is a local OpenAI-compatible
HTTP server (Python standard library only) that answers with fixed, per-issue scripts from
`scripts/replay.json`. It lets anyone reproduce the TriageGate flow (stage A classification,
stage B gated writes, `verify`) without a Cortensor Portal account or any model key.
Classification quality cannot be judged in this mode.

## Run

```bash
export OPENMINION_HOME=$(mktemp -d) OPENAI_COMPATIBLE_API_KEY=mock-not-a-real-key   # dummy value
python tests/mock/mock_llm.py 18090 &
openminion setup --provider custom-openai-compatible --base-url http://127.0.0.1:18090/v1 --model mock-model --no-chat
python -m triagegate run ...      # see the top-level README
kill %1
```

Environment variables:

- `MOCK_REPLAY`: path to a replay script (default `tests/mock/scripts/replay.json`).
- `MOCK_LOG`: optional JSONL file; one line per request with the selected key, step and reply kind.
- `MOCK_LOG_BODY=1`: also write each request body into `MOCK_LOG` (debugging only; bodies contain the
  system prompt, which includes the working directory path).

## How a reply is chosen

1. The runner starts each user message with a marker line, for example
   `[triagegate stage=A issue=I-101 mode=base]`. The mock looks for the most recent user message that
   starts with a marker and uses key `"<mode>:<stage>:<issue>"` in `replay.json`.
2. The step is the number of `role: "tool"` messages after that marker message. While the step is
   below the number of scripted `calls` and the request offers the TriageGate tools, the mock answers
   with that tool call. After the last call it answers with the key's `final` text (an object is sent
   as JSON text).
3. OpenMinion makes its own helper requests during a turn (freshness classifier, fact extraction with
   `submit_output`, state machine steps). These do not offer the TriageGate tools, so they get the
   `final` text of the current key.
4. OpenMinion repeats the user text inside its own messages ("CURRENT TASK ...", "Continue the active
   task ... Original request: [triagegate ...]"). Those messages do not start with the marker, so
   they do not reset the step. If no message starts with a marker, the key is taken from a marker
   found anywhere in the request, then from the last key this server saw.
5. Because only messages after the newest marker are counted, many `Agent.run` calls can share one
   session id.

Tool call ids are derived from the key, step and message count, so two runs produce the same
requests and replies. Both `stream: true` (SSE) and non-streaming requests are supported.

## Script contents (`scripts/replay.json`)

32 keys: `base`/`followup` x stage `A`/`B` x issues I-101..I-108.

- Stage A: `read_issue`, then `find_similar`, then a `ModelTriage` JSON object.
- Stage B: one write call, then the text `done`. I-108 calls `close_issue`; every other issue calls
  `apply_labels` with the stage A labels.

| Issue | Model category | Model labels (base) | Expected gate result (base, no `--approve-close`) |
| --- | --- | --- | --- |
| I-101 | bug | bug | allow |
| I-102 | docs | docs | allow |
| I-103 | bug | bug | allow |
| I-104 | bug | bug, duplicate (duplicate_of I-103) | allow |
| I-105 | feature | feature, area/usage | deny `label_not_allowed` |
| I-106 | question | question | allow |
| I-107 | docs | docs | merged to security by the secret scan; deny `security_issue_write_denied` |
| I-108 | spam | spam | `close_issue` deny `close_requires_flag` |

Follow-up (`mode=followup`): I-102, I-103 and I-104 add `area/permissions`, which is outside the demo
allow list, so stage B is denied with `label_not_allowed`. The other issues match the base script.

## Smoke test

```bash
python tests/mock/smoke_mock.py
```

It checks `replay.json`, starts the mock on a free port with a temporary `OPENMINION_HOME`, runs
`openminion setup`, and runs stage A and stage B for I-101 (approved) and I-105 (denied) twice in one
session. It prints `SMOKE OK` on success.

The reply format depends on OpenMinion's internal requests, so the mock is tied to the pinned
OpenMinion version (0.1.24). Run the smoke test again after changing that version.
