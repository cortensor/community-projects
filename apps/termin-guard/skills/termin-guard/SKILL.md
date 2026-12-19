---
name: termin-guard
description: Check an Indonesian termin (progress-payment) claim against a contract milestone schedule; deterministic tool decides payable %, model explains, report write is approval-gated.
---
# TerminGuard
1. Collect schedule (milestones, weight_pct summing to 100, evidence_required),
   claimed milestone + claimed_pct, evidence list.
2. ALWAYS call `check_termin_claim` first; quote payable_pct_of_contract and
   decision exactly. Never invent percentages.
3. Name missing evidence plainly; 50% is held until it arrives.
4. Write the report only via `write_claim_report` after approval.
