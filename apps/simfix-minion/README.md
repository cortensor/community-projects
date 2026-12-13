# SimFix Minion

An OpenMinion agent that fixes failing Verilog designs, with a human approving every edit.

Give it a design whose self-checking testbench fails. SimFix runs the simulation, reads the spec and
the RTL, proposes the smallest patch, waits for your yes (OpenMinion's action policy), re-runs the
simulation, asks an independent reviewer agent, and reports. The harness then re-runs the
simulation itself, so "fixed" is never just the model's word.

Built for Cortensor Hackathon #5 on the OpenMinion 0.1 Python SDK (tested on 0.1.26).

**At a glance**

- One workflow, end to end: failing testbench -> spec + RTL -> patch (human approves) -> re-sim -> independent reviewer -> report, then the harness re-checks the result itself.
- Works on your own design: `python -m simfix new my_bug --dut my.v --tb my_tb.v` wraps it as a task.
- Runs keyless for reproduction (35 tests through the real OpenMinion runtime) and on real models, including the Cortensor Portal preset.
- 10 documented SDK findings from 13 probes, each checked against the upstream issue tracker; one bug not reported upstream yet, with its cause located ([probes/FINDINGS.md](probes/FINDINGS.md)).
- A reusable rate-limit pacer for any OpenMinion agent on a free key (`python -m simfix.pacer`, see below).

A run looks like this (scripted mock shown, so it works without a key):

```
=== gray_code ===
before: fail          RESULT: FAIL (255 mismatches of 256 checks)
after:  pass          RESULT: PASS (256/256 checks)
tools:  run_testbench > read_spec > read_source > propose_patch > run_testbench > show_diff > run_testbench > ask_reviewer
-    assign gray = bin ^ (bin << 1);
+    assign gray = bin ^ (bin >> 1);
outcome: fixed  (harness re-ran the sim; verified fixed = True)
```

## Workflow

```
run_testbench(baseline) -> read_spec -> read_source(dut.v)
   -> propose_patch  ── OpenMinion policy: confirmation ──> human y/N (approval_callback)
   -> run_testbench(verify after patch 1)   (one more patch allowed if it still fails)
   -> ask_reviewer ──> reviewer Agent: show_diff -> run_testbench -> VERDICT
   -> REPORT {status, root_cause, file, summary_of_change, reviewer_verdict}
harness: re-run iverilog on the workspace, check tb.v is unchanged -> outcome fixed | declined | not_fixed
```

Edits only ever touch a copy under `runs/<task>-<time>/work/`. The testbench cannot be edited,
paths outside the workspace are refused, and `old` text must match exactly once.

## Quick start (no API key)

Needs Python 3.11+ and Icarus Verilog (`sudo apt install iverilog`, or set `SIMFIX_IVERILOG_DIR`).

```bash
pip install -r requirements.txt
cd app
python -m simfix tasks
python -m simfix run all --provider mock --yes      # scripted stand-in model, 6/6 fixed
python -m pytest -q ../tests                       # 35 tests: unit + end-to-end through the real runtime
python ../probes/run_probes.py                     # building-block probes -> probes/probe_results.json
```

`--provider mock` starts `simfix/mock_llm.py`, an OpenAI-compatible server that follows a fixed script
and takes each patch from the task's `task.json`. It is **not an AI**. It exists so the tests can drive
the real OpenMinion runtime (policy gate, tools, sessions, structured output) without a key.

## Real model run

```bash
export GEMINI_API_KEY=...          # free Google AI Studio key; or GROQ_API_KEY, CORTENSOR_API_KEY, ...
python -m simfix run gray_code --provider gemini        # asks y/N before each patch
python -m simfix run all --provider groq --yes
python -m simfix run all --provider cortensor-portal --model oss-20b
python -m simfix doctor --provider gemini                # openminion doctor on this config
```

Providers use OpenMinion's own `setup` presets: `cortensor-portal`, `groq`, `cerebras`, `openrouter`,
`openai`, `ollama`; `gemini` is the `openai` preset pointed at Gemini's OpenAI-compatible endpoint.
Any other OpenAI-compatible endpoint works with `--provider openai --base-url URL --model NAME`.

Free tiers rate-limit, and OpenMinion 0.1.26 retries a failed call only twice. So for real providers
SimFix starts a small local pacer (`simfix/pacer.py`) that spaces requests (Gemini 7 s, Groq 30 s by
default; `--pace SECONDS`, `--pace -1` to turn it off) and waits out HTTP 429 instead of failing.
A run is about 20 model requests, so a task takes a few minutes on a free key. Config and state live in `~/.simfix-cortensor` (OpenMinion requires the config to be
chmod 600; override with `SIMFIX_HOME`). Each run writes `record.json` and `fix.diff` in its run folder.

## Reusable pacer for any OpenMinion agent

The pacer works on its own, without SimFix. Start it in front of any OpenAI-compatible endpoint and
point your agent's `base_url` at it:

```bash
cd app
python -m simfix.pacer --upstream https://api.groq.com/openai/v1 --pace 30 --port 8787
# [pace] set your agent's base_url to http://127.0.0.1:8787
```

It forwards every request unchanged (headers and API key included), keeps at least `--pace` seconds
between requests, and on HTTP 429 waits (honouring `Retry-After`, up to `--max-wait` seconds) and
retries instead of passing the error to the runtime. `tests/test_pacer.py` covers spacing, 429
retry, header forwarding and the standalone command.

## Demo video and results in one command

```bash
export GEMINI_API_KEY=...
bash scripts/record_demo.sh        # type y once when asked
```

It records the terminal while `scripts/demo.sh` runs (no screen recorder), renders `demo/demo.mp4`
with `scripts/render_video.py` (Pillow + ffmpeg; long model waits are shortened, max 5 minutes),
runs the other tasks with the same model, and writes `demo/results.md`.

## Your own design

```bash
python -m simfix new my_bug --dut path/to/design.v --tb path/to/tb.v --spec path/to/spec.md
python -m simfix run my_bug --provider gemini
```

`new` copies the files into a task folder (`dut.v`, `tb.v`, `spec.md`, `task.json`) and runs the
baseline simulation once, so you know right away whether the testbench fails, passes, or prints no
`RESULT:` line. Several modules can share the one design file.

## Why it fits Cortensor

OpenMinion keeps the human gate and the structured report the same whichever backend answers, so the
same command runs on a free hosted key or on Cortensor's decentralized network
(`--provider cortensor-portal`). Finding F7 measures what one fix run costs in model requests
(about 20 requests and 265k JSON characters for 8 tool calls), which is the number to budget for on
a pay-per-inference network.

## Tasks

| Task | Bug |
|---|---|
| gray_code | binary-to-Gray shifts left instead of right |
| sat_add8 | adder wraps instead of saturating at 255 |
| prio_enc | loop order lets the lowest request win |
| bcd_counter | BCD digit wraps at 15, not 9 |
| onehot_check | one-hot check accepts all-zero |
| lfsr8 | LFSR feedback uses the wrong tap |

Each task folder has `dut.v`, a self-checking `tb.v` (prints `MISMATCH ...` and `RESULT: PASS/FAIL`),
`spec.md`, and `task.json`. Add your own by copying that layout.

## Building Blocks Tested

- `Agent`, `@tool` with `min_scope="READ_ONLY"` for reads and the default write classification for
  `propose_patch`, so the action policy asks before every edit.
- `approval_callback` on `Agent.run` for the human gate (`--yes` / `--deny` for scripted runs).
- `session_id` per run; `output_type` (pydantic) for the report and the reviewer verdict.
- A second `Agent` as reviewer (see F4 for why not `subagent()`), `openminion setup`, `openminion doctor`.

| Building block | What we saw (details in [probes/FINDINGS.md](probes/FINDINGS.md)) |
|---|---|
| `@tool` + action policy + `approval_callback` | READ_ONLY tools run freely; default tools stop for confirmation and the callback gets the real arguments. Works as documented. |
| `output_type` | The schema is never sent to the model, only validated afterwards (F1). |
| Repeat-call guard | Blocks re-running a state-dependent tool with identical arguments, because only built-in file tools reset it (F2; no upstream issue yet, draft in `probes/bug-report-draft-F2.md`). |
| `submit_output` normalization | JSON-looking `str` fields are decoded into objects, which breaks bare-JSON final answers. Bug with a one-line fix (F3); also open upstream as #1050 and #1087. |
| `subagent()` | With its own tools it can't run inside a parent tool (F4). |
| Confirmation flow | A denial ends the turn (F5); with no callback the prompt comes back as `result.text` (F6). |
| Cost | One fix run: 8 tool calls, 20 model requests, about 265k JSON characters (F7). |
| Closure judge | Under budget it dropped the newest evidence, including the final PASS (F8). |
| Config / doctor | Config must stay chmod 600 (F9); doctor 23 OK / 3 WARN / 0 FAIL. |

All of it reproduces with `python probes/run_probes.py` (raw data in `probes/probe_results.json`).
Which findings are already known upstream, and which are not, is listed in `probes/FINDINGS.md` ("Upstream status").

## What We Learned

- **Verify outside the agent.** A harness-side re-simulation made runtime failures (F2, F8) visible
  instead of silently trusted.
- **Approval gating is the strongest piece for code-editing agents.** One decorator default gives a
  real human checkpoint with the exact arguments.
- **Structured output needs care on 0.1.26.** State the JSON shape in the instructions and prefix the
  JSON (F1, F3).
- **Budget per run, not per tool call.** Auxiliary calls more than double the request count (F7), and
  free tiers need pacing, which is why the pacer exists.
- **Tools that read changing state need a varying argument,** or the repeat guard swallows them (F2).

## Limits

- Results with the mock prove the plumbing, not the debugging skill. Model quality shows only in a
  real-provider run.
- One design file per task (several modules may share it); testbenches must print a `RESULT:` line.
- Tested on Linux with OpenMinion 0.1.26 and Icarus Verilog 12.0. On Windows use WSL.

## License

MIT, see [LICENSE](LICENSE).
