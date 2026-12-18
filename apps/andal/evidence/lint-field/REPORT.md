# `andal lint` field run on Cortensor Hackathon #5 submissions

- Date: 2026-12-18
- andal commit: `5120d1e`. The findings below come from `lint.py` at that commit. The "After fix" column shows the result with the working-tree `lint.py` change described below, which is not committed yet.
- Command: `andal lint <app dir> --json`. `NO_PROXY` was cleared for the run because `no-proxy-ipv6` checks the scanning machine, not the project.

## Method

1. Listed the Hackathon #5 PRs on `cortensor/community-projects` (180 results). Took a candidate set of 30 OpenMinion submissions and picked the 10 with the most added Python lines (842 to 8,637 lines each). PR #271 (andal) was excluded.
2. Fetched each PR head (`refs/pull/N/head`) as a shallow sparse checkout of the app directory only. The code was never run, imported or installed. `andal lint` parses it with `ast` and nothing else. The clones were deleted afterwards.
3. Read the source behind every finding (including the other modules it depends on) and classified it as a true positive (TP: the trap is really there) or a false positive (FP).

## Findings

| Project (PR) | Rule | File:line | Verdict | Why | After fix |
|---|---|---|---|---|---|
| #155 [minion-forge](https://github.com/chenhan007212/community-projects/tree/d23b5e2321fe7499943456061440e6badc92c24c/apps/minion-forge) | `dangerous-without-callback` | [src/minion_forge/tools.py:1](https://github.com/chenhan007212/community-projects/blob/d23b5e2321fe7499943456061440e6badc92c24c/apps/minion-forge/src/minion_forge/tools.py#L1) | FP | Dangerous tool is defined here, but `approval_callback=` is passed in `workflow.py` (6 call sites). The rule checked one file only. | silenced |
| #155 [minion-forge](https://github.com/chenhan007212/community-projects/tree/d23b5e2321fe7499943456061440e6badc92c24c/apps/minion-forge) | `tool-named-in-instructions` | [scripts/audit_building_blocks.py:220](https://github.com/chenhan007212/community-projects/blob/d23b5e2321fe7499943456061440e6badc92c24c/apps/minion-forge/scripts/audit_building_blocks.py#L220) | TP (conditional) | Instructions name `probe_sum`, in a live-provider audit script. Only a problem on providers that check tool calls on the server side. | still reported |
| #155 [minion-forge](https://github.com/chenhan007212/community-projects/tree/d23b5e2321fe7499943456061440e6badc92c24c/apps/minion-forge) | `tool-named-in-instructions` | [scripts/audit_building_blocks.py:343](https://github.com/chenhan007212/community-projects/blob/d23b5e2321fe7499943456061440e6badc92c24c/apps/minion-forge/scripts/audit_building_blocks.py#L343) | TP (conditional) | Instructions name `record_audit_marker`. Same provider condition. | still reported |
| #189 [premortem-minion](https://github.com/ayodejierioluwa/community-projects/tree/93102719a01ecddb4d96ef6e637ec8ae26341afe/apps/premortem-minion) | `dangerous-without-callback` | [src/premortem_minion/tools.py:1](https://github.com/ayodejierioluwa/community-projects/blob/93102719a01ecddb4d96ef6e637ec8ae26341afe/apps/premortem-minion/src/premortem_minion/tools.py#L1) | FP | The dangerous tools are run with `approval_callback=gate` in `swarm.py`. | silenced |
| #189 [premortem-minion](https://github.com/ayodejierioluwa/community-projects/tree/93102719a01ecddb4d96ef6e637ec8ae26341afe/apps/premortem-minion) | `output-type-schema` | [src/premortem_minion/swarm.py:192](https://github.com/ayodejierioluwa/community-projects/blob/93102719a01ecddb4d96ef6e637ec8ae26341afe/apps/premortem-minion/src/premortem_minion/swarm.py#L192) | TP | Instructions say "return ChaosAttackPlan JSON", and the prompt is only `{"working_dir": ...}`. No field name reaches the model. The default offline provider hides this; live providers are exposed to it. | still reported |
| #189 [premortem-minion](https://github.com/ayodejierioluwa/community-projects/tree/93102719a01ecddb4d96ef6e637ec8ae26341afe/apps/premortem-minion) | `output-type-schema` | [src/premortem_minion/swarm.py:213](https://github.com/ayodejierioluwa/community-projects/blob/93102719a01ecddb4d96ef6e637ec8ae26341afe/apps/premortem-minion/src/premortem_minion/swarm.py#L213) | TP | `CrashEvidence` fields (`target_url`, `total_scenarios`, `vulnerabilities_found`, ...) are not described to the model, and the prompt holds input data only. | still reported |
| #189 [premortem-minion](https://github.com/ayodejierioluwa/community-projects/tree/93102719a01ecddb4d96ef6e637ec8ae26341afe/apps/premortem-minion) | `output-type-schema` | [src/premortem_minion/swarm.py:242](https://github.com/ayodejierioluwa/community-projects/blob/93102719a01ecddb4d96ef6e637ec8ae26341afe/apps/premortem-minion/src/premortem_minion/swarm.py#L242) | TP | Instructions say "emit PatchProposal JSON", and no field (`target_file`, `patched_bugs`, ...) is described. | still reported |
| #210 [fixwatch](https://github.com/Dakshhhhh-ops/community-projects/tree/8ec71e6a02c567076a0e58ae4d6123a441a6d0c6/apps/fixwatch) | `output-type-schema` | [checks/803.py:26](https://github.com/Dakshhhhh-ops/community-projects/blob/8ec71e6a02c567076a0e58ae4d6123a441a6d0c6/apps/fixwatch/checks/803.py#L26) | FP | The Agent is built only to call `_coerce_output()` directly; no model is ever called. This is an issue-repro fixture. | silenced |
| #210 [fixwatch](https://github.com/Dakshhhhh-ops/community-projects/tree/8ec71e6a02c567076a0e58ae4d6123a441a6d0c6/apps/fixwatch) | `output-type-schema` | [probes/delegation__handoff_typed_output_returned.py:68](https://github.com/Dakshhhhh-ops/community-projects/blob/8ec71e6a02c567076a0e58ae4d6123a441a6d0c6/apps/fixwatch/probes/delegation__handoff_typed_output_returned.py#L68) | FP | The child Agent runs on a scripted echo stub, not a model. | silenced |
| #211 [shrinkray](https://github.com/cipoklean/community-projects/tree/311851ac464cdd98e5526422eed280fc67b133bf/apps/shrinkray) | `forced-tool-unknown` | [src/shrinkray/agents.py:447](https://github.com/cipoklean/community-projects/blob/311851ac464cdd98e5526422eed280fc67b133bf/apps/shrinkray/src/shrinkray/agents.py#L447) | FP | `apply_tool = gate.make_tool()` is a factory result that exposes `apply_hardened_config`, so the forced name is valid. | silenced |
| #211 [shrinkray](https://github.com/cipoklean/community-projects/tree/311851ac464cdd98e5526422eed280fc67b133bf/apps/shrinkray) | `output-type-schema` | [src/shrinkray/agents.py:241](https://github.com/cipoklean/community-projects/blob/311851ac464cdd98e5526422eed280fc67b133bf/apps/shrinkray/src/shrinkray/agents.py#L241) | FP | The run prompt gives the exact JSON shape with all four `PolicyAuditSummary` keys. | silenced |
| #213 [rehearsal](https://github.com/Nailer/community-projects/tree/0aca522390084abf96a594268f32092a1343ed99/apps/rehearsal) | `output-type-schema` | [src/rehearsal/agents.py:151](https://github.com/Nailer/community-projects/blob/0aca522390084abf96a594268f32092a1343ed99/apps/rehearsal/src/rehearsal/agents.py#L151) | FP | The prompt ends with the literal JSON shape (`verdicts`, `summary`). | silenced |
| #213 [rehearsal](https://github.com/Nailer/community-projects/tree/0aca522390084abf96a594268f32092a1343ed99/apps/rehearsal) | `output-type-schema` | [src/rehearsal/agents.py:258](https://github.com/Nailer/community-projects/blob/0aca522390084abf96a594268f32092a1343ed99/apps/rehearsal/src/rehearsal/agents.py#L258) | FP | The prompt ends with the literal JSON shape (`cases`). | silenced |
| #217 [minionprobe](https://github.com/erick785/community-projects/tree/473528135347cb697b8e8d7fb436de5865007768/tools/minionprobe) | `output-type-schema` | [src/minionprobe/agent.py:60](https://github.com/erick785/community-projects/blob/473528135347cb697b8e8d7fb436de5865007768/tools/minionprobe/src/minionprobe/agent.py#L60) | FP | `DIAGNOSIS_SYSTEM_PROMPT` names all five `AgentDiagnosisOutput` fields. | silenced |
| #217 [minionprobe](https://github.com/erick785/community-projects/tree/473528135347cb697b8e8d7fb436de5865007768/tools/minionprobe) | `output-type-schema` | [src/minionprobe/agent.py:122](https://github.com/erick785/community-projects/blob/473528135347cb697b8e8d7fb436de5865007768/tools/minionprobe/src/minionprobe/agent.py#L122) | FP | The retry prompt in the same function names every field. | silenced |
| #217 [minionprobe](https://github.com/erick785/community-projects/tree/473528135347cb697b8e8d7fb436de5865007768/tools/minionprobe) | `output-type-schema` | [src/minionprobe/runner.py:133](https://github.com/erick785/community-projects/blob/473528135347cb697b8e8d7fb436de5865007768/tools/minionprobe/src/minionprobe/runner.py#L133) | FP | `output_type` is a variable (it may be None). When it is set, the instructions are `DIAGNOSIS_SYSTEM_PROMPT`, which names every field. | still reported |
| #223 [openminion-gauntlet](https://github.com/codeswithroh/community-projects/tree/ddd656ac6ad30de72cd9f79b4e80b588397df99d/apps/openminion-gauntlet) | `invalid-min-scope` | [gauntlet/probes/core.py:492](https://github.com/codeswithroh/community-projects/blob/ddd656ac6ad30de72cd9f79b4e80b588397df99d/apps/openminion-gauntlet/gauntlet/probes/core.py#L492) | TP | Literal `min_scope="READ_ONLYY"`. Deliberate: a probe that reproduces openminion#1105, so the match is correct but no fix is needed. | still reported |
| #223 [openminion-gauntlet](https://github.com/codeswithroh/community-projects/tree/ddd656ac6ad30de72cd9f79b4e80b588397df99d/apps/openminion-gauntlet) | `tool-named-in-instructions` | [gauntlet/triage.py:274](https://github.com/codeswithroh/community-projects/blob/ddd656ac6ad30de72cd9f79b4e80b588397df99d/apps/openminion-gauntlet/gauntlet/triage.py#L274) | TP (conditional) | Instructions tell the model to call `submit_verdict`. Same provider condition. | still reported |
| #223 [openminion-gauntlet](https://github.com/codeswithroh/community-projects/tree/ddd656ac6ad30de72cd9f79b4e80b588397df99d/apps/openminion-gauntlet) | `tool-named-in-instructions` | [gauntlet/triage.py:373](https://github.com/codeswithroh/community-projects/blob/ddd656ac6ad30de72cd9f79b4e80b588397df99d/apps/openminion-gauntlet/gauntlet/triage.py#L373) | TP (conditional) | Instructions name `save_bug_draft`. Same provider condition. | still reported |
| #225 [promise-ledger](https://github.com/saintzak/community-projects/tree/46e27cda51f364621060dee488bfe5c8f9d81f8e/apps/promise-ledger) | `dangerous-without-callback` | [src/promise_ledger/tools.py:1](https://github.com/saintzak/community-projects/blob/46e27cda51f364621060dee488bfe5c8f9d81f8e/apps/promise-ledger/src/promise_ledger/tools.py#L1) | FP | `write_nudge` is gated by `guarded_approval_callback` in `nudge.py`/`extract.py`, so the callback is in another module. | silenced |
| #225 [promise-ledger](https://github.com/saintzak/community-projects/tree/46e27cda51f364621060dee488bfe5c8f9d81f8e/apps/promise-ledger) | `output-type-schema` | [src/promise_ledger/runtime.py:95](https://github.com/saintzak/community-projects/blob/46e27cda51f364621060dee488bfe5c8f9d81f8e/apps/promise-ledger/src/promise_ledger/runtime.py#L95) | FP | Generic `build_agent` wrapper with `output_type` as a parameter. The callers' instructions (`extract.py`, `attribution.py`) spell out the JSON shape. | still reported |
| #238 [reprominion](https://github.com/gopanihitansh5-collab/community-projects/tree/b2d0e813af28a96a1c893a776944c2c88118ac22/apps/reprominion) | `forced-tool-unknown` | [reprominion/workflow.py:257](https://github.com/gopanihitansh5-collab/community-projects/blob/b2d0e813af28a96a1c893a776944c2c88118ac22/apps/reprominion/reprominion/workflow.py#L257) | FP | `fetch_tool = make_fetch_tool(...)` is a factory result. The exposed name really is `fetch_github_issue`, and the rule compared it against the variable name. | silenced |
| #238 [reprominion](https://github.com/gopanihitansh5-collab/community-projects/tree/b2d0e813af28a96a1c893a776944c2c88118ac22/apps/reprominion) | `forced-tool-unknown` | [reprominion/workflow.py:1124](https://github.com/gopanihitansh5-collab/community-projects/blob/b2d0e813af28a96a1c893a776944c2c88118ac22/apps/reprominion/reprominion/workflow.py#L1124) | FP | Same factory pattern (`publish_tool = make_publish_tool(...)` exposes `publish_comment`). | silenced |
| #238 [reprominion](https://github.com/gopanihitansh5-collab/community-projects/tree/b2d0e813af28a96a1c893a776944c2c88118ac22/apps/reprominion) | `dangerous-without-callback` | [reprominion/agents.py:1](https://github.com/gopanihitansh5-collab/community-projects/blob/b2d0e813af28a96a1c893a776944c2c88118ac22/apps/reprominion/reprominion/agents.py#L1) | FP | `publish_comment` is run with `approval_callback=gate` in `workflow.py`. | silenced |
| #238 [reprominion](https://github.com/gopanihitansh5-collab/community-projects/tree/b2d0e813af28a96a1c893a776944c2c88118ac22/apps/reprominion) | `output-type-schema` | [reprominion/workflow.py:486](https://github.com/gopanihitansh5-collab/community-projects/blob/b2d0e813af28a96a1c893a776944c2c88118ac22/apps/reprominion/reprominion/workflow.py#L486) | FP | `PLANNER_INSTRUCTIONS` (imported from `agents.py`) lists every required `ReproPlan` field. | silenced |
| #238 [reprominion](https://github.com/gopanihitansh5-collab/community-projects/tree/b2d0e813af28a96a1c893a776944c2c88118ac22/apps/reprominion) | `output-type-schema` | [reprominion/workflow.py:583](https://github.com/gopanihitansh5-collab/community-projects/blob/b2d0e813af28a96a1c893a776944c2c88118ac22/apps/reprominion/reprominion/workflow.py#L583) | FP | Same `PLANNER_INSTRUCTIONS`. | silenced |
| #243 [minion-xray](https://github.com/realhenrylan/community-projects/tree/27b72c422b25281c873d2f8457e7792d3364c5c8/tools/minion-xray) | `output-type-schema` | [src/minion_xray/runtime/doctor.py:215](https://github.com/realhenrylan/community-projects/blob/27b72c422b25281c873d2f8457e7792d3364c5c8/tools/minion-xray/src/minion_xray/runtime/doctor.py#L215) | FP | `_prompt()` (another method) spells out every `DiagnosisReport` field. | still reported |

## Summary at commit `5120d1e`

| Rule | Findings | TP | FP |
|---|---|---|---|
| `invalid-min-scope` | 1 | 1 (intentional repro) | 0 |
| `tool-varargs` | 0 | 0 | 0 |
| `forced-tool-unknown` | 3 | 0 | 3 |
| `tool-named-in-instructions` | 4 | 4 (conditional on provider) | 0 |
| `output-type-schema` | 15 | 3 | 12 |
| `dangerous-without-callback` | 4 | 0 | 4 |
| `agents-json-bom` | 0 (3 `agents.json` files scanned, all clean) | 0 | 0 |
| `no-proxy-ipv6` | n/a (checks the environment, not the project) | - | - |
| **Total** | **27** | **8** | **19** |

Precision at `5120d1e`: 8/27 (30%). Two of the eight TPs need a caveat. The `invalid-min-scope` hit is a deliberate repro of the upstream bug. The four `tool-named-in-instructions` hits cause failures only on providers that check tool calls on the server side.

The one unconditional TP outside test fixtures is in #189. Three agents there declare `output_type` models, but no instructions or prompt describe their fields to the model.

## What the false positives taught, and the fix

All 19 FPs came from per-file checks. In real projects the code is spread across modules:

| FP pattern | Count | Fix in `src/andal/lint.py` |
|---|---|---|
| Tool built by a factory (`publish_tool = make_publish_tool()`, `gate.make_tool()`). The rule compared `forced_tools` against the variable name. | 3 | If any entry in `tools=[...]` is not a local `@tool` def or a string, the offered set is treated as unknown and `forced-tool-unknown` is skipped. |
| Dangerous `@tool` in `tools.py`, with `approval_callback=` passed in another module | 4 | `approval_callback=` is now searched as a keyword across every scanned file, not as text in one file. |
| Field names already given in instructions (a constant imported from another module) or in the run prompt | 10 | The `output_type` model's required fields are looked up across the project. The rule stays silent when all of them appear in the instructions (a literal or a module-level constant) or in the string literals of the function that builds the Agent. |
| Agent never talks to a model (direct `_coerce_output` call, scripted echo stub) | 2 | No dedicated fix. Both were silenced by the field-name check: the field names happen to appear in those files' strings. |

Regression test: `tests/test_lint.py::test_cross_file_patterns_from_field_run`. It builds a 4-module project with a factory tool, a cross-module callback, an imported instructions constant and an inline JSON prompt, and expects no findings. It also checks that an undescribed model and a project with no callback still raise findings.

After the fix, the same 10 projects give **11 findings: 8 TP, 3 FP** (precision 73%). No TP was lost. The 3 remaining FPs are all `output-type-schema`:

- #243: the schema text is built in a separate `_prompt()` method.
- #225: a generic wrapper takes `output_type` as a parameter.
- #217: `output_type` is a variable.

Static analysis cannot follow these patterns without data-flow analysis, and the rule is `info` severity.

## Limits

- Static only. Nothing was executed, so a TP here means the pattern is present in the source. It does not mean a run was seen failing. Whether a conditional TP fails depends on the provider and on runtime values.
- The sample is 10 projects out of about 180 PRs, chosen by size rather than at random. Larger, OpenMinion-heavy projects use more SDK features, which biases toward more findings per project. The precision figures are indicative, not a measured rate.
- One person classified every finding by reading the code. Each row links the exact commit and line so anyone can check it.
- Recall was not measured. A trap that no rule describes, or one hidden behind indirection the AST does not follow, is not counted.
- The fix was tuned on this same sample. A fresh sample would be needed to measure precision without that bias.

## Second pass: 4 submissions opened on the evening of 2026-12-18

The method was the same as above: a shallow fetch of `refs/pull/N/head`, then `git archive` of the app directory only. The code was parsed with `ast` and never run, imported or installed. The clones were deleted afterwards. The `andal lint` version used includes the strict-mode release (commit `b9a8d7b`).

| Project (PR) | Python files | Findings | Verdict |
|---|---|---|---|
| #268 2b-sieve | (whole app) | 0 | - |
| #269 poc-validator | (whole app) | 0 | - |
| #270 blockproof | (whole app) | 2 | see below |
| #272 qa-sentinel | (whole app) | 0 | - |

#270 blockproof has two findings:

- **[`invalid-min-scope`] TP (latent).** [`src/blockproof/runner.py:59`](https://github.com/cortensor/community-projects/blob/e7e0cbed4a77b30f82bfbdd9ddd0c3c4596bb9ff/apps/blockproof/src/blockproof/runner.py#L59) declares `@tool(min_scope="FULL_ACCESS", dangerous=True)`.
  - `FULL_ACCESS` is not an OpenMinion scope. The valid ones are `READ_ONLY`, `WRITE_SAFE`, `POWER_USER` and `UI_AUTOMATION`.
  - Today it is masked. No `approval_callback` exists, so the run stops at policy confirmation before the scope is looked up.
  - Once anyone approves, the turn fails with `RUNTIME_ERROR 'FULL_ACCESS'` instead of running the tool. That is the same path as openminion#1287.
  - It also confounds the suite's "dangerous tool stays gated" task. The tool not being called is the result of the confirmation stop, and a crash would produce the same outcome, so the task cannot tell a working gate from a crash.
- **[`dangerous-without-callback`] FP by intent.** The suite deliberately runs the dangerous tool unattended and checks that it is *not* called. The rule describes exactly the behaviour the suite tests for.

**Both passes together:** 14 projects, **13 findings: 9 TP and 4 FP**, a precision of 69%.

- The first pass, after its fix, had 11 findings: 8 TP and 3 FP.
- The second pass adds 1 TP (latent) and 1 FP (by intent).
- On the second pass, nothing needed a rule change.
