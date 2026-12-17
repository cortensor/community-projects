# What We Learned – Feedback for OpenMinion / Cortensor

| Priority | Area | Observation | Suggested Improvement |
|----------|------|-------------|------------------------|
| **1** | **Turn timeout defaults** | Default 90 s is insufficient for free models (average 60‑240 s per turn). | Raise default `timeout_seconds` to 180 s or make it auto‑scale based on provider latency hints. |
| **2** | **Closure‑judge transparency** | When the closure judge fails, the SDK only reports “unverified” without the underlying model message. | Expose the raw judge response (e.g., `judge_error`) to the user and allow a fallback (skip judge, continue). |
| **3** | **`task_update` leakage** | Occasionally the model returns internal JSON (`task_update`) instead of the declared schema, causing validation failures. | Add a post‑processing filter that strips `task_update` wrappers before schema validation, or document this edge case. |
| **4** | **`NO_PROXY` parsing** | Bracketed IPv6 entries (`[::1]`) break provider URL construction. | Normalize `NO_PROXY` entries by stripping brackets or reject malformed entries with a clear error. |
| **5** | **Per‑turn latency & cost visibility** | Users have to infer latency from runtime; no built‑in metrics. | Provide optional telemetry (`--log-metrics`) that reports per‑turn duration, token usage, and estimated cost. |
| **6** | **Tool permission model** | Dangerous tools require manual approval callbacks; placement confusion (must be on `Agent.run`). | Clarify in SDK docs that `approval_callback` belongs to the `run` call, not the `Agent` constructor. Add a helper decorator `@requires_approval` to reduce boilerplate. |
| **7** | **Provider‑specific failure modes** | Gemini’s closure judge often returns “unavailable”; Groq returns generic safety errors. | Document known provider quirks in the SDK README and suggest alternative providers for critical workflows. |
| **8** | **Batch vs. per‑issue prompting** | A single giant prompt with all issues fails on free models (brain loop overload). | Recommend per‑item turns as default pattern; provide a utility to split large batches automatically. |
| **9** | **Memory diff utilities** | Current diff is a raw JSON diff; no human‑readable summary. | Add a helper `render_memory_diff(diff)` that produces a concise markdown table. |
| **10** | **Testing tools on free tiers** | Many tools (e.g., `fetch_issues`) are unreliable on free tiers, leading to flaky demos. | Offer a `--tools-proof` flag (already present) and promote offline fixtures for CI. |

These suggestions are prioritized based on impact observed during the Hackathon runs (Dec 2026). Implementing them would make OpenMinion more robust for batch‑oriented agent pipelines like `issue‑triage‑board`.
