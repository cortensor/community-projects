# What We Learned — PR Saring (OpenMinion 0.1.24)

Honest notes from building with the OpenMinion SDK. The good, the rough,
and the bugs we hit.

## What worked well

1. **The tool model is the star.** `@tool(min_scope=..., idempotent=...)`
   plus `dangerous=True` is a genuinely good design: read tools run
   without friction, write tools always ask. Our publisher agent — one
   dangerous tool, forced, human-approved — is the cleanest demo of the
   permission system we could build.
2. **Forced tools + pydantic = reliable structured output.** Making
   `submit_review` a forced tool whose single argument is a pydantic
   model gives us a validated verdict every run, even from small
   free-tier models. `Literal` enums reject bad verdicts at validation
   time instead of at judging time.
3. **Sessions are simple and useful.** One `session_id` per PR means a
   re-review continues the conversation instead of re-reading everything.
4. **Custom OpenAI-compatible providers are flexible.** The same config
   drives Pollinations, GitHub Models, a local server and OpenRouter by
   changing three fields.

## Rough edges and bugs

### 1. httpx breaks on bracketed IPv6 entries in `no_proxy`
**Symptom:** every model request failed with
`InvalidURL: Invalid port: ':1]'`.
**Cause:** the VM's `no_proxy` contains bracketed IPv6 ranges; httpx
mis-parses them when building the proxy URL.
**Workaround:** unset `no_proxy`/`NO_PROXY` before running (done in
`run.sh` and in `cli.py`). Model requests go through the egress proxy
either way.
**Ask:** httpx (or the SDK's client setup) should tolerate bracketed
IPv6 in `no_proxy`, or the SDK should set `trust_env=False` by default.

### 2. `setup --provider custom-openai-compatible` writes a different config shape
`setup --provider openai` writes a config the agent can use directly.
The custom-provider path writes `provider_config_overrides` but no
`model_connections`, and the agent then cannot find its model. We
generate `agents.json` ourselves (see `config.py`) with both sections.
**Ask:** one canonical config shape for all providers, or a warning
when the model connection is missing.

### 3. The API key in `agents.json` is ignored for the custom provider
The key must come from the env var named in `api_key_env` at run time.
A key placed in the JSON `api_key` field silently does nothing, which
looks like an auth failure. We keep keys in env only — which is also
the secure choice — but the silent ignore is a trap.
**Ask:** warn when `api_key` is set but `api_key_env` is used instead.

### 4. The approval prompt appears twice
The SDK prints its own "Permission required" box *and* calls the
approval callback, so an interactive run shows two prompts for one
decision. Cosmetic, but confusing on a demo recording.
**Ask:** let the callback own the prompt, or make the built-in box
opt-out.

### 5. The memory extractor adds one model call per turn
The first request of every turn runs a memory-extraction pass. For a
read-heavy review workflow that is noticeable latency (and tokens) on
slow free-tier endpoints, for memory we already keep in `memory.json`.
**Ask:** a config flag to disable the extractor per agent.

### 6. No way to list or prune sessions
Session files accumulate under `~/.openminion/sessions/` with no CLI
to list or clean them. We set `OPENMINION_HOME` to the project dir so
they stay git-ignored and visible.

### 7. `result.stats` has no tool-call count
Tokens and duration are reported, but not how many tool calls a run
made. We count calls ourselves for the run record.

### 8. `Agent.run()` from Python fails the inbound-authenticity check
**Symptom (1 Dec):** `RuntimeError: inbound authenticity denied
(reason=invalid_channel, mode=warn)` before any model call.
**Cause:** the gateway's channel-authenticity policy requires a
non-empty channel; the `openminion run` CLI passes `"console"`, but the
Python `Agent` API never sets a channel and the agent profile's
`default_channel` defaults to `""`.
**Fix:** `"default_channel": "console"` in the agent profile
(`config.py`). **Trap:** sessions created by the failed runs are
poisoned with channel `""` — resuming them raises `ValueError` and
the rows must be deleted from `.openminion/state/openminion.db`
(`sessions` + `messages` + `events`) by hand; there is no SDK command.
**Ask:** the Python API should default the channel to `"console"` like
the CLI does, and the SDK should offer a session-delete command.

### 9. Pollinations anonymous tier: plain requests work, tool calls 402
**Symptom (1 Dec):** a plain chat completion to
`https://text.pollinations.ai/openai` returns 200, but the same request
with a `tools` array returns HTTP 402 "Free limit reached: 100 replies
a day per IP" — at the same minute, when plain requests still succeed.
So the anonymous tier's tool-calling bucket is separate and already
spent on this shared egress IP (or tool calling needs an API key).
**Consequence:** the agent loop cannot run on the anonymous tier right
now; it needs a keyed provider (OpenRouter free key is the planned
path — the Go-Live Gate entry used `nvidia/nemotron-3-ultra-550b-a55b:free`
with this SDK) or a retry after the 00:00 UTC reset.
**Ask (Pollinations, not the SDK):** the 402 message should say when
*tool* calls are the limited thing.

### 10. freeopenaiapikey.com refuses everything
The keyless endpoint `https://api.freeopenaiapikey.com/v1` lists a
`free-ai` model, but every chat completion — even "Say OK." — returns
HTTP 403 with a bogus child-safety error. Unusable and untrustworthy;
not used.

## Environment lessons (not SDK bugs)

- **Free model tiers are the real bottleneck.** Pollinations' anonymous
  tier answers plain requests but returns 402 for tool-calling
  requests on this shared IP; GitHub Models' inference host is
  unreachable from this egress proxy (canned `OK` for every path);
  freeopenaiapikey.com refuses even "Say OK." with a bogus 403; a local
  0.5B model needs a ~400 MB download the proxy serves at a crawl and
  ~1 GB RAM this VM does not have. A free OpenRouter key is the
  reliable path for the demo — see README.
- **Small models need the diff capped.** A 12,000-char diff cap keeps
  free-tier models inside their context and keeps runs fast; the report
  says when truncation happened.

## What we would build next

- Native SDK `handoffs` between investigator and publisher instead of
  CLI orchestration.
- A `--watch` mode: poll a repo for new PRs and review them as they land.
- A second model connection (a cheap "checker" model) that re-validates
  the verdict before posting.
