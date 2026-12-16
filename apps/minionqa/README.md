# MinionQA

**Tool-call trajectory regression testing for [OpenMinion](https://github.com/OpenMinion/openminion) agents.**

Agent answers can look right while the behavior underneath regresses: the
model mental-maths instead of calling the calculator tool, calls the right
tool with wrong arguments, or skips a lookup step. MinionQA turns agent
behavior into versionable test cases — *prompt + expected tool trajectory +
assertions* in YAML — replays them through OpenMinion in isolated sessions,
diffs the recorded trajectory against expectations, and reports exactly
which assertion broke and why. The same suite can run across providers to
produce a consistency matrix.

Built for Cortensor Hackathon #5 (OpenMinion 0.1 building-block stress test).

**Demo video (3:14):** [docs/demo/minionqa-demo.mp4](docs/demo/minionqa-demo.mp4)
· Source repo: https://github.com/yockkkk/minionqa

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"          # openminion==0.1.26, pyyaml, pytest

# Harness self-test, no model needed (scripted provider, clearly labelled):
python -m minionqa run cases/example.yaml --providers fake

# OpenMinion echo provider (pipeline bring-up; never calls tools):
python -m minionqa run cases/example.yaml --providers echo

# Real model, local and free (Ollama serving qwen2.5:1.5b):
python -m minionqa run cases/example.yaml --providers echo,ollama \
    --model qwen2.5:1.5b --only big-add,big-multiply,missing-tool-trap \
    --out evidence/ollama-vs-echo

pytest                            # 18 unit tests, no model/network
```

One command prints a terminal report and writes `report.md` +
`report.json` to `--out`. Exit code is 0 only when every case passes on
every provider, so it drops into CI as-is.

## Writing cases

```yaml
suite: example
instructions: "You are a careful assistant. Use tools for arithmetic."
cases:
  - id: big-add
    prompt: "Use the add tool to compute 48291 + 73915. You must call the add tool."
    expect:
      tool_calls:                      # ordered subsequence by default
        - tool: add
          args: {a: 48291, b: 73915}   # subset match; matchers below
      answer_contains: ["122206"]
      min_tool_calls: 1
```

Expectations supported:

- `tool_calls` — expected calls matched as an ordered subsequence
  (extra calls allowed), or as the exact sequence with `exact_order: true`.
  Argument values match exactly (numeric strings/floats normalized), or via
  matchers: `{any: true}`, `{contains: "sub"}`, `{regex: "^a.*$"}`,
  `{approx: 1104.15, tol: 0.01}`.
- `min_tool_calls` / `max_tool_calls` — bounds; `max_tool_calls: 0` asserts
  the agent must *not* reach for tools.
- `answer_contains` / `answer_not_contains` — final-answer assertions
  (thousands separators tolerated: `122206` matches `122,206`).

Failure output names the divergence, e.g.
`expected tool call 'add' never happened | actual: (no tool calls)` or
`arg 'b': expected == 73915, got 73916`.

The bundled suite (`cases/example.yaml`, 6 cases) covers single calls,
a two-step dependent trajectory (price lookup → discount), text counting,
asserting *absence* of tool use, and a deliberate trap: `missing-tool-trap`
asks "What is 7 + 8?" while expecting an `add()` call. Small models answer
from memory, so the case fails — proving the trajectory assertion catches
"correct answer, wrong behavior" instead of passing silently. Case design
note: prompts use large numbers and multi-step work on purpose, because
simple questions get mental-mathed around the tools.

## Providers

| Provider | What it is | Tool calls? |
|---|---|---|
| `fake` | Scripted replay of each case's expected trajectory. Harness self-test/demo only — labelled `scripted` in reports, never a model run. | Simulated |
| `echo` | OpenMinion echo provider. Verifies config/session/pipeline with zero credentials. | Never (see findings) |
| `ollama` | Local Ollama model through OpenMinion. Real trajectories, no API key, no network model. | Yes, with `tool_call_strategy=native` |

Each real-provider run gets an isolated work directory
(`.minionqa-runs/<provider>/`) holding `.openminion/agents.json`, created
via `openminion config init` and then patched (native tool-call strategy,
raised timeouts — see What We Learned). Every case runs in its own
`session_id` so cases cannot pollute each other. A crashed turn is recorded
as a case ERROR with the exception, not a harness crash.

## Evidence

Real runs committed under `evidence/`:

- `evidence/echo-full-suite/` — full 6-case suite on echo.
- `evidence/ollama-vs-echo/` — echo vs Ollama `qwen2.5:1.5b` (1.5B, Q4_K_M,
  CPU-only VM) on 3 cases, with the cross-provider matrix. Raw CLI log in
  `evidence/ollama-vs-echo.log`.
- `evidence/ollama-extra/` — two more Ollama cases completing 5 of 6 on a
  real model: `count-words` PASS; `price-then-discount` FAIL in the
  opposite direction from the trap — the trajectory eventually contains
  the correct two-step call (`lookup_price` → `apply_discount(1299, 15)`
  = 1104.15, after a first attempt with swapped arguments), but the
  final answer quotes the wrong intermediate value ($12.75), so the
  answer assertion fails while every trajectory assertion passes.
  Trajectory-only or answer-only checking would each miss one of these
  two failure modes; MinionQA reports both.

Local-model reality check: one OpenMinion turn on this hardware takes
minutes (several LLM calls per turn, ~2–3k-token prompts, ~8–9 tok/s
generation). Budget case counts accordingly; the matrix format is designed
so a slow provider column can cover a subset of cases.

## Building Blocks Tested

OpenMinion 0.1.26, exercised through MinionQA's own runs:

- **Agent execution** — `Agent(instructions, tools, session_id).run(prompt)`
  returning `AgentRunResult` with `text`, `session_id`, `run_id`,
  `thread_id`, and rich `metadata` (`tool_calls_count`, `tool_errors`,
  `llm_call_counts_by_purpose`, `brain_status`). The metadata made
  per-case diagnostics in reports essentially free.
- **Tools** — `@tool(min_scope="READ_ONLY", idempotent=True)` on plain
  functions (arithmetic, fixture price lookup, discount, word counting).
  Recording calls inside the tool body gives an exact trajectory
  (name, args, result) without SDK hooks.
- **Sessions** — one `session_id` per case for isolation; session ids are
  recorded in every report for traceability.
- **Providers** — `echo` for credential-free bring-up, `ollama` for real
  local trajectories, provider switching via `agents.json`
  (`agents.openminion.provider`, per-provider `model`,
  `tool_call_strategy`, `timeout_seconds`).
- **Diagnostics** — `openminion doctor --check-turn --json` (26 checks,
  exit 0 on our setup) and run metadata as the evidence surface.
- **Config** — `openminion config init --provider <name>` bootstrap plus
  programmatic patching of `agents.json`.

## What We Learned

Real issues hit while building this, with the workarounds MinionQA ships:

1. **No config, no agent — and no auto-init.** Bare `Agent(...).run()`
   without `.openminion/agents.json` raises
   `ConfigManagerError: config file not found`. You must run
   `openminion config init` first. MinionQA automates this per provider
   workdir, but a first-run hint in the error (or lazy init) would save
   every new user a detour.
2. **Echo provider never calls tools — even with `forced_tools`.**
   `tool_calls_count` stays 0 and the answer is the prompt echoed back.
   Echo validates config/session plumbing only; it cannot validate a
   tool trajectory. Worth stating in the provider docs, because
   "bring-up passed" otherwise reads as "agent works".
3. **Default Ollama `tool_call_strategy="fallback"` silently disables
   tool use on small models.** Fallback text-parses tool calls; our
   qwen2.5:1.5b simply answered from memory (`tool_calls_count=0`).
   Switching to `"native"` (Ollama's native tools API) made trajectories
   reliable. For models advertising tool capability, native should
   arguably be the default — or the fallback path should warn when a
   turn ends with zero parsed calls despite tools being offered.
4. **Default timeouts assume a fast hosted model.** `chat_turn_timeout`
   defaults to 90s, but one turn is several LLM calls with ~2.2k-token
   prompts; on CPU hardware prefill alone is ~46s per call, so every
   real turn aborted. We raise provider timeout to 300s, chat turn to
   600s, brain turn to 900s. A local-model profile/preset with sane
   timeouts would help the whole local-first story.
5. **Proxy env vars break local provider calls.** With `http_proxy` set,
   httpx fails parsing `NO_PROXY` entries like `[::1]`
   (`InvalidURL: Invalid port: ':1]'`) before ever reaching Ollama on
   127.0.0.1. MinionQA clears proxy variables for the ollama provider;
   the SDK could sanitize `NO_PROXY` or bypass proxies for loopback
   base URLs itself. (Our first fix cleared the uppercase variables and
   still failed — lowercase `no_proxy` carried the same `[::1]` entry.
   Clear both.)
6. **Trajectory assertions catch what answer checks can't.** The
   `missing-tool-trap` case produces a correct-looking answer with zero
   tool calls — indistinguishable from success if you only assert on
   final text. Any agent QA story needs trajectory-level expectations;
   that's the gap MinionQA fills next to output-focused eval tooling.

## Layout

```
minionqa/
  cases.py       YAML case loading/validation
  trajectory.py  pure assertion checker (fixture-testable)
  tools.py       example toolset + trajectory recorder
  runner.py      echo/ollama/fake execution, isolated sessions
  report.py      terminal + Markdown + JSON, consistency matrix
  cli.py         `python -m minionqa run ...`
cases/example.yaml
tests/test_minionqa.py   18 tests, no model/network
evidence/                committed real-run reports
```

## License

MIT
