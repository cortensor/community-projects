# triagegate release history

## `v0.1.0` (2026-12-18), OpenMinion `0.1.24`

- First release for Cortensor Hackathon #5.
- Two-stage triage: classification with read-only tools and typed output, then label or close proposals.
- Policy gate in `approval_callback` with a label allow list, close approval flag and security-issue write denial.
- Hash-chained audit log (`audit.jsonl`) and model-free `verify` command (V1–V4).
- Secret-pattern redaction for issue text.
- Follow-up run in the same `session_id` that shows the policy denying a new label outside the allow list.
- Offline replay demo (`scripts/demo_offline.sh`) and real-model demo script (`scripts/demo_live.sh`).
- 45 tests, repository secret and path scan (`scripts/check_secrets.py`).
- Notes: `BUILDING_BLOCKS_TESTED.md` and `WHAT_WE_LEARNED.md`.
