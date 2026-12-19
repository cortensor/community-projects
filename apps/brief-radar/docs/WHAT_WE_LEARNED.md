# What We Learned

Hard-won, evidence-backed notes from building BriefRadar on OpenMinion
0.1.20 with fully local models. Every claim below was reproduced or
observed in a captured run/session event log on a shared 1.5-vCPU,
6 GB RAM VM (no GPU). Cortensor's own inference network exists precisely
because hardware like this is the reality for many builders.

## 1. The environment bites before the SDK does

Our sandbox exports a `NO_PROXY` list containing bracketed IPv6 entries.
httpx (`trust_env=True`) then fails *every* provider request with
`InvalidURL: Invalid port: ':1]'` — reproduced in pure httpx, independent
of OpenMinion. The SDK surfaces it only as a generic provider error, which
sent us debugging the model first. Fix: export a clean
`NO_PROXY=127.0.0.1,localhost` (removing it entirely routes localhost
through the proxy and also fails). **Suggestion:** sanitize malformed
`NO_PROXY` entries, or include the underlying httpx error in the provider
error message.

## 2. Stock timeouts assume a hosted model

Defaults: 60 s per provider request, 90 s per chat turn. A local 1.5B
model on CPU needs ~5–25 minutes *per call* under contention, so every
stock-config turn dies on timeouts before any model behaviour is visible.
Raising all four timeouts (provider 1200 s; chat/brain/gateway turn
7200 s) is the **only** config change in our final, working setup
(`setup_local.sh`).

## 3. Do not "trim" the runtime to make it faster

We tried: memory off, `validate` plugin off, `tool_call_strategy="native"`,
complex-request planning off, single-process mode, fact extraction off.
Result: every turn was replaced by *"I could not safely update the task
conditions. Please restate the current task and its required conditions."*
with `tool_calls=0`, and the follow-up turn hallucinated an answer. The
brain loop's entry step (`modules/brain/loop/context/task_entry.py`)
requires a valid `task_update` structure in the model's response; the
trimmed pipeline stopped producing it. The stock pipeline with the
default `fallback` tool strategy is what actually executes tools here.
**Suggestion:** document which knobs are load-bearing for the brain
loop, or fail loudly at startup when a combination disables a required
stage.

## 4. Args models are `extra="forbid"` — small models leak envelope fields

Measured live failure: both `collect_research` calls in one run failed
validation because the model added `task='produce research brief'` and
`additionalProperties=False` to the call (the runtime's own envelope
vocabulary leaking into tool arguments). An earlier identical call
succeeded only because that attempt happened to emit clean `{}` args.
Fix from the tool author's side: declare the envelope fields as optional
parameters on every tool (`task: str = ""`,
`additionalProperties: bool = False`) and ignore them. `**kwargs` does
*not* work — the decorator excludes variadics from the args model
(`tools/decorator.py::_exposed_parameters`). We added a regression test
that validates the exact junk payload against every tool's args model.
**Suggestion:** consider stripping known envelope keys before validation,
or an `extra="ignore"` option for tool args.

## 5. Match the workflow to the model's real ceiling

Measured capability ladder on this hardware:

- **qwen2.5:0.5b** — fast (fact extraction < 1 min vs 5–21 min), executes
  tools, but in the act phase it re-issued the identical tool call until
  the runtime's repeated-call guard stopped the turn. Good guard; model
  too weak for multi-step agency.
- **qwen2.5:1.5b, model authors the write** — collected data correctly,
  then *claimed in its final answer* that it had saved a brief it never
  wrote; the closure gate even "repaired" the answer into fluent prose.
  Asking a small model to emit a large structured argument (a whole
  markdown file as a tool parameter) is the step that breaks.
- **qwen2.5:1.5b, tool renders the content** — the design that works:
  batch all reads into one tool call (each extra LLM round trip re-sends
  a multi-thousand-token prompt; prompt processing is the dominant
  cost), make the write a one-argument call, render the artifact
  tool-side from the collected data so no number in it is
  model-generated, and return the artifact text as the tool result.
- **Follow-up questions** — a memory-only follow-up failed even with the
  brief in context: turn 2 ran on ~4,096 input tokens (the context is
  summarised between turns; the table was gone) and the model invented
  an answer ("'cortensor/brief-radar', 40,000 stars"). Grounding the
  follow-up in a fresh tool call makes it verifiable — and the call
  itself must be *forced*: unforced, the same model answered a
  verification prompt by narrating its plan ("I will start by fetching
  the star count…") and the turn closed with `tool_calls: 0`. Final
  pattern: a second `Agent` handle on the same session with
  `forced_tools=["fetch_github_repo"]`.
- **…and sometimes the model does not act at all.** In a later run
  (session `...0400`), *both* turns returned `run_state=completed`
  with `tool_calls: 0`: turn 1 narrated its plan ("we will call the
  `collect_research` tool…") and turn 2 delegated the fetch back to
  the operator ("Please fetch the data from GitHub"). `forced_tools`
  constrains requests once the tool phase is entered; it cannot force
  a turn to enter it. **Operational lesson: never trust
  `run_state=completed` — assert the side effects** (`stats.tool_calls
  ≥ 1`, the artifact file actually rewritten). Our first runner script
  accepted the 0400 run as "done" because a stale brief from the
  previous run was still on disk; the script now checks the brief's
  mtime and the turn stats before declaring completion.

## 6. One "turn" is many LLM calls — budget for it

BriefRadar's turn 1 (successful run): **10 LLM calls, 28,016 input
tokens, 1,115 output tokens, 27m28s** — fact extraction, interpret/
clarify, tool iterations, closure gate, summary updates. Anyone
deploying OpenMinion on local inference should expect this multiplier
and size timeouts/context accordingly. The per-turn `stats` dict on
`AgentRunResult` made this visible; more of this introspection in the
docs would help.

## 7. Infrastructure reality: make runs resumable

The sandbox VM was replaced **six times in one night**, killing every
process each time. What saved the run: all SDK state lives under
`OPENMINION_HOME` on persistent disk, sessions resume by id
(`goal.resume_context.loaded`), and Ollama + models were installed
under `$HOME`. We wrapped the agent in a systemd user service
(`run_brief_service.sh`) that restarts Ollama, re-warms the model,
and resumes the pinned session until the completion marker exists.
(Ollama side note: `ollama pull` fails through this proxy with a TLS
error; importing the official GGUF files with `ollama create` works.
And `/tmp` here is a 512 MB tmpfs — never download models there.)

## What we would tell the next builder

Start from the stock pipeline, raise the timeouts, keep the model at
1.5B-class or better for multi-step work, design tools so the model's
hardest call is a small one, and read the session event store — it is
an excellent debugging surface that deserves to be in the quickstart.
