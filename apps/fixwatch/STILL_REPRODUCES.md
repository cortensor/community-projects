# Checks that disagreed with the label: what the accepted fix was

In Linux CI run 50109072892 (and the earlier 50053945600 and 49826767530) no check still reports BUG on 0.1.27: all 53 are FIXED in a released wheel. That is a statement about what the checks test, which is the fix the label tracks. For #478 the title bug still reproduces, and for #639 the title asks for more than the accepted fix delivered. This file records those issues and the checks whose first draft tested the issue title instead of the fix the maintainer accepted, and what changed.

Checked 15 Dec 2026. Read-only: `gh` reads of issues, PRs, commits and file contents, plus the local fixwatch venvs.

Each issue below except #639 had a first-draft check that still reported BUG on 0.1.27 and dev HEAD. The cause was the same every time: the check tested the issue title, while the label tracks a narrower fix accepted by the maintainer.

| Issue | Category | What happened to the check |
|---|---|---|
| #1133 | (b) + (e) | moved to `checks/not_in_wheel/`, listed as `FIX_NOT_IN_WHEEL` |
| #478 | (d) + (e) | title check moved to `checks/not_in_wheel/`; new `checks/478.py` tests the #796 fix |
| #526 | (b) + (e) | moved to `checks/not_in_wheel/`, listed as `FIX_NOT_IN_WHEEL` |
| #678 | (a) | rewritten to test the #690/#723 fix |
| #779 | (b) + (e) | moved to `checks/not_in_wheel/`, listed as `FIX_NOT_IN_WHEEL` |
| #790 | (a) | rewritten to test the #802 truncation facts |
| #968 | (a) | rewritten to test the #983 help text |
| #1005 | (b) + (e) | moved to `checks/not_in_wheel/`, listed as `FIX_NOT_IN_WHEEL` |
| #639 | (e) | no change needed: `checks/639.py` already tests #794; the title scope is not tested |

Categories:
- (a) the fix is in the wheel, but the check tested a fix the maintainer rejected;
- (b) the fix lives only outside the wheel (`docs/`, `examples/`);
- (c) the dev venv is stale;
- (d) the title bug was never fixed;
- (e) the label tracks something other than the title.

None of the "Finding (maintainer-facing)" notes below have been posted upstream.

Common facts:
- dev HEAD is `9240d6d7673e79846eb6714c0e7451fc4306984f` (committed 2026-12-15T10:41Z). The dev venv's `openminion-0.1.27.dist-info/direct_url.json` records `commit_id` with that same sha, so the dev install was current on 15 Dec. Category (c) does not apply to any issue below. (CI run 49826767530 on 16 Dec ran its `dev` cells on 7a9872b.)
- Tag `v0.1.27` (published 2026-12-15T09:26Z) points at commit `0bdf9fc8768e578a6b8394cae791bd13e4bdc7f9`. Every fix merge listed below is an ancestor of both that tag and dev HEAD (`compare/<merge>...<ref>` gives `ahead`).
- The 0.1.27 sdist (`pip download --no-binary`) has no `examples/` and no `docs/`. The wheel has neither. Changes made only there can never show up in an installed package.

---

## #1133 Cortensor default session_id=1 makes the doctor probe pass on an unconfigured config

**Tracker claim.** The maintainer (wireindevice, 2026-12-14) chose to keep the current runtime behaviour: "Retain current behavior for both default and explicit session `1`". The warning patch was rejected. Only a docs change was accepted. Then: "#1156 merged ... into dev as `9d06c026` ... changes no runtime behavior, session defaults, warning policy". The issue stays open "awaiting published documentation acceptance".

**Fix PR.** #1156 "docs(cortensor): document session id resolution and doctor check scope". Base `dev`, merged 2026-12-14T12:33Z, merge `9d06c02676dce8f4510946ecdf34e1f36371afec`. Files: `CHANGELOG.md` and `docs/getting-started.md` only.

**Category: (b), plus (e) the runtime behaviour is now intended.**
- The wheel can never change here. `base/config/providers.py:109` `session_id: int = 1` is still there on dev and is meant to stay.
- The first-draft check (now `checks/not_in_wheel/1133.py`) reports FIXED only if `probe_provider_session` returns fail or warn. The maintainer explicitly rejected that change, so the check will report BUG forever.
- The docs fix has shipped in the release source. `docs/getting-started.md` lines 315-321 at `v0.1.27` say "...a default `1` and an explicit `1` pass alike. The check does not establish that a session exists, belongs to you, or is reachable."

**Recommendation at the time:** Point the check at the docs instead of runtime. Fetch `docs/getting-started.md` at the release tag (`gh api repos/OpenMinion/openminion/contents/docs/getting-started.md?ref=v<ver>`). Report FIXED when the file contains both the "defaults to `1`" explanation and "does not establish that a session exists". Or mark the issue as not checkable from the wheel. Do not keep checking runtime.

**Done:** the runtime check moved to `checks/not_in_wheel/1133.py`, outside the matrix. #1133 is listed in `data/golden_skips.json` as `FIX_NOT_IN_WHEEL`.

**Finding (maintainer-facing):** The #1156 doc text is in the `v0.1.27` tag (`docs/getting-started.md` L315-321), but docs are not in the wheel or sdist. Doctor still reports `ok` for the default session 1, which this issue now treats as intended.

---

## #478 Freshness guard requires no live evidence for news/finance/regulation/shopping/sports

**Tracker claim.** The maintainer took ownership of the original defect: a stale `memory_refs` entry satisfies `require_live_data` for any domain that has no canonical tool. Comments 2026-10-29 and 2026-11-04 call it "maintainer investigation", with "No new runtime fix is claimed". On 2026-11-08 a separate defect "A" was split off: `_security_events_from_tool_results` recorded ordinary tool failures as `policy_denied`. Only A was approved ("B ... and the broader relevance/evidence framework remain unchanged and unapproved"). On 2026-11-19: "Delivered to dev via #796 ... Keeping this issue OPEN awaiting release". The acceptance criteria listed in that comment cover only the security-event projection.

**Fix PR.** #796 "fix(brain): record a security event only for a real policy decision". Base `dev`, merged 2026-11-19T13:38Z, merge `99a9a699e53f75dee24d1473e88522413acc7db4`. Files: `CHANGELOG.md`, `src/openminion/services/brain/post_execution/postprocess_metadata.py`, and three test files. No PR touches `modules/brain/runtime/verification/policy.py`.

**Category: (d) for the bug in the title, (e) for the label.**
- The freshness-guard fix was never merged. On dev, `modules/brain/runtime/verification/policy.py:215-226` `_has_freshness_domain_evidence` still returns `True` for any domain without a canonical tool (L221-222). The title-bug check is therefore right to report BUG.
- `status:awaiting-release` was applied for #796, which fixes a different defect found in the same thread. That fix is in the wheel: `postprocess_metadata.py:193-197` reads `blocked_kind`/`denial_source` in the dev venv, and the 0.1.27 venv has the same code.

**Recommendation at the time:** The label tracks #796, so the matrix check must test #796 and not the unapproved title bug.

**Done:** the title-bug check moved to `checks/not_in_wheel/478.py` (it still reports BUG on 0.1.27 and dev). The new `checks/478.py` feeds `_security_events_from_tool_results` NOT_FOUND/TIMEOUT/RATE_LIMITED/UPSTREAM_ERROR results and checks that a legacy `policy_denied` code still records a policy event. Verified: 0.1.23 rc 1, 0.1.24 rc 0, 0.1.27 rc 0. Matrix verdict in CI run 49826767530: FIXED, first fixed in 0.1.24.

**Finding (maintainer-facing):** `status:awaiting-release` here tracks #796 (the security-event projection). The freshness-guard gap in the title is unchanged on dev `9240d6d` (`verification/policy.py:221-222`), and no PR addresses it.

---

## #526 delegation.py --mode handoff always ends at a policy confirmation

**Tracker claim.** The maintainer (first comment) says the confirmation "preserves the intended #284/#367 policy contract. It is not evidence that a handoff should be classified read-only". Risk metadata on `Handoff` is "a separate API proposal". The approved scope is option 1: change the example and the SDK README. Two PRs followed:
- #656 delivered option 1.
- Published-acceptance testing on 0.1.20 found that the deny output was misleading. #728 fixed that. The maintainer then wrote "Keeping #526 OPEN awaiting release ... verify the real denied-result output has no pause/waiting-thread guidance".

**Fix PRs.**
- #656 "docs(sdk): show the handoff approval pause in the delegation example". Base `dev`, merged 2026-11-06T05:41Z, merge `dc814e35f453d11817746f666b4311cee0df25ae`. Files: `CHANGELOG.md`, `examples/sdk/README.md`, `examples/sdk/delegation.py`, `tests/examples/test_delegation_example.py`.
- #728 "fix(examples): report handoff denial accurately". Base `dev`, merged 2026-11-13T08:02Z, merge `9482b900f105f960a1c7053108b6cce3297997cd`. Files: `CHANGELOG.md`, `examples/sdk/delegation.py`, `tests/examples/test_delegation_example.py`.
- Later, #879 "fix(brain): scope repair tools and keep denials out of approval replay" (base `dev`, merged 2026-11-26T12:07Z) included commit `6753cf5df4`. That commit removed #728's `approval == "deny"` branch from `_print_handoff`, presumably because the runtime now marks denials differently (not verified). At `v0.1.27` and dev, `examples/sdk/delegation.py:76-77` branches only on `respond_kind != "policy_confirmation_prompt"`.

**Category: (b), plus (e) the check tests intended behaviour.**
- Every #526 fix lives in `examples/`, `CHANGELOG.md` and `tests/`. None of that is in the wheel or the sdist.
- The first-draft check (now `checks/not_in_wheel/526.py`) reports BUG when the policy returns `REQUIRE_CONFIRM` for `transfer_to_researcher`, and FIXED only if `Handoff` gains `min_scope`/`idempotent` or the policy allows the call. The maintainer ruled both out of scope. So the check cannot flip on any release, and the label is misleading for anyone checking the wheel.

**Recommendation at the time:** Replace the policy-decision probe with the actual acceptance point: deny output has no pause or waiting-thread guidance, and the target does not run. That needs `examples/sdk/delegation.py` from the release tag, run against the installed wheel with a scripted provider and `--approval deny`. Report BUG if the output contains "paused: the policy asks the operator". Report FIXED if it does not and the researcher ran 0 times. If that harness is too heavy, mark #526 as not checkable from the wheel.

**Done:** marked not checkable from the wheel. The old check is in `checks/not_in_wheel/526.py`, and #526 is listed as `FIX_NOT_IN_WHEEL`.

**Finding (maintainer-facing):** The #656/#728 fixes are only in `examples/` (not shipped in the wheel or sdist), and #728's deny branch was later removed by `6753cf5df4` (#879). Whether the released example's deny output is correct depends on #879's runtime change. A wheel-only probe cannot confirm it.

---

## #678 destructive-action approval gate is unwired dead code and hardcodes a vendor model

**Tracker claim.** The maintainer refused removal and refused wiring the gate: "do not remove the import surface on the strength of in-tree reference absence alone ... does not authorize a replacement approval mechanism or model-routing change". They also corrected the issue's premise: `model_name` is only verdict metadata and is not passed to `client.call()`.
- #690 delivered a docs-only correction.
- Acceptance testing on 0.1.20 found the `criteria/*.md` resources missing from the wheel and sdist. #723 fixed that.
- The issue stays open "awaiting official published-package acceptance" of the resource packaging. Contributor acceptance reports exist for 0.1.21 (16 installed controls passed, recorded by the maintainer 2026-11-14) and 0.1.24.

**Fix PRs.**
- #690 "docs(brain): note the absence of in-tree approval-gate callers". Base `dev`, merged 2026-11-09T07:58Z, merge `4a578267f19136a6884a4d0f43b129a3e6b5ca29`. Files: `CHANGELOG.md`, `docs/runtime-surfaces.md`, `src/openminion/modules/brain/runtime/approval/__init__.py`, `.../approval/gate.py`.
- #723 "fix(packaging): ship the approval criteria resources". Base `dev`, merged 2026-11-11T10:42Z, merge `060ec95d5690f81e7263c6b3d5d1c36a398d0b75`. Files: `CHANGELOG.md`, `pyproject.toml`. At `v0.1.27`, `pyproject.toml:215-221` has `"openminion.modules.brain.runtime.approval" = ["criteria/*.md"]`.

**Category: (a). The fixes are in the wheel, but the check tests a fix the maintainer rejected.**
- The first-draft `checks/678.py` reported BUG while `ActionApprovalConfig().model_name` is a hardcoded vendor model id (`gate.py:18`, intentionally kept) or there are no production callers (intentionally none). Both are retained by maintainer decision, so the check cannot flip.
- The fixes that were actually accepted are visible in the installed package. Local probes:

| venv | `__doc__` contains "no in-tree production caller" | `default_criteria_registry()` |
|---|---|---|
| 0.1.20 | True | `FileNotFoundError` for `criteria/git_reset_hard.md` (BUG) |
| 0.1.27 | True | 4 keys: `git/branch_force_delete`, `git/reset_hard`, `git/stash_clear`, `git/stash_drop` (FIXED) |
| dev | True | same 4 keys (FIXED) |

**Recommendation at the time:** Exact change to `checks/678.py`:
- Remove the `hardcoded` and `callers` conditions, which test outcomes the maintainer declined.
- Keep the "package removed → FIXED" branch.
- BUG (exit 1) if the package `__doc__` lacks "no in-tree production caller", or if `approval.default_criteria_registry()` raises (catch `FileNotFoundError`/`OSError`), or if it returns fewer than these 4 keys: `("git","reset_hard")`, `("git","branch_force_delete")`, `("git","stash_clear")`, `("git","stash_drop")`.
- Otherwise FIXED (exit 0).
- Optionally also check that the 4 files exist under `Path(approval.__file__).parent / "criteria"`.

This flips at the first release containing `060ec95d`. The tracker says that is 0.1.21. 0.1.20 is confirmed BUG above.

**Done in 1ef4a71:** `checks/678.py` now tests the #690 docstring and the 4 #723 criteria keys. Matrix verdict: FIXED, first fixed in 0.1.21.

**Finding (maintainer-facing):** On 0.1.27 and dev `9240d6d`, the installed package has the #690 docstring qualifier and all 4 #723 criteria resources, and `default_criteria_registry()` loads 4 keys. What #678 now waits on (published-package acceptance) can be shown from the wheel.

---

## #779 self_improvement: max_applied_notes and min_token_overlap are accepted, persisted and never enforced

**Tracker claim.** The maintainer approved a documentation-only scope: "no new configured cap/default, selector, source wrapper or duplicate compatibility text is authorized". After the merge: "This slice documents the two inert fields; it does not make either field effective or change the parser, serializer, structural note selection or context limit." A later comment says the publication checklist "is now satisfied by v0.1.23, tag/source `695ba665`", and the issue stays open only "under this monitor's no-closure rule".

**Fix PR.** #781 "docs(brain): describe inert self-improvement note settings". Base `dev`, merged 2026-11-17T09:40Z, merge `84b2b27e5915cee3e9a91d53c1fa024b3d6f47aa`. Files: `docs/README.md`, `docs/configuration-compatibility.md` only.

**Category: (b), plus (e) the inert fields are now intended and publication was already accepted on v0.1.23.**
- The wheel can never change here. On dev the two fields are still declared (`base/config/runtime/__init__.py:157-158`) and read only by the parser/serializer (`base/config/parser/storage.py:78-82, 109-110`). That is the documented, intended state.
- The first-draft check (now `checks/not_in_wheel/779.py`) reports FIXED only if a field is removed or read outside `base/config`. The maintainer ruled both out, so the check will report BUG forever.
- The docs fix is in the release source. `docs/configuration-compatibility.md` at `v0.1.27` has both field sections, `CONTEXT_IMPROVEMENT_NOTE_LIMIT = 6` (L19) and "no current in-tree runtime note-selection path reads it" (L35).

**Recommendation at the time:** Point it at the docs instead of runtime. Fetch `docs/configuration-compatibility.md` at the release tag. Report FIXED when it contains `self_improvement.max_applied_notes`, `self_improvement.min_token_overlap`, `CONTEXT_IMPROVEMENT_NOTE_LIMIT` and "no current in-tree runtime note-selection path reads it". Or mark #779 as not checkable from the wheel.

**Done:** marked not checkable from the wheel. The old check is in `checks/not_in_wheel/779.py`, and #779 is listed as `FIX_NOT_IN_WHEEL`.

**Finding (maintainer-facing):** #781's page is in the `v0.1.23`+ tags (the maintainer already accepted v0.1.23). Docs are not in the wheel. Both fields remain parser-only on dev `9240d6d`, as documented.

---

## #790 tools: the prompt truncates every tool output string at a fixed 1200 chars

**Tracker claim.** The maintainer kept the 1200 cap and kept the setting's meaning: "Reinterpreting `runtime.agent_loop_tool_result_max_chars` as a model-prompt budget is its own compatibility decision", "no ... reinterpretation of the runtime setting". The fix delivered was #802: "The existing tool-message compactor now reports bounded per-field truncation facts ... This does not change the configured cap". The issue stays open awaiting published-package acceptance of those facts. A separate marker-wording proposal (faust-dark) waits on #721 and is not delivered.

**Fix PR.** #802 "fix(brain): report bounded truncation facts in tool messages". Base `dev`, merged 2026-11-21T05:30Z, merge `87928fce40cd5df9a4be4559a31c53e81f816637`. Files: `CHANGELOG.md`, `src/openminion/modules/brain/loop/tools/messages.py`, `tests/modules/brain/loop/tools/test_tool_message_truncation.py`. First release containing it: 0.1.24 (`compare` gives `behind` for v0.1.23, `ahead` for v0.1.24).

**Category: (a). The fix is in the wheel, but the check tests the knob wiring the maintainer declined.**
- The first-draft `checks/790.py` reported BUG unless the converter takes a limit argument or `modules/brain` reads `agent_loop_tool_result_max_chars`. Both are out of scope by maintainer decision, so the check cannot flip.
- What #802 added is visible in the wheel: `action_result_to_tool_message` puts `payload["truncation"]` (`messages.py:273` on dev) with `truncated`, `field_count` and per-field `{path, kind, kept, total}`.

**Recommendation at the time:** Exact condition:
- Build the same 359,999-char `stdout` `ActionResult` and a small one (`stdout="hi"`).
- FIXED (exit 0) if the big message JSON has `truncation.truncated is True`, a `truncation.fields` entry with `path == "outputs.stdout"`, `kept == TOOL_MESSAGE_STRING_LIMIT` (1200) and `total == len(stdout)`, the kept `outputs.stdout` is at most 1200 + `len("...[truncated]")`, and the small message has no `truncation` key.
- Otherwise BUG (exit 1). Drop the `takes_limit`/`reads_knob` conditions.

Verified with a corrected copy run through `runner.run_once`:

| venv | rc | output |
|---|---|---|
| 0.1.23 | 1 | `BUG: no accurate truncation facts in tool message; truncation={}` |
| 0.1.24 | 0 | `FIXED: truncation facts {'path': 'outputs.stdout', 'kind': 'string', 'kept': 1200, 'total': 359999}` |
| 0.1.27 | 0 | same |
| dev | 0 | same |

**Done in 1ef4a71:** `checks/790.py` now tests the #802 truncation facts. Matrix verdict: FIXED, first fixed in 0.1.24.

**Finding (maintainer-facing):** From 0.1.24 the installed `action_result_to_tool_message` reports `truncation.fields[0] = {path: outputs.stdout, kept: 1200, total: 359999}` for the issue's payload, and none for an untruncated one. The provider-request and image/approval neighbour controls in the acceptance list were not run.

---

## #968 cli: global --demo flag is ignored by `openminion run`

**Tracker claim.** The maintainer rejected a runtime override: "Do not silently override a configured provider on every `--demo run` invocation". The approved fix is truthful help and docs. After #983: "Runtime behavior and provider selection are unchanged." Acceptance: installed `openminion --help` describes the bare interactive launch only, `--demo --no-interactive run` with no config still reports the missing config, and released getting-started guidance is accurate.

**Fix PR.** #983 "docs(cli): describe what the global --demo flag does". Base `dev`, merged 2026-12-10T04:34Z, merge `e5741fc8ef9d6b39a97dac9dba2d1ae01e165146`. Files: `CHANGELOG.md`, `docs/getting-started.md`, `src/openminion/cli/parser/flags.py`, `tests/cli/test_default_invocation.py`. First release containing it: 0.1.26 (`behind` for v0.1.25, `ahead` for v0.1.26).

**Category: (a). The help-text fix is in the wheel, but the check expects the runtime override the maintainer rejected.**
- The first-draft `checks/968.py` reported BUG when `--demo run` with an ollama config still calls ollama. That is now the documented behaviour ("Subcommands such as `run` ignore it and keep the configured provider"), so the check cannot flip.

**Recommendation at the time:** Exact condition:
- Run `python -m openminion --help` and collapse whitespace. Help is fixed if it contains "Bare `openminion` launch only" and "Subcommands such as `run` ignore it", and not "without external credentials".
- Run `python -m openminion --demo --no-interactive run "Reply with OK"` in the fresh home with no config. Run is correct if rc == 2 and stderr contains "config file not found".
- FIXED (exit 0) if both hold, otherwise BUG (exit 1). No ollama config or closed port needed.

Verified with a corrected copy run through `runner.run_once`:

| venv | rc | output |
|---|---|---|
| 0.1.25 | 1 | `BUG: --demo help still promises a demo provider (run rc=2 config_not_found=True)` |
| 0.1.26 | 0 | `FIXED: help describes bare launch only; --demo run without config -> rc=2 config file not found` |
| 0.1.27 | 0 | same |
| dev | 0 | same |

**Done in 1ef4a71:** `checks/968.py` now tests the #983 help text and the `--demo run` config error. Matrix verdict: FIXED, first fixed in 0.1.26 (BUG on 0.1.25), CI runs 49585007238 and 49826767530.

**Finding (maintainer-facing):** On 0.1.26, 0.1.27 and dev `9240d6d` the installed `--help` carries the #983 text, and `--demo --no-interactive run` with no config exits 2 with "config file not found". The getting-started text is in the tag (docs are not in the wheel).

---

## #1005 `mcp_publish` with an empty `include_tools` publishes every runtime tool

**Tracker claim.** The maintainer called it "a publication-default/clarity design issue, not an established authorization bypass" and refused to change the meaning of an empty list: "no default change is approved". Only Part 1 (docs plus contract tests) was approved. Part 2 (serve-time stderr notice) is deferred. After #1085: "This documents existing include/exclude/disabled/policy behavior and adds contract controls; no runtime default or permission changed."

**Fix PR.** #1085 "docs(mcp): document mcp_publish tool selection and pin its contract". Base `dev`, merged 2026-12-11T10:22Z, merge `7089e76f37e7191e634ee58a4dbc14785edde8d4`. Files: `CHANGELOG.md`, `docs/runtime-surfaces.md`, `tests/tools/mcp/test_server_publish.py`. First release containing it: 0.1.27 (`behind` for v0.1.26).

**Category: (b), plus (e) empty-list-means-all is now the documented contract.**
- No `src/` file changed, so the wheel cannot differ. The first-draft check (now `checks/not_in_wheel/1005.py`) reports FIXED only if an empty list publishes nothing or is rejected. The maintainer refused both, so the check will report BUG forever.
- The docs are in the release source. `docs/runtime-surfaces.md` at `v0.1.27` L261-265: "An omitted or empty `include_tools` places no include restriction ..." (absent at `v0.1.26`).

**Recommendation at the time:** Invert it to pin the accepted contract, or check the docs. Contract version: FIXED (exit 0) if omitted, `[]` and `["*"]` publish the same set, `["time.*"]` publishes only `time.*`, an exclude pattern removes a matched tool, and `enabled: false` with a non-empty include publishes nothing. That passes on every version that has this code, so it only shows "no regression". To track the label, check `docs/runtime-surfaces.md` at the release tag for "An omitted or empty `include_tools` places no include restriction" instead. That gives BUG on 0.1.26 and earlier and FIXED on 0.1.27.

**Done:** marked not checkable from the wheel. The old check is in `checks/not_in_wheel/1005.py`, and #1005 is listed as `FIX_NOT_IN_WHEEL`.

**Finding (maintainer-facing):** #1085's guidance is in the `v0.1.27` tag (`docs/runtime-surfaces.md` L261-265) but not in the wheel. Runtime is unchanged by design (empty include = every eligible tool). Part 2 is not delivered.

---

## #639 recordings cannot be re-executed and failures have no layer attribution

**Tracker claim.** The label tracks #794, the explicit-denial state fix: a failed tool result whose producer set `denial_source` or `blocked_kind` is classed `denied`, not `error`. The maintainer wrote that "no universal failure_attribution schema or replay cassette was introduced. Those broader proposals remain separate and unapproved."

**Fix PR.** #794, merged 2026-11-20. First release containing it: 0.1.24 (`modules/tool/executor.py::_stamp_execution_facts`).

**Category: (e).** The label tracks #794's explicit-denial state fix. The replay re-execution and failure-attribution scope in the title was ruled unapproved.
- `checks/639.py` tests #794 only, and gives BUG on 0.1.23 and FIXED from 0.1.24.
- Nothing in any wheel re-executes a recording or adds a per-layer failure attribution, and no check claims it does.

**Finding (maintainer-facing):** none beyond the thread. A contributor already posted a published-package verification of #794 on 0.1.24.
