# What We Learned — MinionQA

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
