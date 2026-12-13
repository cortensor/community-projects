# Release Notes - Cortensor PoI Sentinel

## v0.1.0 - 2026-12-12
- Initial release for Cortensor Hackathon #5 (`openminion==0.1.26`).
- Implemented Cortensor/OpenMinion config & secret hygiene scanner (`scan_workspace_config`).
- Implemented multi-endpoint PoI consensus probing (`probe_poi_consensus`) and grounding verifier (`verify_evidence_claims`).
- Implemented policy-gated report writer (`write_audit_report`) with `approval_callback` and `APIRuntime.submit_turn()` approval streaming.
- Added offline `MockCortensorRouter`, comprehensive `pytest` suite, `PRODUCT_FEEDBACK.md`, `BUILDING_BLOCKS_TESTED.md`, `WHAT_WE_LEARNED.md`, `DEMO_SCRIPT.md`, and `PR_INSTRUCTIONS.md`.
