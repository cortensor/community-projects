# Building Blocks Tested — PR Saring (OpenMinion 0.1.24)

What of the OpenMinion SDK this entry actually exercised, and what
happened. Versions: `openminion` **0.1.24**, Python 3.11, Linux.

## Agent execution (`Agent`, `agent.run`)

- **Tested.** Two agents (investigator + publisher) with different tool
  sets, instructions and forced tools, sharing one `session_id` per PR.
  `run()` with a 600 s timeout and an approval callback.
- **Result.** Works — after one config fix (see below). Agent
  construction is clean; `with Agent(...) as agent:` handles session
  persistence. The session name is visible in the state DB and
  re-running the same PR resumes the conversation.
- **Rough edge (found 1 Dec, fixed).** `agent.run()` failed *before any
  model call* with `RuntimeError: inbound authenticity denied
  (reason=invalid_channel, mode=warn)`. Cause: the SDK's inbound
  authenticity check requires a non-empty channel, and the Python
  `Agent` API never sets one — only the `openminion run` CLI sets
  channel `"console"`. Fix: `"default_channel": "console"` in the agent
  profile in `agents.json` (done in `config.py`). Sessions created
  during the failed runs were poisoned with channel `""` and had to be
  deleted from the state DB (`sessions` table) before the same session
  id could be reused — there is no SDK command to do that.
- **Rough edge.** There is no public "did the run use tools / how many
  turns" summary in `result.stats` beyond tokens; we count tool calls
  ourselves in `runs/<...>/run.json`.

## Tools (`@tool`, `min_scope`, `dangerous`, `idempotent`)

- **Tested.** Five read tools (`min_scope="READ_ONLY"`, `idempotent=True`),
  one submit tool (read-only, in-process capture), one write tool
  (`dangerous=True`) that posts a GitHub comment.
- **Result.** Works. Read tools run without a prompt under the default
  policy (`allow_read_only_without_prompt: true`). The dangerous tool is
  always routed to the approval callback — we verified the callback fires
  before the post and that denying it stops the post.
- **Rough edge.** A tool whose single argument is a pydantic model
  (`submit_review(review: PRReview)`) generates a correct JSON schema
  (verified in `tests/test_offline.py` — the schema carries `verdict`,
  `summary`, `checks`, `findings`). But the SDK gives no way to say "this
  tool returns the final answer, so do not ask for approval" except by
  marking it read-only; we therefore keep `submit_review` side-effect
  free (in-process capture only) and let the CLI write the files. That
  split is deliberate and documented in `tools.py`.

## Permissions (approval callback)

- **Tested.** `approval_callback(tool_name, args, approval_id) -> bool`
  with an interactive y/N prompt and a `--auto-approve` mode.
- **Result.** Works. The callback receives the tool name, the full args
  dict and an approval id; returning `False` blocks the call cleanly.
- **Rough edge.** The SDK prints its own "Permission required" box to the
  terminal *in addition to* the callback prompt, so an interactive run
  shows two prompts for one decision. Cosmetic, but confusing in the
  demo video.

## Providers / model connections (custom OpenAI-compatible)

- **Tested.** `openminion setup --provider custom-openai-compatible`
  (config-file path) and a generated `agents.json` with
  `provider_config_overrides` + `model_connections`.
- **Result.** Works once the config is right. The same file drives
  Pollinations, GitHub Models, a local server and OpenRouter by changing
  only `base_url`/`model`/`api_key_env`.
- **Rough edges (see also WHAT_WE_LEARNED.md).**
  1. `setup --provider custom-openai-compatible` writes a *different*
     config shape than the one `setup --provider openai` writes, and the
     two are not interchangeable — the custom one needs
     `model_connections` or the agent cannot find its model.
  2. The SDK reads the API key from the env var named in
     `api_key_env` at *run* time; a key placed in the JSON `api_key`
     field is ignored for the custom provider. We keep keys in env only.
  3. `httpx` fails with `InvalidURL: Invalid port: ':1]'` when
     `no_proxy` contains bracketed IPv6 entries (default on this VM);
     unsetting `no_proxy`/`NO_PROXY` fixes it.

## Structured output (pydantic `output_type` / tool args)

- **Tested.** `PRReview` pydantic model as the argument of the forced
  `submit_review` tool; `Literal` enums for verdict/severity/category
  so invalid values are rejected by validation, not by the model.
- **Result.** Works. The forced tool reliably ends the run with a
  validated verdict, even with small free-tier models.

## Sessions

- **Tested.** `session_id="pr-saring-<owner>-<repo>-pr<N>"` for both
  agents; re-running the same PR resumes the session.
- **Result.** Works. Sessions live in a SQLite DB
  (`<workdir>/.openminion/state/openminion.db`, `sessions` table).
- **Rough edges.** There is no SDK command to list or prune sessions,
  and a session records the channel it was created with: a session
  created by a failed run with an empty channel can never be resumed
  under `"console"` — it raises `ValueError: Session ... belongs to
  channel '', not 'console'`. We had to delete the row (and its
  messages/events) from the DB by hand. We set `OPENMINION_HOME` to
  the project dir so the state stays git-ignored and visible.

## Memory (SDK memory + local memory.json)

- **Tested.** The SDK's built-in memory extractor (first request of every
  turn) plus a local `memory.json` that records past verdicts and is
  recalled through the `recall_past_reviews` tool.
- **Result.** Both work. The SDK memory keeps the verdict in the session;
  the local file lets a *new* session recall older PRs of the same repo.
- **Rough edge.** The memory extractor runs on the first request of
  every turn and adds one model call per turn, even for a read-only
  review — noticeable latency on slow free-tier endpoints.

## Diagnostics (`--verbose`, `result.stats`)

- **Tested.** `--verbose` CLI flag and `result.stats` after a run.
- **Result.** `--verbose` prints the tool-call trace, which is how we
  debugged the provider config. `result.stats` reports tokens and
  duration; tool-call counts are not included (we count them ourselves).

## Not tested

- `Portal` / `Gemma4` (optional for this hackathon, not required).
- The SDK's native `handoffs` between agents — we delegate by running
  two agents from the CLI instead, which is simpler to audit.
- MCP tools (not needed for this workflow).
