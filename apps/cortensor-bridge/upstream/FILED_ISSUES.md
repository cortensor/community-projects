# Filed Upstream OpenMinion Issues and Fix PRs

- **Account:** `@Terrakin99`
- **Starred:** `https://github.com/openminion/openminion`
- **OpenMinion Fork:** `https://github.com/Terrakin99/openminion`
- **Community Projects Fork:** `https://github.com/Terrakin99/community-projects`
- **Discord Triage Policy (`Ryuma`, `#build-ground`):** Generalized issues and fix PRs targeting `dev` are open for triage.

## Filed Issues & Generalized Fix PRs (`dev`)

- **#1009**: [api: APIRuntime.submit_turn() rejects omitted session_id and drops target](https://github.com/openminion/openminion/issues/1009) -> **Fix PR #1013**: https://github.com/openminion/openminion/pull/1013 (`fix(runtime/ingress): preserve payload target and allow omitted session_id in submit_turn`)
- **#1010**: [llm(cortensor): CortensorProvider fails on top-level "message" with valid choices and overrides explicit max_output_tokens below 4096](https://github.com/openminion/openminion/issues/1010) -> **Fix PR #1014**: https://github.com/openminion/openminion/pull/1014 (`fix(llm/cortensor): allow benign top-level message with choices and honor explicit max_output_tokens`)
- **#1011**: [plugins: _build_default_plugin_registry() ignores APIRuntime home_root when OPENMINION_PLUGIN_PATHS is unset](https://github.com/openminion/openminion/issues/1011) -> **Fix PR #1015**: https://github.com/openminion/openminion/pull/1015 (`fix(runtime/plugins): pass runtime home_root to default plugin discovery`)
- **#1012**: [api: APIRuntime.submit_turn(deliver=False) silently replays Turn 1 on subsequent turns for the same session_id](https://github.com/openminion/openminion/issues/1012) (held pending maintainer design confirmation because `tests/api/test_agent_sessions.py:75-100` currently asserts pending-delivery replay when `caller_handles_delivery` is unset)

## Maintainer Triage & Proposal Status (2026-12-06)

- **Maintainer Verification (`@wireindevice`):** Independently reproduced and confirmed all 4 issues (`#1009`–`#1012`) on `dev` (`e2689d8e`). Flagged `#1012` as high-priority. Core/provider implementation hold is active; earliest unanswered follow-up is `2026-12-13 UTC`; no paid reruns needed.
- **Draft PRs (`open`, `isDraft: true`):** PRs `#1013`, `#1014`, and `#1015` converted to Draft via GraphQL on `2026-12-06` pending contract sign-off and hold lift.
- **Posted Proposals (`Terrakin99`, `2026-12-06 UTC`):**
  - `#1011`: https://github.com/openminion/openminion/issues/1011#issuecomment-7458906764
  - `#1009`: https://github.com/openminion/openminion/issues/1009#issuecomment-7458937938
  - `#1010`: https://github.com/openminion/openminion/issues/1010#issuecomment-7458975034
  - `#1012`: https://github.com/openminion/openminion/issues/1012#issuecomment-7459015141
- **Auth Note for Future Chats:** Windows User-scope `TERRAKIN_GITHUB_TOKEN` is the classic `ghp_` token (`repo` scope). If a shell's `$env:TERRAKIN_GITHUB_TOKEN` inherits an older fine-grained token, read `[System.Environment]::GetEnvironmentVariable('TERRAKIN_GITHUB_TOKEN', 'User')`.
