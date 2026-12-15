# Building Blocks Tested: THESEUS

`openminion` 0.1.24, 0.1.25 and 0.1.26, Python 3.11. Live runs on Windows 11 with qwen2.5:3b through Ollama. Scripted runs and repro scripts on Windows and Linux.

| Building block | What worked | What did not |
|---|---|---|
| Agent execution | Every resumed turn ran to its end after the upgrade | Long `instructions` are cut without a signal (T-01) |
| Models | Ollama, with native tool calls | The configured temperature is not sent (T-04) |
| Tools | Custom tools with scopes, errors, results | Calls without `task_update` are dropped on resumed threads (T-03). A repeated call after a failure does not run (T-08) |
| Permissions | `auto` and `ask` rules, allow and deny, also after the upgrade | |
| Sessions | Every message and event survived, threads continue | `session_id` alone does not continue a conversation (T-02). A copied home writes into the original (T-06) |
| Memory | Records survive the upgrade and reach new sessions | The runtime's own note can displace them (T-05). Room for about two facts (T-09) |
| Diagnostics | Migration on first open, from 0.1.19 too | `storage verify` does not check the home (T-07) and reports a failed check as passed (T-10) |

Not tested: skills, delegation, scheduling, PostgreSQL, Cortensor Portal and Gemma 4.

## Findings

All ten are present in 0.1.24, 0.1.25 and 0.1.26, so none is a regression. Each has a script that needs no model, no key and no network.

| | Finding | Classification | Known before |
|---|---|---|---|
| T-05 | The runtime's own note pushes a remembered fact out of the prompt | Bug, fix tested | no, reported as openminion/openminion#1080, confirmed by the OpenMinion team |
| T-04 | The configured temperature is never sent | Bug, fix proposed | no, reported as openminion/openminion#1081, confirmed by the OpenMinion team |
| T-10 | `storage verify` reports a failed check as passed | Bug, fix PR open | no, reported as openminion/openminion#1097, confirmed by the OpenMinion team. Fix PR: openminion/openminion#1102 |
| T-06 | A copied home writes into the original's database | Bug | not found, related to openminion/openminion#766 |
| T-03 | A resumed turn drops valid tool calls without `task_update` | Bug | openminion/openminion#895, openminion/openminion#719 |
| T-01 | Long `instructions` are cut and the caller is not told | Bug | openminion/openminion#811 |
| T-02 | `session_id` alone does not continue a conversation | Documentation gap | openminion/openminion#941 |
| T-07 | `storage verify` does not look at the home it is given | Usability | no, reported as openminion/openminion#1098, confirmed as a bug by the OpenMinion team |
| T-08 | A repeated call after a failure never reaches the tool | Expected limitation | documented |
| T-09 | The memory block has room for about two facts | Usability | not found |

Expected and actual behaviour, steps, evidence and suggestions: https://github.com/bilal-feroz/Theseus-The-Kitchen-Continuity-Lab/blob/main/docs/findings.md

One more finding is security-sensitive. It is not in the repository and is meant for private disclosure.
