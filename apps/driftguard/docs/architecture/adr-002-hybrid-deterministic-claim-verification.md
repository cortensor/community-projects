# ADR-002: Hybrid Deterministic Claim Verification Paired With LLM Triage

## Status
Accepted

## Context
- **Problem:** Checking whether Markdown documentation matches actual CLI flags, Python exports, and file paths cannot rely solely on LLM reading because models frequently misremember flag syntax or invent nonexistent options. Conversely, pure regex linters cannot interpret doc intent or write clean diff fixes.
- **Constraints:** Zero false-positive drift accusations (`AG-01`); execution speed under `10s` for deterministic checks; clear evidence (`expected` vs. `actual`) suitable for maintainer issue reports.

## Options Considered
| Option | Pros | Cons | Complexity |
| :--- | :--- | :--- | :--- |
| Pure LLM doc-vs-code review | Zero parser maintenance | High hallucination rate; non-reproducible verdicts; huge token usage reading whole repos | Low |
| Pure static regex linter | Fast, 100% deterministic | Cannot distinguish illustrative placeholders from broken examples or generate contextual `.diff` fixes | Medium |
| Hybrid deterministic parser + read-only ground-truth `@tool` verifiers + LLM agent triage | **Grounded `expected` vs. `actual` facts**; low token cost; agent writes human-readable triage & patch diffs | Requires maintaining scoped parsers for Markdown, `--help` output, and Python AST | Medium |

## Decision
Separate fact extraction/verification from LLM reasoning:
1. `domain/markdown_claim_parser.py` extracts bounded `CLI_COMMAND`, `PYTHON_IMPORT`, and `REPO_PATH` claims with exact line numbers and skips synthetic placeholders (`<arg>`, `[OPTIONS]`).
2. `tools/` wraps deterministic verifiers (allowlisted `--help` capture, Python AST inspection, sandboxed path existence check) as OpenMinion `@tool(min_scope="READ_ONLY", idempotent=True)` functions.
3. OpenMinion agents only triage verified mismatches and draft fixes grounded in `EvidenceRecord` payloads.

## Rationale
Every reported `DRIFT` verdict is backed by reproducible deterministic tool output rather than model guesswork, directly improving working functionality (`25%` rubric weight) and demo clarity (`20%`).

## Consequences
- **Positive:** Near-zero false positives, offline unit testability without LLM tokens, reproducible proof logs for maintainers.
- **Negative:** Scoped to Markdown docs plus Python/CLI targets in v1.0.
- **Mitigation:** Structure verifiers behind small single-purpose interfaces so additional claim types (e.g., REST OpenAPI specs) can be added cleanly post-hackathon.

## Revisit Trigger
- Revisit if DriftGuard expands beyond Python packages and CLI documentation in v2.0.
