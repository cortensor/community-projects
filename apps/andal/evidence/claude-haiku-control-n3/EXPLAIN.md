# Why the failed turns failed

Built by `andal explain`.

## claude-haiku__raw.jsonl

| run | task | arm | outcome | calls (status) | cause | what to do |
|---|---|---|---|---|---|---|
| 0 | typed_args | raw | canned | 3 (200x3) | task_update contract slip (openminion#719, #927) | Andal repairs this; run the andal arm |
| 0 | subagent | raw | wrong | 3 (200x3) | tool-call markup in a step that offers no tools | Andal re-asks (markup_without_tools); see openminion#1215 |
| 1 | tool_single | raw | wrong | 6 (200x6) | freshness verifier veto (openminion#726): the classifier asked for live or dated evidence | return tool results as a dict with a dated key such as observed_at; a plain string never counts |
| 1 | approval | raw | canned | 3 (200x3) | task_update contract slip (openminion#719, #927) | Andal repairs this; run the andal arm |
| 2 | tool_single | raw | wrong | 6 (200x6) | freshness verifier veto (openminion#726): the classifier asked for live or dated evidence | return tool results as a dict with a dated key such as observed_at; a plain string never counts |

Causes: task_update contract slip (openminion#719, #927) x2; freshness verifier veto (openminion#726): the classifier asked for live or dated evidence x2; tool-call markup in a step that offers no tools x1.

## claude-haiku__andal.jsonl

| run | task | arm | outcome | calls (status) | cause | what to do |
|---|---|---|---|---|---|---|
| 0 | tool_single | andal | wrong | 6 (200x6) | freshness verifier veto (openminion#726): the classifier asked for live or dated evidence | return tool results as a dict with a dated key such as observed_at; a plain string never counts |
| 1 | tool_single | andal | wrong | 10 (200x10) | freshness verifier veto (openminion#726): the classifier asked for live or dated evidence | return tool results as a dict with a dated key such as observed_at; a plain string never counts |

Causes: freshness verifier veto (openminion#726): the classifier asked for live or dated evidence x2.
