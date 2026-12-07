# What We Learned Building on OpenMinion 0.1.25

1. **Silent `HTTP 200` failures happen in real production APIs, not just synthetic tests.**
   During live verification, `https://models.github.ai/inference/chat/completions` returned literal `HTTP 200 text/plain "OK\r\n"` instead of JSON completions. That real-world failure mode is identical to the `silent-failure` scenario `CronProof Minion` catches with deterministic `valid_json_object`, `required_json_keys`, and `freshness_sla` invariants.

2. **TraceVault reverse claim-grounding immediately caught a real bug in our own local mock server.**
   During early integration testing, our deterministic mock OpenAI server failed to recurse into OpenMinion's wrapped tool-result dicts, causing it to emit a fallback `000000000000` receipt prefix and `HTTP None`. TraceVault immediately failed the run with `forward_drops=4, reverse_ungrounded=2`, pinpointing the exact parser bug before we shipped.

3. **Three real upstream bugs found in OpenMinion 0.1.25 by exercising production failure paths:**
   - **#1025 (`fetch.head` `Content-Length` parsing):** Reverse proxies that coalesce duplicate `Content-Length: 116, 116` headers crash `int(...)` inside `_h_head`. Wrapping `fetch.head` as a non-fatal advisory probe preserves full `fetch.get` evidence while surfacing the proxy anomaly.
   - **#1026 (`CortensorProvider._build_completion_prompt` role labeling):** Appending a trailing `tool` or `assistant` message mislabels it as `user:` in completion-mode prompts.
   - **#1027 (`CronScheduler._normalize_result` dict error overwrite):** Returning a structured error dict with `retryable=True` is overwritten as `state="succeeded"` instead of triggering retries; raising typed `CronError(..., retryable=True)` exercises the working retry path cleanly (`attempts=2`).

4. **`CronScheduler` event states & free-tier prompt budgets:**
   - `CronScheduler` emits `cron.run.finished` with `state="finished"` on terminal completion (not `"succeeded"`), so event listeners waiting for completion must include `"finished"`.
   - OpenMinion's default `Agent` attaches its full built-in tool catalog (~20k chars), which exceeds short-context free APIs (e.g. Pollinations' 16,000-char Classic API cap). Routing single-turn compact triage through OpenMinion's native `OpenAIProvider.complete(LLMRequest(...))` keeps prompts around ~1,500 chars while retaining full `CronScheduler`, `tools.fetch`, ProofCron, and TraceVault verification.
