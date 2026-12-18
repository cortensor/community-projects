# What We Learned

Two kinds of lessons: feedback for the OpenMinion team, and what building a legal-text agent taught us. Finding IDs point to [`sdk-findings/FINDINGS.md`](sdk-findings/FINDINGS.md).

## Product feedback for OpenMinion

### 1. Text outside English is a blind spot, and it fails silently

When we searched the tracker on 17 Dec (428 issues), one mentioned cp1252 (#940, console output) and none covered fetch decoding or non-English confirmation answers. We hit two new bugs there in two days, both confirmed:

- **Fetch.** planalto.gov.br, which hosts every Brazilian federal law, serves windows-1252 with no charset in the header. `web.fetch` decodes it as UTF-8 with `errors="replace"`, so "Presidência da República" reaches the model as "Presid�ncia da Rep�blica" and the stored artifact is corrupted for good (F05, #1247).
- **Confirmation.** A user who answers a confirmation with "sim" (or even "ok" or "approve") loses the pending write. The reply is then treated as a new task (F11, #1248).

Neither raised an error. **Suggestion:** a small CI fixture with legacy-encoded HTML and non-English confirmation answers. Both bugs would have failed it on the first run.

### 2. An unclear confirmation should re-ask, not drop the action

The feasibility and continuation paths already re-ask when the answer is unclear. The confirmation path clears `pending_confirmation_command` instead. Any answer the parser does not expect then loses the user's work without telling them. This is independent of language.

### 3. The canned refusal needs a machine-readable reason

"I could not safely update the task conditions" ended 10 of the 20 runs in our first pass, before any tool call (F12). It hit English, Portuguese and Spanish prompts at similar rates. To retry, we match that sentence in `result.text`, which breaks the day the wording changes. **Suggestion:** put a reason code in `metadata` (for example `refusal_reason="task_conditions"`) so apps can retry on a field.

### 4. Type the run metadata

`tool_calls_count` and `llm_calls_count` come back as strings. Our retry check `not md["tool_calls_count"]` was always False because `"0"` is truthy, so a whole run went by without the retries we thought we had (F13). `metadata["model"]` reports `brain-orchestrator` rather than the provider model (F01). Typed fields, or at least ints for counters, would have caught both.

### 5. Document what satisfies the freshness gate

A question about whether a law is still in force triggers an exact-date requirement. A `@tool` that returns a plain `str` with "28 de junho de 2024" in it never satisfies it, because the check looks for dict keys like `retrieved_at` (F07). The SDK's own `tool_agent.py` example returns a `str`. We worked around it by returning dicts, but a builder following the example gets "Missing exact-date evidence" with no hint why.

### 6. The fetch preview hides how much was cut

A 62,000-character law page reaches the model as a 1,217-character preview. The only sign is `TRUNCATED_PREVIEW` in `data.warnings`, and the content itself has no marker (F06). For legal text that is how a model ends up confidently answering from the first two articles.

### 7. Budget calls per turn

One-line hello: 2 LLM calls and 13,048 input tokens. One read-only tool call: 5 LLM calls. One approved write: 6. A single pass of lexwatch over 20 flags took about 150 calls. On Gemini's free tier (500 requests per model per day) that leaves room for a daily run, but not for a day of debugging: we used up the quota on 17 Dec. **Suggestion:** a documented low-call mode for single-tool agents (skip reflect), or a per-run call budget the SDK enforces.

## What building lexwatch taught us

1. **Keep the deterministic work out of the model.** Fetching, decoding, parsing articles and diffing them is plain Python in `check.py`. The model sees 20 flags, not 682 articles, and only decides whether the guide's sentence still holds.
2. **Put the guards in the write tool.** The model once queued `still_correct` for an article it never found and once wrote a step id with a typo. Prompt instructions did not stop either. Refusing inside `queue_review` did: in run 4 the agent tried `still_correct`, got the refusal, and queued `check`.
3. **"Amended" is not "in force".** In run 1 the agent marked the MEI guide outdated because LC 238/2026 raised the revenue limit. The tool showed only the act's opening, and the act's art. 10 says the change applies from 1 Jan 2028. Once `amending_act` returned the act's own effects clause (`effective_from`), the agent answered `upcoming`, which is correct. Legal agents need the effective date as a first-class field.
4. **Retry only what is safe to retry.** A refusal that comes after a tool call can re-queue a verdict that already went through (we got 2 duplicates). Retries now happen only when the refusal comes before any tool call, and never on a rate limit.
5. **The approval callback is the right human gate.** It is synchronous, it shows the exact arguments, and the human answers in their own language. That is the path we recommend to anyone building on OpenMinion until #1248 is fixed.
