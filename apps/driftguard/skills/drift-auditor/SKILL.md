---
name: drift-auditor
description: Audit Markdown documentation against live CLI help output, Python AST exports, and repository file paths using deterministic verification before proposing non-destructive patch diffs.
---

# DriftGuard Documentation Drift Auditor Skill

Follow this workflow whenever auditing a codebase for Documentation-to-Code Drift:

1. **Scan First (`scan_markdown_claims`):** Extract concrete `cli_command`, `python_import`, and `repo_path` claims with exact line numbers from Markdown documentation. Ignore structural placeholder tokens (`<arg>`, `[OPTIONS]`, `{id}`).
2. **Verify Ground Truth (`READ_ONLY` only):**
   - Run `verify_cli_command` (`--help` introspection, never `shell=True`) to validate documented flags and required options.
   - Run `verify_python_symbol` (safe Python AST parsing) to verify public exports in `__all__` or `_LAZY_EXPORTS`.
   - Run `verify_repo_path` (canonical root sandbox) to check referenced file/script paths.
3. **Never Hallucinate Drift:** Only classify a claim as `DRIFT` when a verifier tool reports an explicit discrepancy (`expected` vs. `actual`).
4. **Gate All Writes (`write_patch_bundle`):** Transfer confirmed `DRIFT` items to `PatchDrafter` (`transfer_to_patch_drafter`) behind `approval_callback`. Never mutate target repository files directly; write `.diff` proposals strictly under `.driftguard/patches/`.
5. **Preserve Baselines:** Save verified claim baselines and waived items in `MemoryBundle` snapshots so repeat audits track drift over time.
