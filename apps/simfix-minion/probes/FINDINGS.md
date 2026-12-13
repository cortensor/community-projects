# OpenMinion 0.1.26: Building Blocks Tested

Every line below comes from `probes/probe_results.json`, produced by `python probes/run_probes.py`
against the real OpenMinion 0.1.26 runtime. The model behind it is the scripted OpenAI-compatible
mock in `app/simfix/mock_llm.py`, so these are findings about the **runtime and SDK**, not about any
model's quality. Re-run the script to reproduce.

| Building block | Used how in SimFix | Result |
|---|---|---|
| `@tool` with `min_scope="READ_ONLY"` | run_testbench, read_spec, read_source, show_diff | Ran without confirmation |
| `@tool` default (write, unknown reversibility) | propose_patch | Stopped for confirmation every time |
| `approval_callback` on `Agent.run` | human y/N on each patch | Gets the tool name and the real arguments; works |
| Sessions (`session_id`) | one session per task run | Works; state in `OPENMINION_DATA_ROOT` |
| `output_type` (pydantic) | FixReport, ReviewVerdict | Works only with workarounds (F1, F3) |
| `subagent()` | reviewer | Fails inside a tool (F4); we use a second `Agent` |
| Repeat-call guard | re-running the testbench | Blocks verification with identical args (F2) |
| `openminion setup` / config | per-provider agents.json | Works; strict 600 permission (F9) |
| `openminion doctor` | `python -m simfix doctor` | 23 OK, 3 WARN, 0 FAIL with the mock config |

## Upstream status (checked 2026-12-12 against OpenMinion/openminion issues)

| Finding | Upstream |
|---|---|
| F1 schema not sent | Same as #853 (and #1024 for Ollama) |
| F2 repeat-call guard | **No matching issue found.** Cause located, draft report ready |
| F3 JSON strings decoded | Same as #1050 and #1087 (both open) |
| F4 subagent inside a tool | Deliberate refusal since #374 (the fix for deadlock #371); we document the limit and the workaround |
| F5 / F6 confirmation handling | Related to #883 and #622 |
| F7 model calls per run | Related to #777; our number is per SimFix run |
| F8 judge drops newest evidence | No matching issue found |
| F9 config 600 | No matching issue found (#618 is the reverse: files too open) |
| F10 `openminion: ` prefix | Same as #1022 and #567 |

## Findings

**F1. `output_type` is checked after the fact; the schema is never sent to the model.**
P01: an `Agent(output_type=Weather)` run made 4 model requests and neither the model name nor a field
name appeared in any request. The reply is validated with `model_validate_json` afterwards, so a model
that was not told the shape fails with `AgentOutputValidationError`.
*Workaround:* put the JSON shape in `instructions` (SimFix does).

**F2. The repeat-call guard suppresses legitimate re-verification.**
P03: the model asked for `run_testbench(purpose="baseline")` twice, before and after a patch. The
runtime executed it once, injected "You have repeated an identical successful tool batch. Do not call
more tools", and forced a final answer. The patch had actually fixed the design (the harness re-ran
the simulation: PASS), but the agent never saw it and reported `not_fixed`.
Tools whose result depends on changing state are deduplicated by name and arguments alone.
Cause in the 0.1.26 source: the duplicate memory is reset only after a successful built-in file tool
(`_MUTATING_FILE_TOOLS` in `modules/brain/loop/tools/iteration/helpers.py`), never after a custom
write `@tool` such as `propose_patch`. No matching upstream issue found (2026-12-12); draft report:
`probes/bug-report-draft-F2.md`.
*Workaround:* give such tools a required argument that changes per call (`purpose`).

**F3. JSON-looking string arguments in `submit_output` are decoded into objects (bug).**
P02: `_normalize_submit_output_arguments` turns `final_answer: '{"status": "fixed"}'` (a `str` field)
into a `dict`. End to end, an agent whose final answer is bare JSON (what F1's workaround asks for)
makes the closure judge fail validation, and the turn ends with
"closure judgment unavailable; turn marked unverified and stopped", so `output_type` raises.
With the one-line change in `probes/fix-json-decode.patch` applied in-process, the same run finishes
and validates. The same bug is already open upstream as #1050 and #1087 (found independently by
others on 2026-12-09 and 12-11), so we do not file it again; our notes are in `probes/bug-report-draft.md`.
*Workaround:* prefix the JSON (`REPORT: {...}`); `_coerce_output` extracts the first JSON object.

**F4. `subagent()` with its own tools cannot run from inside a parent tool.**
P04: calling `subagent(parent, tools=[...]).run()` inside a tool handler raises
`RuntimeError: Temporary tool registration in a cross-thread shared-runtime handoff would deadlock;
use a separate runtime for the child agent`. The same call with no tools works.
That rules out the natural "tool that asks a reviewer subagent" pattern on a shared runtime.
*Workaround:* a second top-level `Agent` (own runtime) as the reviewer.

**F5. A denied confirmation ends the whole turn.**
P05: after `approval_callback` returns False, the turn ends at once with
"Confirmation denied. The action was not run." The model gets no step to explain or try another way,
and with `output_type` set, `run()` raises because that text is not the schema.
*Workaround:* SimFix's harness records `outcome: declined` itself.

**F6. Without `approval_callback`, a gated tool returns the confirmation prompt as the result text.**
P06: no exception is raised; `result.text` starts with "Policy confirmation required ... Reply exactly
yes or allow_once ...". Scripts that only read `result.text` can mistake this for an answer.

**F7. One agent run costs far more model calls than tool calls.**
P07: one SimFix fix run executed 8 tools and made 20 model requests: 8 agent-loop calls for SimFix,
4 for the reviewer, and per agent one auto fact extraction, one freshness classifier, one
finalization status and one closure judgment (2 each across the two agents). Request bodies totalled
about 265,000 JSON characters. On a decentralized backend such as the Cortensor Portal, that is the
budget to plan for.

**F8. The closure judge's context can drop the newest evidence.**
P10b (patch, fail, second patch, pass): the SimFix judge request said "3 evidence candidates were not
included due to budget" and showed only the two FAIL results, not the final PASS. The agent's own
candidate answer was still visible. The judge's `final_answer` replaces the agent's text when
present, so a judge that trusts the evidence it sees could undo a correct "fixed".

**F9. Config must be chmod 600.** `openminion setup` writes agents.json as 600 and re-tightens it.
On a mounted folder that cannot keep 600 (our cloud workspace), setup failed with
"Config file permissions must be 600; observed 644". SimFix keeps its config in `~/.simfix-cortensor`.

**F10. Small things.** `result.text` is prefixed with `openminion: ` even with `Agent(name="simfix")`
(P11). The system prompt's runtime-grounding line lists built-in tool names (agent.get, browser,
code.patch, ...; truncated after 28) although only our tools were offered in requests (P08).
