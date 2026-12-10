# Building Blocks Tested

OpenMinion 0.1.25, Python SDK, local Ollama provider. "Evidence" points to
files in `evidence/` produced by the demo runs.

| Building block | How paperclerk uses it | Result |
| --- | --- | --- |
| Agent execution (`openminion.Agent`, `run`) | one bounded turn per document, one filing turn per batch | Works. Respond-path turns 38-54 s on CPU (2 provider calls); act-path turns several minutes (WHAT_WE_LEARNED 5) |
| Models / provider (`ollama`) | `qwen3:4b-instruct` CPU variant through the built-in Ollama preset | Works after two config changes (WHAT_WE_LEARNED 1, 3) |
| Structured output (`output_type=DocCard`) | category, sender, date, amount, action, verbatim quote | Works; one prose reply on a small model, fixed by prompt wording and one same-session retry |
| Tools (`@openminion.tool`) | `file_document(file_name, category)` | Works; tool argument validation and refusals are ours |
| Permissions / action policy | `file_document` has no `min_scope` -> classified as a write -> confirmation required | Works: every call reached the approval callback |
| Approvals (`approval_callback`) | `--approve ask/allow/deny`; the demo denies one move on purpose | Works: denied move did not happen; checked on disk |
| Sessions (`session_id`) | `paperclerk-<run>-<sha8>` per document, `paperclerk-<run>` for filing; IDs stored in the app ledger | Works |
| Memory | default capture tested, then disabled for private documents; app ledger keeps sender history | Captures document text by default (WHAT_WE_LEARNED 6) |
| Diagnostics / telemetry | `telemetry.db` events (`chat.phase_timing`, `brain.closure_gate.*`), `AgentRunResult.metadata` copied into run records | Very useful; error typing could be clearer (WHAT_WE_LEARNED 4) |
| Closure judge (act path) | runs at the end of the filing turn | Works there with a 1,500-token output cap; failed closed when a judge reply was truncated (WHAT_WE_LEARNED 4) |
| Entry routing | extraction turns are meant to take the respond path | A bare word "time" in a letter forced the act path; new bug with repro and workaround (WHAT_WE_LEARNED 0) |
| Forced tools (`forced_tools=`) | tested for sender lookup, then replaced | Routes the turn into the act loop: 7 calls instead of 2 (WHAT_WE_LEARNED 5) |

Not used: delegation / subagents, skills, scheduled tasks, Portal and Gemma4
(no access). The workflow did not need them, and the hackathon brief asks
builders to use only the parts that help.

## Application-side guarantees (not OpenMinion features)

- `quotecheck.py`: a due date, amount or quote is kept only if it is written in
  the source text; otherwise it is removed and the document is flagged.
- Payment-lure rule: link + secret request + time pressure marks a document
  suspicious whatever the model said; suspicious documents are never filed.
- SHA-256 idempotency: a document is read once; later runs skip it.
- Filing success is read back from the filesystem after the turn.
