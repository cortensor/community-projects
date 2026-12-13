# ADR-003: Policy-Gated Artifact Exports and Read-Only Target Sandbox

## Status
Accepted

## Context
- **Problem:** Running an AI agent on third-party or local developer repositories poses two safety risks: arbitrary shell execution/path traversal when verifying doc examples, and unapproved modification of repository files when generating patch proposals.
- **Constraints:** DriftGuard must demonstrate safe OpenMinion permission boundaries (`approval_callback` & `min_scope="READ_ONLY"`) and guarantee zero secret leakage in exported reports.

## Options Considered
| Option | Pros | Cons | Complexity |
| :--- | :--- | :--- | :--- |
| Auto-apply doc fixes directly to target repo files | Convenient when right | Unsafe if a fix misinterprets prose; bypasses OpenMinion's approval gate demonstration | Low |
| Execute Markdown code snippets verbatim via `shell=True` | Tests literally every bash snippet | Severe command-injection / side-effect risk (`rm`, network calls, mutating state) | Low |
| Strict `READ_ONLY` allowlisted verifiers + policy-gated export bundle under `.driftguard/patches/` | **Zero target repo mutation**; exercises OpenMinion pause/resume & `allow_once` approval cleanly; sandboxed execution | Requires user/operator confirmation to emit `.diff` bundles (handled cleanly via CLI flag `--approval`) | Medium |

## Decision
Enforce a strict two-zone security model:
1. **Verification Zone (`READ_ONLY`):** `verify_cli_command`, `verify_python_symbol`, and `verify_repo_path` are decorated with `@tool(min_scope="READ_ONLY", idempotent=True)`. Subprocess calls forbid `shell=True`, restrict to explicit executable/module argv arrays with `--help`/`-h`/`--version` flags, and enforce `path.resolve().is_relative_to(repo_root)`.
2. **Patch Export Zone (Policy-Gated):** Generating or writing patch bundles goes through `PatchDrafter` (`Handoff`) protected by `approval_callback` supporting `pause` (keeps the `Agent` open, returns `policy_confirmation_prompt` + `thread_id`, and prompts `[y/N]` to continue via `agent.run("yes", thread_id=...)`), `allow_once`, and `deny`. Target repository source files are **never** overwritten in-place; approved patches are written strictly as `.diff` artifacts under `.driftguard/patches/`, and `secret_redactor.py` scrubs credentials from all exported logs.

## Rationale
This satisfies real-world enterprise safety while turning OpenMinion's permission/session resume system into a visible, verifiable centerpiece of the live demo.

## Consequences
- **Positive:** Safe to run on any local repository including `openminion/openminion`; demonstrates genuine human-in-the-loop pause/resume flow.
- **Negative:** Operators must apply `.diff` artifacts manually (`git apply`) after reviewing them.
- **Mitigation:** Output standard `git apply`-ready unified diffs with clear rationale.

## Revisit Trigger
- Revisit only if a future CI/CD mode adds an explicit `--apply-verified-patches` opt-in on clean git branches.
