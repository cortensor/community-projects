# SDK Workflow

Release Brief Agent splits a weekly builder chore along the line where each
side is strong: parsing, grouping, and counting commits must be exact, so
they are deterministic Python tools; the headline and risk narrative benefit
from a model, so the model writes only that.

## Flow

1. `src/agent.py` reads `git log --oneline` style commit lines (size-capped,
   delimiter-wrapped as untrusted data).
2. An OpenMinion `Agent` session starts with a unique `session_id`, the
   `summarize_commits_tool` registered via `@tool(min_scope="READ_ONLY",
   idempotent=True)`, and `forced_tools` requiring that tool call first.
3. `src/tools.py` parses conventional-commit lines, groups by type/scope,
   flags breaking changes, and returns a JSON summary. Pure Python, no
   provider needed, unit-tested 5/5.
4. The model writes the brief (Headline / What changed / Risk & upgrade
   notes) from the tool summary only — it never invents commits.
5. Model output is escaped, then the deterministic Markdown changelog is
   appended verbatim. `agent.run(timeout_seconds=...)` bounds the turn;
   `ProviderError` and `TurnTimeoutError` are handled with clear exits.

## SDK surface used

`Agent` context manager, `@tool(min_scope, idempotent)`, `forced_tools`,
explicit `session_id`, `run(timeout_seconds=...)`, `result.text` /
`result.session_id`, `ProviderError`, `TurnTimeoutError`.
