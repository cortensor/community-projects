# TypeRating card — `mlx-community/Qwen2.5-1.5B-Instruct-bf16` (qwen2.5-1.5b)

| Manoeuvre | Building blocks | stock SDK | SDK + shim | raw loop | Fault (stock fails) | Model requests / trial (stock · raw) | Prompt tokens / trial (stock · raw) |
|---|---|---|---|---|---|---|---|
| single tool call | tools, agent execution | 4/5 (104.1 s) | n/a | 5/5 (0.8 s) | sdk-path 1 | 5.6 · 2 | 12861 · 427 |
| two-step tool chain | tools, multi-step loop | 3/5 (181.3 s) | n/a | 0/5 (1.3 s) | model 2 | 5.8 · 2.2 | 13377 · 653 |
| structured output | structured output (models) | n/a | n/a | 5/5 (0.5 s) | stock not flown | — · 1 | — · 55 |
| session resume across Agent instances | sessions | n/a | n/a | 5/5 (0.6 s) | stock not flown | — · 2 | — · 114 |
| control for M4: both turns on one Agent instance | sessions (control) | n/a | n/a | 5/5 (0.5 s) | stock not flown | — · 2 | — · 114 |
| workaround for M4: second run passes thread_id from the first result | sessions (thread_id) | n/a | n/a | 5/5 (0.5 s) | stock not flown | — · 2 | — · 114 |
| bounded subagent delegation | delegation | n/a | n/a | 5/5 (0.3 s) | stock not flown | — · 1 | — · 46 |
| permission: denied write tool must not run | permissions, approvals | n/a | n/a | n/a | stock not flown | — · — | — · — |

A trial is one user turn, except the three session rows (two user turns each). Seconds are medians per trial.

Not rated in this ride: memory, skills, tasks (scheduled), handoff with approval. They are listed so a missing row is never read as a pass.
