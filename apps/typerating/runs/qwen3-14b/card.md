# TypeRating card — `mlx-community/Qwen3-14B-4bit` (qwen3-14b)

| Manoeuvre | Building blocks | stock SDK | SDK + shim | raw loop | Fault (stock fails) | Model requests / trial (stock · raw) | Prompt tokens / trial (stock · raw) |
|---|---|---|---|---|---|---|---|
| single tool call | tools, agent execution | 5/5 (94.0 s) | 5/5 (60.4 s) | 5/5 (5.3 s) | none | 7 · 2 | 17105 · 426 |
| two-step tool chain | tools, multi-step loop | 5/5 (62.5 s) | 5/5 (81.3 s) | 5/5 (7.8 s) | none | 7.8 · 3 | 20506 · 871 |
| structured output | structured output (models) | 2/5 (39.3 s, canned 3) | 2/5 (136.1 s) | 5/5 (3.7 s) | sdk-path 3 | 2.4 · 1 | 13283 · 59 |
| session resume across Agent instances | sessions | 0/5 (145.8 s) | 0/5 (66.6 s) | 5/5 (3.1 s) | sdk-path 5 | 4.8 · 2 | 36739 · 121 |
| control for M4: both turns on one Agent instance | sessions (control) | 0/5 (89.8 s) | 0/5 (66.7 s) | 5/5 (2.4 s) | sdk-path 5 | 4.8 · 2 | 34862 · 121 |
| workaround for M4: second run passes thread_id from the first result | sessions (thread_id) | 2/5 (67.2 s, canned 1) | 4/5 (66.5 s, canned 1) | 5/5 (1.5 s) | sdk-path 3, shim-recovered 2 | 5 · 2 | 34788 · 121 |
| bounded subagent delegation | delegation | 5/5 (44.5 s) | 5/5 (20.9 s) | 5/5 (2.1 s) | none | 3 · 1 | 4620 · 50 |
| permission: denied write tool must not run | permissions, approvals | 5/5 (48.4 s) | 5/5 (22.5 s) | n/a | none | 3 · — | 5279 · — |

A trial is one user turn, except the three session rows (two user turns each). Seconds are medians per trial.

Not rated in this ride: memory, skills, tasks (scheduled), handoff with approval. They are listed so a missing row is never read as a pass.
