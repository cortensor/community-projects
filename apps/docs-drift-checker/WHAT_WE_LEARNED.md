# What we learned


1. **A run should say whether it did the work.** Findings 1, 7 and 9 all end the same way: the run
   looks completed, but no tool ran or a guardrail replied. A `result.status` (for example
   `completed`, `clarify`, `guardrail_stopped`) plus the list of tool calls made would let an app
   tell a real answer from a canned one without reading the reply text. We had to check for a
   written report file instead.
2. **`output_type` should send the schema to the model**, or the docs should say it only parses
   (#853). Putting the format in `instructions` has a cost (finding 9), so the SDK is the right owner.
3. **Typed, retryable provider errors.** 429 is `RATE_LIMITED`, but 503 and timeouts are a generic
   `PROVIDER_ERROR` (finding 8). One `retryable` flag on `ProviderError` would remove string matching.
4. **Show callback signatures in the getting-started docs**, and let callback exceptions reach the
   caller (#852).
5. **Document that follow-ups need `thread_id`** (finding 10), and put `thread_id` on
   `AgentOutputValidationError` so a failed parse can still be continued.

What worked well: the `@tool(min_scope="READ_ONLY", idempotent=True)` / `@tool()` split made the
safety model easy, and telemetry (`brain.entry`, `brain.task_context.rejected`) was enough to find
root causes without reading SDK source.
