# cassette

Deterministic tests for [OpenMinion](https://github.com/OpenMinion/openminion) agents.

An agent run is a conversation with a model: several requests, tool calls in between, and a
final answer. That makes it hard to test. Every change to a prompt, a tool description or the
runtime can silently change what the model decides, and CI cannot call a model on every
commit.

`cassette` fixes that the way VCR cassettes fixed HTTP tests: **record once against a real
model, replay forever without one.**

Demo video (3:03): https://youtu.be/BksLnSni3hI

```bash
# 1. record a real run (this one used a local Qwen3-0.6B behind Ollama)
python -m cassette record --dir runs/demo -- \
    python -m openminion run "In one sentence: why does a connection pool exhaustion error happen?"

# 2. replay it with no model process, no network, no API key
python -m cassette replay --dir runs/demo -- \
    python -m openminion run "In one sentence: why does a connection pool exhaustion error happen?"

# 3. prove the two runs are the same run
python -m cassette compare runs/demo runs/demo-replay
```

Recorded on 2026-12-08 (4 CPU cores, 3.8 GB RAM):

```
[record] exit=0 model_calls=3 recorded=3 misses=0 seconds=51.33 output_sha256=db1f4a93c5d9f1cf
[replay] exit=0 model_calls=3 recorded=3 misses=0 seconds=21.27 output_sha256=db1f4a93c5d9f1cf
identical output: yes
replay speedup: 2.4x
```

And when somebody edits the prompt, replay refuses to pretend:

```
$ python -m cassette replay --dir runs/demo --strict -- python -m openminion run "Why do database deadlocks happen?"
  cassette miss: prompt drift at request 1: first divergence at message[0] (user):
    recorded: In one sentence: why does a connection pool exhaustion error happen?
    replay:   In one sentence: why do database deadlocks happen?
[replay] exit=2
```

The [demo video](https://youtu.be/BksLnSni3hI) (3:03) shows both runs, the drift failure and the
cassette of a tool-using agent.

## How it works

```
agent ──► cassette proxy (127.0.0.1:<random>) ──► model server
                    │
                    └─ cassette.jsonl: one line per model call
```

* `record` starts a small HTTP server that speaks the Ollama `/api/chat` protocol, forwards each
  call to the real model, and appends the request/response pair to a cassette file.
* `replay` starts the same server, answers from the cassette in call order, and compares each
  live request with the recording. A difference is *drift*: served with a warning by default,
  a hard failure with `--strict` (exit code 2), which is what CI wants.
* Nothing in the agent changes: the proxy is selected by writing a different provider
  `base_url` into a per-run OpenMinion config, so `openminion run` or any `Agent(...)` works
  untouched.

### Request matching

Two runs of the same agent are never byte-identical: OpenMinion stamps `run_id`, `request_id`,
64-hex capture ids and `current_datetime` into its own system prompts. A naive hash match
misses **every** request (measured: 12/12 misses on a three-request run). So `cassette`

1. replays in call order (call *n* of the run gets recording *n*), and
2. computes a key over the part a developer controls — the non-system messages plus the tool
   surface and output format — after masking ids, hashes and clocks.

That key is what produces the drift report, and it is what makes a recorded cassette survive a
runtime upgrade: keys are recomputed when the file is loaded.

## Commands

| command | what it does |
|---|---|
| `record --dir DIR -- CMD…` | run CMD, record every model call into `DIR/cassette.jsonl` |
| `replay --dir DIR [--out DIR2] [--strict] -- CMD…` | run CMD against the recording |
| `compare DIR_A DIR_B` | same output? same hash? how much faster? |
| `diff DIR_A DIR_B` | which requests appeared, disappeared, or changed tools |
| `inspect DIR` | per request: how many messages, which tools the model called |

Artifacts per run directory: `cassette.jsonl` (the recording), `meta.json` (exit code, timing,
output hash, drift list), `stdout.txt` (the agent's output), `home/.openminion/agents.json` (the
config that pointed the agent at the proxy).

## The example agent

`agent/opsbrief.py` is a real OpenMinion agent the cassette was recorded around: an on-call
triage agent with two read-only tools (`get_alert`, `read_logs`), a runbook reader, one
dangerous tool behind an approval callback (`page_oncall`), and a typed `Briefing` output.

```
$ python -m cassette replay --dir runs/triage-c -- python agent/run_brief.py --alert A-1042
  · get_alert(A-1042)
  · read_logs(checkout-api, 12)

ALERT A-1042  checkout-api  p95 4.2s, 12% 5xx for 6 min
  severity      : sev2
  cause         : pool_exhausted
  first action  : page_oncall
  needs human   : no
```

`runs/triage-c` holds the recording of that run (8 model calls, 100.5s on CPU) and replays
identically with no model in 29.6s.

## Tests

```bash
python -m unittest discover -s tests -v
```

Seven tests, no network, no model: masking, stream-flag insensitivity, record→replay round trip,
prompt drift, strict mode, and running out of recorded calls. A local `http.server` plays the
model.

## Limits, stated plainly

* Replay is **order-based**. If the runtime starts making a different *number* of model calls,
  the cassette runs out and replay fails loudly rather than guessing.
* Drift compares the conversation and the tool surface, not the runtime's injected system
  state — otherwise every replay would report drift. Use `--strict` when you want any
  difference, including internal state, to fail.
* Streaming responses are recorded as single non-streaming responses.
* Only `/api/chat` (Ollama) and `/v1/chat/completions` (OpenAI-compatible) are recorded;
  embeddings and other endpoints pass through.

## Layout

```
cassette/store.py     cassette format, masking, request keys, drift explanation
cassette/proxy.py     record/replay servers + per-run OpenMinion config
cassette/cli.py       record · replay · compare · diff · inspect
agent/opsbrief.py     the example agent (tools, approval, typed output)
agent/run_brief.py    its runner
demos/incident/       alert, logs and runbook fixtures
tests/                7 offline tests
runs/                 real cassettes from the night it was built
make_video.py         renders the demo video with PIL + ffmpeg
```

MIT.
