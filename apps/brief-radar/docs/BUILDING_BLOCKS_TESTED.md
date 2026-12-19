# Building Blocks Tested

Every OpenMinion 0.1 (installed: **0.1.20**) building block BriefRadar
exercises, and what happened when we did. Evidence: the captured runs in
`examples/sample-run.txt` plus the SDK's own session event store
(`.openminion/state/brain/sessions.db`, tables `turns` / `session_events`)
which we read directly throughout development.

| Building block | How BriefRadar uses it | Result |
|---|---|---|
| `Agent` facade (`openminion.Agent`) | One agent, context manager, `instructions` + `tools` + `forced_tools` + `session_id` | ✅ Works as documented |
| `agent.run(prompt, approval_callback=...)` | Two runs in one session (research+save, then verification) | ✅ `AgentRunResult` carries `text`, `run_state`, `session_id`, `stats` (tokens, llm_calls, tool_calls, duration) |
| `@tool(min_scope="READ_ONLY", idempotent=True)` | `collect_research`, `read_watchlist`, `fetch_github_repo`, `fetch_hackernews_top` | ✅ Executed without approval prompts; calls visible as `tool.request` → `tool.call.completed` events |
| `@tool(dangerous=True)` | `save_brief` (filesystem write) | ✅ Blocked until the approval callback answered; the transcript shows `[approval] tool=save_brief ... -> APPROVED` before the file appeared |
| `approval_callback(tool_name, args, approval_id)` | Policy: approve only `save_brief`, deny anything else | ✅ Fired once per dangerous call (twice in the sample run — the loop re-collected and re-saved); unit-tested both branches |
| `forced_tools=["collect_research"]` | Guarantee a real first tool call on turn 1 (pattern copied from the official `examples/sdk/tool_agent.py`) | ⚠️ Works when the turn enters the tool phase — every healthy run produced the forced call first. But a turn can also complete *without* entering the tool phase at all (session `...0400`: both turns `run_state=completed`, `tool_calls: 0`, pure narration) — assert side effects, never trust `run_state` alone |
| Sessions (`session_id`) | Same id across both turns; also across *process restarts* | ✅ Turn 2 ran in the same conversation; after the host VM was replaced mid-turn, a new process resumed the same session (`goal.resume_context.loaded`) and continued |
| Provider preset / setup CLI | `openminion setup --provider ollama --model qwen2.5:1.5b --no-chat`, project-local state via `OPENMINION_HOME` | ✅ Zero API keys; config in `.openminion/agents.json` |
| `ProviderError` handling | `main()` catches it and exits non-zero | ✅ Surfaced cleanly during early environment failures |
| Runtime loop guard | (not ours — the SDK's) | ✅ When the 0.5B model kept re-issuing the identical tool call, the runtime stopped the turn with `[act] repeated identical tool calls detected without reaching a final answer` instead of looping forever |
| Closure gate / context manifests | (runtime internals, observed via events) | ⚠️ A turn is much more than one LLM call: measured turn 1 = **10 LLM calls / 28,016 input tokens / 27m28s** in one run and **20 calls / 58,134 tokens / ~68 min** in another (heavier contention), both completing successfully. `context.manifest.validation_failed` appeared in three otherwise successful turns; the turns still completed |

## The run that produced the sample artifacts

Session `brief-radar-20261114-0330`, stock pipeline, `qwen2.5:1.5b`
(the transcript in `examples/sample-run.txt` and the brief in
`examples/sample-brief.md` are this run's real output):

- Turn 1: `collect_research` → real GitHub data (`ollama/ollama`
  186,903 stars at capture time) **and** real Hacker News top stories
  (the retrying HTTP helper got through the proxy this time) →
  `save_brief` approved → `briefs/latest.md` written. The loop then
  re-ran collect + save once more, refreshing the brief (final:
  1,026 bytes; e.g. HN scores updated in place). Totals:
  `run_state=completed`, llm_calls=20, tool_errors=0, 58,134 input
  tokens, 4,109 s (~68 min on the contended VM).
- Turn 2 (same session): the model *narrated* the verification
  ("I will start by fetching…") and the turn closed with
  `tool_calls: 0` — the failure that motivated the forced-tool
  verifier handle now in the code, and the broader lesson written up
  in `WHAT_WE_LEARNED.md` §5 (including a later run where both turns
  completed with zero tool calls: assert side effects, never trust
  `run_state` alone).
- An earlier run (`...0305`) shows the complementary failure mode:
  its HN leg timed out through the sandbox proxy and the brief
  recorded the error inline instead of failing — per-source error
  isolation working as designed.
