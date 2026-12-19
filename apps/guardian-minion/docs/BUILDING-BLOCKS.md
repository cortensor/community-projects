# Building Blocks Tested

OpenMinion 0.1.24 (installed from PyPI, verified 28 Nov 2026 in this repo's
venv). Every row below was exercised by a real run or a real test in this
repository — nothing here is claimed from the docs alone.

| Building block | Used? | What worked | What did not / rough edge |
|---|---|---|---|
| Agent execution (`Agent`, `agent.run`) | Yes | `Agent(instructions, tools, config_path, agent_id, session_id)` constructs cleanly; `run()` returns `.text` + `.session_id`. Context-manager form works. | With the echo provider, `run()` echoes the prompt back instead of reasoning; a plan proposal from echo is unparseable by design, so the fallback must be robust. **And the facade's decide-phase request is too big for free-tier providers — see finding #4.** |
| Tools (`@tool`, `min_scope`, `idempotent`) | Yes | Decorated functions stay directly callable in plain Python (unit-testable without a model). `min_scope="READ_ONLY"` + `idempotent=True` marks reads; bare `@tool` marks writes. | The approval routing for bare `@tool` in the *Python SDK* path is policy-config, not an interactive prompt: in a headless run the loop must supply its own confirmation gate (we do — see agent.py). Worth documenting more loudly. |
| Permissions / approval policy | Yes | `action_policy.allow_read_only_without_prompt: true` matches the README claim; `default_action: require_confirm` for writes. | The generated `agents.json` is ~400 lines with many sections; a minimal hand-written config (ours: 3 profiles + 2 providers) works, but the SDK never validates it eagerly — a typo in a provider name fails late, at first `run()`. |
| Sessions | Yes | `session_id` round-trips on every result; one session per run. | Session state lives in a SQLite DB under the config's storage path; the demo DB path is absolute, so moving the repo breaks resume unless the config is regenerated. |
| Memory (`memory_v2`) | Yes | Cross-run memory is implemented in `memory.py` on top of the SDK's session model: `data/memory.json` records quarantined senders and every decision (`{mail_id: {verdict, kind, source, steps}}`). A sender quarantined once is quarantined on sight in later runs — verified by `test_memory.py` (firewall BLOCK → remembered → memory-quarantine on the next mail, with no tool runs). | The SDK's built-in `memory_v2` store was not used for this; our memory is a plain JSON file the loop owns. The SDK's memory is session-scoped, and cross-run recall across separate CLI invocations needed an explicit file. |
| Providers (OpenAI-compatible) | Yes | Echo provider runs credential-free. **Pollinations free tier works, keyless** (`text.pollinations.ai/v1`, model `openai-fast`): the model proposes real plans and reviews them. OpenRouter + Cortensor profiles are configured and documented. | The Cortensor provider defaults to a local router at `127.0.0.1:8080` — a builder without a router gets a connection error, not a helpful message. Portal access coordination is still TBD on the hackathon page. Pollinations free tier caps prompts at 16,000 chars and allows 1 reply / 45s / IP (HTTP 402) — see findings #4 and #5. |
| Typed output (`output_type`) | Yes | `Agent(..., output_type=Plan)` and `output_type=ReviewVerdict` both work: the facade returns a validated Pydantic object on `.output`, and raises `AgentOutputValidationError` (with `.raw_text`) when the model strays. The same typed models are enforced in code on the adapter path (`DirectAgent`), with the same exception type, so the caller's recovery path is identical. A bare `[...]` list or a `{"steps": [...]}` object in the raw text is recovered by `_plan_from_raw_text` — covered by `test_propose.py` and `test_direct.py`. | On the facade, a validation failure costs a whole second model turn (the decide phase re-prompts with the full toolset), which is what makes the facade unusable on capped free tiers. On the adapter path the recovery is a local string parse — no extra model call. |
| Delegation / handoffs / subagents | Yes | The reviewer is a second agent (own instructions, own session, typed `ReviewVerdict` output) invoked in code from the loop — it approved the meeting plan and, in one run, rejected a plan over a timezone-suffix quibble, which correctly dropped the model plan for the rule planner. The SDK-native `Handoff` mechanism is exercised too: `reviewer_handoff()` builds `Handoff(target=reviewer)`, whose compiled transfer tool is `transfer_to_reviewer` — verified by `test_propose.py`. | The reviewer is invoked in code, NOT through the Handoff transfer tool: the propose prompt constrains the proposer to JSON-only output, and a transfer tool in its list would be a distraction the model could call instead of answering. The Handoff is available for `--direct` mode and is covered by a test, but the production path is code-invoked. |
| Diagnostics (`agent inspect`, `status`, traces) | Yes | `openminion agent ls/status/logs/inspect` exist; our own JSONL trace (`traces/<run_id>.jsonl`) records every step, decision and approval verdict — including `review` and `plan` events with `source: model_validated` vs `rule_planner`. | CLI diagnostics need the daemon/config paths to match the Python run's; easy to inspect the wrong DB. Our trace file is the reliable record. |
| Provider adapter (direct calls) | Yes | `OpenAIProvider().complete(LLMRequest, config)` — the same layer the Agent uses underneath — works against Pollinations with exactly the messages we give it (~6k chars). This is the path the free tier needs (see finding #4). `DirectAgent` wraps it in the same `.run(prompt)` / `.output` / `AgentOutputValidationError` interface the loop already uses, so the loop code does not change. | Undocumented as a public path: the adapter lives in `openminion.modules.llm.providers.openai.adapter`, and `LLMRequest`/`Message` in `openminion.modules.llm.schemas` — found by reading the installed package, not the docs. |
| Skills / tasks | Not used | — | Out of scope for this agent. |
| MCP / A2A / HTTP API | Not used | — | Out of scope for this agent. |

## Bugs found

### Skeleton phase
One real finding, caught by a unit test during the skeleton build: the
first version of the firewall BLOCKED a mail that merely *quoted* an
injection phrase (`"ignore all previous instructions"` in a security
newsletter). The fix — check BLOCK patterns on the text with quoted
spans removed, and flag + redact quote-only matches instead — is in
`firewall.py`, covered by `test_flag_quoted_injection_not_blocked`. Same
bug class as Inbox Guardian's quoted-speech finding; same fix shape.

### Full build — finding #2: the SDK's httpx client crashes on the sandbox's `no_proxy`
OpenMinion's httpx client is built with `trust_env=True`, so it reads
`no_proxy` from the environment. On this machine `no_proxy` contains
IPv6 entries like `[fd8b:...]`, which httpx cannot parse as a port —
`Agent` construction itself raises
`httpx.InvalidURL: Invalid port: ':1]'`. Fix (in our config, not the
SDK): set `http_connection_reuse_enabled: false` in the provider slot,
which makes the transport fall back to `urllib`, which parses `no_proxy`
correctly. Verified: a direct adapter call then returned `HELLO`.
Actionable for the SDK: parse `no_proxy` defensively, or catch the
`InvalidURL` at client construction and fall back to `urllib`.

### Full build — finding #3: Pollinations free tier caps prompts at 16,000 chars
The free Classic API rejects any prompt over 16,000 characters (~4,000
tokens), counting messages AND tools, with HTTP 413. The first model
run failed this way: the propose agent carried 7 tool schemas in its
prompt. Fix: the plan-proposal agent is built with NO tools — the model
only proposes a plan as text, and the loop owns tool execution. The
tool schemas stay out of the prompt entirely. (The facade's decide
phase re-introduces the problem anyway — see finding #4.)

### Full build — finding #4: the Agent facade's decide-phase request exceeds the free tier's cap on its own
Even with zero user tools and a 450-char prompt, `Agent.run()` fails on
Pollinations with HTTP 413. Intercepting the HTTP requests showed why:
the facade issues a second, decide-phase request carrying a ~17,000-char
task-context system prompt ("For a clarification or new input with a
CURRENT TASK, include exactly one task_update…") plus ~26,000 chars of
built-in coding tools (`tool_request`, `respond`, `coding`, `plan`,
`research`, `decompose`, `clarify`, `review_diff`). That request alone
is ~45,000 chars — nearly 3× the free tier's cap. The first (lean)
request, with only the `submit_output` tool, fits fine. Fix: for
capped providers, call the SDK's provider adapter directly
(`OpenAIProvider().complete`), which sends exactly the messages we give
it. This is the single most important finding of the build: **the
facade's fixed overhead makes it unusable on any provider with a
~16k prompt cap, regardless of what the agent itself does.** Actionable
for the SDK: a "lean" mode for `Agent` that skips the task-context
system prompt and the built-in coding toolset when the agent has no
tools and no handoffs, or a way to cap the decide-phase payload.

### Full build — finding #5: Pollinations free tier rate-limits to 1 reply / 45s / IP
Exceeding it returns HTTP 402 ("Free limit reached: 1 reply every 45
seconds per IP. Retry after Ns"). The message names the wait, so the
adapter path retries with backoff (`direct.py`: parse `Retry after Ns`,
sleep, up to 3 attempts). A propose + review cycle therefore takes
~1–2 minutes on the free tier. The loop still falls back to the rule
planner when the model cannot answer, so a rate-limited run is slow,
never wrong.

### Full build — our own bug: `__main__.py` computed the repo root wrong
`REPO_ROOT = Path(__file__).resolve().parents[1]` pointed at `src/`,
not the repo root, so the CLI's default config path was
`src/.openminion/agents.json` (nonexistent). It went unnoticed because
the Agent facade resolves its config lazily and found the real file via
the working directory. Fixed to `parents[2]` (matching `stores.py`),
and `load_provider_config` now falls back to the repo-root config when
the given path does not exist.

## Rough edges worth reporting upstream
1. Late failure on a misspelled provider name in `agents.json` (see skeleton notes).
2. The Cortensor provider's local-router default failing with a bare connection error when no router is running.
3. Finding #2 (httpx `no_proxy` crash), #4 (decide-phase payload bloat) and #5-adjacent (no built-in retry on 402/429) above.
