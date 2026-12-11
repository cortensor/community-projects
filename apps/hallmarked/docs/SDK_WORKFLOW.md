# How Hallmarked uses the OpenMinion SDK

Hallmarked pins OpenMinion 0.1.25 (see `pyproject.toml`; SDK facts and bug candidates are in
[`spikes/RESULTS.md`](../spikes/RESULTS.md)). Each OpenMinion block has one role in Hallmarked and one
probe (`uv run hallmarked probe --roster R --out OUT`, `--only BLOCK` for one block) that checks it
against a real provider. Status of every row below: implemented, and exercised offline where the probe
can run on the `echo` provider (the README's per-block table says which cannot); **not yet run live**. The probe and job records name the route actually taken, so a
fallback shows up as a fallback and never as `worked`.

| Block | How Hallmarked uses it | Role or fallback | Probe (`block.name`) | Code |
|---|---|---|---|---|
| Execution | Every reviewer and judge turn is `Agent.run` in its own process with its own `OPENMINION_HOME` | role | `execution.run_turn` | [worker.py:338](../src/hallmarked/worker.py) (`run_spec`), [probes/blocks.py:170](../src/hallmarked/probes/blocks.py) |
| Models | Roster of providers and models; two judges on providers other than the writer's | role (needs two live providers) | covered by running each roster provider's probes | [roster.py](../src/hallmarked/roster.py), [worker.py:51](../src/hallmarked/worker.py) (provider to key variable) |
| Tools | Custom read-only snapshot tools given to each reviewer; no tools for judges | role | `tools.tool_call` | [tools.py:80](../src/hallmarked/tools.py), [probes/blocks.py:238](../src/hallmarked/probes/blocks.py) |
| Structured output | Workers do not pass `output_type` to `Agent`; Hallmarked parses `result.text` with its own strict parser, because `result.output` is unreliable on 0.1.25 (S3, S7). The probe still checks `output_type` so the matrix says whether it works | not used as a role; own parser instead | `structured_output.output_type` | [probes/blocks.py:193](../src/hallmarked/probes/blocks.py), [reply.py](../src/hallmarked/reply.py) |
| Permissions | `hallmarked post` sends through OpenMinion's `github.post_pr_review` with an `approval_callback` that accepts only the typed `yes` | role | `permissions.approval_callback` | [post.py:128](../src/hallmarked/post.py) (`make_approval_callback`), [probes/blocks.py:264](../src/hallmarked/probes/blocks.py) |
| Sessions | One `session_id` per worker per job (a fresh one per judge call), passed to every attempt of that worker | role | `sessions.two_turns` | [worker.py:357](../src/hallmarked/worker.py), [probes/blocks.py:322](../src/hallmarked/probes/blocks.py) |
| Skills | The rubric `SKILL.md` is ingested and admitted in every worker home and named in the worker message; the rubric text is also the agent's `instructions` | role | `skills.named_selection` | [worker.py:140](../src/hallmarked/worker.py) (`prepare_home`), [worker.py:38](../src/hallmarked/worker.py) (`SKILL_MESSAGE`), [probes/blocks.py:400](../src/hallmarked/probes/blocks.py) |
| Memory | **Fallback: lessons file.** On 0.1.25 a pinned memory block did not reach a turn (S5). Lessons from a model's failed checks in verified bundles are appended to the reviewer's instructions. A provider gets a real memory block only if a verified probe bundle passed with `--memory-probe` lists its memory probe as `worked` | fallback by default; `job.json` records `blocks.memory` (`fallback:lessons_file`, `used`, `mixed`, `not_used`) | `memory.pinned_block` | [lessons.py:48](../src/hallmarked/lessons.py) (`build`), [lessons.py:81](../src/hallmarked/lessons.py) (`memory_providers`), [worker.py:273](../src/hallmarked/worker.py) (`agent_arguments`), [probes/blocks.py:449](../src/hallmarked/probes/blocks.py) |
| Tasks | **Fallback: a printed schedule line.** `hallmarked canary --schedule CRON` prints (never runs or installs) an `openminion cron create` command when the OpenMinion daemon for the home is running, otherwise a crontab line (route `fallback:crontab`). The route is recorded in `job.json` | fallback; Hallmarked installs no scheduler | `tasks.cron_create_run` | [canary.py:100](../src/hallmarked/canary.py) (`plan_schedule`), [probes/blocks.py:527](../src/hallmarked/probes/blocks.py) |
| MCP | **Route: OpenMinion's entry-point tool registrar**, not a standalone MCP server. `pyproject.toml` registers plugin `hallmarked` in the group `openminion.modules.tool.runtime.plugins`; `hallmarked mcp serve` runs OpenMinion's own `mcp serve` with `HALLMARKED_MCP_PUBLISH=1`, which publishes `verify_bundle` and `request_verified_review`. Clients see them as `openminion.tool.plugin.hallmarked.<tool>`. The registrar is inert in any other OpenMinion runtime | fallback route (the spec's "small standalone MCP server" is not built) | `mcp.publish_and_call` | [mcp_server.py](../src/hallmarked/mcp_server.py), [pyproject.toml](../pyproject.toml), [probes/blocks.py:595](../src/hallmarked/probes/blocks.py) |
| Delegation | Probe only. Judge escalation is done by Hallmarked's own orchestrator (a third model votes on a split), not by `subagent()`/`Handoff` (S7 notes the `Handoff` bug candidate) | probed, not used | `delegation.handoff_subagent` | [probes/blocks.py:696](../src/hallmarked/probes/blocks.py), [judging.py](../src/hallmarked/judging.py) |
| Daemon / HTTP | Probe only | probed, not used | `daemon.v1_turn` | [probes/blocks.py:735](../src/hallmarked/probes/blocks.py) |
| Diagnostics | `openminion doctor --check-turn --json` runs for every home before any review turn and its result is stored in the bundle (`preflight/`) | role | `diagnostics.doctor` | [roster.py:151](../src/hallmarked/roster.py), [probes/blocks.py:768](../src/hallmarked/probes/blocks.py) |

## Reading a probe result

A probe is `worked`, `worked_with_workaround`, `failed`, `not_supported` or `not_run`, with a one-line
reason, provider, model, OpenMinion version, duration and the findings-log lines it produced. `echo`
results are labelled `offline` and never fill a live cell. `hallmarked notes` builds
`BUILDING_BLOCKS_TESTED.md` from probe bundles that verify against the pinned key and lists every
excluded bundle with its reason; see [LIVE_RUNBOOK.md](LIVE_RUNBOOK.md) for the order of the live
phase.
