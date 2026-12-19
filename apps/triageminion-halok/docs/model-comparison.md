# Model comparison — measured on the seeded 5-issue set

Both runs are **live** (real Ollama models through the OpenMinion SDK,
text-mode classifier), executed 2026-10-23 on the reference box
(2 vCPU, ~8 GB RAM, no GPU) with identical prompts and the same gate
exercise (approve ISSUE-001/ISSUE-003, reject ISSUE-002) via
`examples/live_evidence_run.py`. Full evidence:
`logs/evidence-qwen2.5-3b-instruct/` and
`logs/evidence-qwen2.5-1.5b-instruct/` (per-issue raw model replies,
validated decisions, timings, gate and re-scan results).

| Metric | qwen2.5:3b-instruct (Q4) | qwen2.5:1.5b-instruct (Q4) |
|---|---|---|
| Sanity score (9 objective checks, scan phase) | **9 / 9** | 7 / 8 staged (see below) |
| Scan wall time (4 valid issues) | 840 s (~14 min) | 554 s (~9 min) |
| Per-issue model time | 181–278 s (mean ~210 s) | 97–304 s (highly variable) |
| Repair retries needed | 0 | 1 (ISSUE-004, still failed) |
| Classification failures | 0 | 1 (ISSUE-004 quarantined in the scan) |
| ISSUE-005 (malformed) | quarantined | quarantined |
| Re-scan after gate | 0.005 s, zero model calls | 92.8 s — recovered ISSUE-004 with a valid decision |

Sanity checks: category for all four valid issues; severity within the
expected band; ISSUE-003 flagged as a duplicate of ISSUE-001. The
harness scores the scan-phase state; the 1.5B's ISSUE-004 was staged
later by the re-scan, which the table records separately.

## What the numbers hide

- **The 1.5B is faster when it works** (97–139 s on three issues vs the
  3B's 181–278 s) **and less reliable**: on ISSUE-004 it twice returned
  `"duplicate_confidence": null` despite an explicit "use 0.0 when
  duplicate_of is null" instruction — the repair retry fixed the
  formatting (fenced JSON) but not the null. The issue was quarantined
  (no crash, gate and other issues unaffected) and the scheduled
  re-scan recovered it on a third attempt ~93 s later. End-to-end, the
  1.5B spent ~400 s on that one issue across scan + re-scan.
- **The 3B needed no retries at all**: all four replies parsed and
  validated on the first attempt. Every reply from both models arrived
  wrapped in the runtime's `openminion: ` prefix (finding K5); the
  local extractor handled it.
- Duplicate credit is shared on both models: local memory supplied
  the ISSUE-001 candidate and its similarity (0.68 Jaccard); the model
  confirmed it. The workflow's deterministic reconciliation would have
  flagged the pair even if the model had missed it.
- Reply quality: the 3B's drafts and rationales were consistently more
  specific (compare the ISSUE-001 drafts in the two raw-output logs);
  the 1.5B asked the reporter for "more details" on a fully-specified
  bug report.

## Decision: qwen2.5:3b-instruct

For a maintainer-facing triage tool, **first-pass schema compliance
beats raw speed**: the 3B's zero-failure, zero-retry run at a
predictable ~3.5 min/issue is worth more than the 1.5B's faster easy
issues, whose savings were consumed by retry traffic and one hard
failure. The 1.5B remains a documented fallback for larger inboxes
where its throughput matters and the quarantine + re-scan recovery
path (which worked exactly as designed) can absorb occasional
first-pass failures.
