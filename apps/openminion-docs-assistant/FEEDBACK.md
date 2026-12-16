# Feedback — Building Blocks Tested & What We Learned

Project: OpenMinion Docs Assistant (`openminion==0.1.25`, Python 3.12).
Tested on a local Linux VM and on an InstaBox cloud box (4 vCPU / 8 GiB)
with a local Ollama model (`qwen2.5:3b`).

## Building Blocks Tested

| Building block | Used | Result |
| --- | --- | --- |
| Agent execution (`Agent`, `run`) | Yes | Works. Lazy runtime creation, clean close on `with` exit. |
| Decorated tools (`@tool`) | Yes | Works. Four tools: `search_docs`, `read_doc`, `list_docs`, `save_answer`. |
| Scopes & idempotency (`min_scope`, `idempotent`) | Yes | Works. Read tools are `READ_ONLY` + idempotent; the write tool is `WRITE`, not idempotent. |
| Sessions (`session_id`) | Yes | Partially. Sessions persist across runs (the quickstart session kept its history between runs); the four-question demo has not yet completed end to end in one session — see finding 9. |
| Structured output (`output_type`, Pydantic) | Yes | Verified only through the echo provider: its non-JSON reply correctly raises `AgentOutputValidationError` and keeps the raw text. No successful real-model structured-output run yet — blocked by finding 9. |
| Approvals (`approval_callback`) | Yes | Works. Callback receives `(tool_name, args, approval_id)` and returns a bool; the CLI prints the exact request and asks the operator. |
| Per-run timeout (`timeout_seconds`) | Yes | Set to 180 s per run. |
| Provider configuration (`setup`, presets, env keys) | Yes | Works. `openminion setup --provider ollama --model qwen2.5:3b --no-chat` with `OPENMINION_HOME` (the CLI flag is `--home-root`) for an isolated config. Note the CLI has no `--home` flag: `openminion --home DIR` is rejected as an unknown subcommand. |
| Echo provider (credential-free check) | Yes | Works for wiring only: proves config, storage, and the local runtime. It cannot prove model-selected tool use. |
| Streaming (`run_stream`) | No | Not needed for this project. |
| Handoffs / subagents | No | Not needed for this project. |
| Cortensor Portal / Gemma4 | No | No access; per the rules, participants without access are not penalized. |

## What We Learned

1. **The docs page and the DoraHacks page disagree on the deadline.**
   The Cortensor docs page (last updated 2026-10-07) lists the submission
   deadline as TBD and says the submission repository URL "will be added
   before kickoff". The DoraHacks page gives the build period as Oct 16 –
   Dec 18, 2026 (Pacific Time) and the event window ends Dec 19, 2026
   07:59 UTC, i.e. Dec 19 15:59 Beijing time. Builders have to reconcile
   two sources; the docs page should carry the same dates as DoraHacks.
2. **The submission repository URL is not published in the docs.**
   Both the docs page and the DoraHacks page say the dedicated Hackathon
   #5 repository URL "will be added before kickoff", but kickoff was Oct 16
   and no URL is visible on either page. We prepared the submission
   materials (public repo, README, demo video) and will file the PR once
   the repository is announced or the DoraHacks BUIDL flow is confirmed.
3. **The approval-callback signature is only visible in source.**
   The quickstart shows the `thread_id` resume flow, but the
   `approval_callback(tool_name, args, approval_id) -> bool` form used by
   `run()` is not spelled out in the quickstart. We confirmed it from the
   installed package (`openminion/api/agent.py`). One line in the docs
   would save every builder a source dive.
4. **The default config location is the working directory.**
   Without `--home`/`OPENMINION_HOME`, the runtime looks for
   `./.openminion/agents.json` next to where you run. That is reasonable
   for project-scoped config, but it surprised us during the wiring check:
   `config init` in an isolated home and the app in the project directory
   do not see each other unless the home is passed through.
5. **Echo is a wiring check, not a demo.**
   The echo provider proves configuration, storage, and the local runtime,
   but its reply is a fixed string, so it cannot validate structured
   output and cannot prove the model chose a tool. Every real demo still
   needs a model backend.
6. **A small local model does NOT reliably run the demo — corrected.**
   An earlier draft of this note claimed `qwen2.5:3b` runs the four demo
   questions end to end. That was wrong: it was based on one successful
   quickstart call, not on the demo. The full demo timed out on question 1
   at the 180 s limit, and four further real-model attempts (details in
   finding 9) all failed. Do not take a single lucky tool call as proof
   that a small model can carry the demo.
7. **The Ollama provider defaults to text-based tool calling.**
   `providers.ollama.tool_call_strategy` defaults to `"fallback"`, while
   OpenAI/OpenRouter/Groq default to `"hybrid"` and Anthropic to
   `"native"`. With `"fallback"` no native `tools` are sent to Ollama and
   a small model cannot follow the text format — our first demo run failed
   exactly this way (the model answered from its own knowledge, made no
   tool call, and JSON validation failed). Setting the strategy to
   `"native"` in `agents.json` fixed the quickstart example. The Ollama
   preset should default to `"native"` for models that support it, or at
   least warn when `"fallback"` is in effect.
8. **Every tool-call response must carry a `task_update` sidecar.**
   The runtime injects a `task_update` field into every tool schema: the
   model must include exactly one per response, with `operation`,
   `objective`, `expected_revision` matching the current revision, and
   `user_quote` copied verbatim from the latest user input. This is a
   heavy instruction-following burden and it is the binding constraint
   for local-model demos — see finding 9. It is not documented in the
   quickstart; we found it by reading the installed package
   (`modules/brain/loop/context/task_context.py`).
9. **Local small models fail the `task_update` contract unreliably.**
   Score so far, all with `tool_call_strategy: "native"` on a 4 vCPU /
   8 GiB box: 1 success in 5 attempts. The one success was the trivial
   quickstart `lookup_order` call with `qwen2.5:3b` (one forced tool, one
   parameter). Failures: the docs-agent question with `qwen2.5:3b`
   (memory on and off — the memory setting made no difference), the
   quickstart with `llama3.1:8b` (twice, memory on and off), and the
   docs-agent question in plain mode with `llama3.1:8b` in a fresh
   session. Every failure ends the same way: the runtime rejects the
   response as an invalid/missing task update and returns
   "I could not safely update the task conditions. Please restate the
   current task and its required conditions." A bigger local model does
   not fix it; a capable hosted model is the reliable path for the demo.
10. **The memory extractor turn doubles the per-turn model cost.**
    With `runtime.memory_enabled` on, the runtime runs an extra LLM call
    per turn (memory extraction) before the agent turn. On a CPU-only box
    that made the 180 s per-run timeout too tight for the first demo
    question. Turning memory off did not cause or cure the `task_update`
    failures (finding 9), but for local CPU runs a 300 s timeout and
    memory off are the practical settings.
