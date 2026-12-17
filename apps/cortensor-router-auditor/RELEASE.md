# Release History

## v0.1.0 (2026-12-16)
- Initial release for Cortensor Hackathon #5 ("Beyond Agents: Building the Intelligence Layer").
- Implemented 3-stage OpenMinion 0.1 workflow (`gatherer` READ_ONLY tools -> `verdict_synth` Pydantic `AuditVerdict` -> bounded `subagent` reviewer -> approval-gated `WRITE_SAFE` packet writer).
- Added Cortensor/OpenAI endpoint reachability probe, tool-schema 4K/8K token & duplicate `$defs` detector, and SQLite audit ledger.
- Added reproducible SDK repros (`repros/`), live provider receipt capture (`examples/`), and 1080p MP4 demo generator (`scripts/make_demo_video.py`).
