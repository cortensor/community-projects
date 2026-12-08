# CorDoctor Release History

## `v0.2.0` (2026-12-06) — OpenMinion `0.1.25`, PoI/SLA Probing, Manifest Plugin & HTML Workbench

### Added
- **Cortensor Router v2 & Portal PoI/SLA Probe (`probe_cortensor_poi_sla`):** Multi-round redundant inference probing measuring `p50`/`p95` SLA latency, `EMPTY_URN_CONTENT` detection, pairwise token-cosine Proof-of-Inference (PoI) agreement, and canonical SHA-256 evidence digests.
- **Deterministic Local Cortensor Router v2 Simulator (`src/cordoctor/router_sim.py`):** Thread-safe HTTP server supporting `healthy`, `poi_drift`, `empty_urn_timeout`, and `sla_degraded` profiles for one-command reproducible testing (`cordoctor probe-router --sim-profile ...`).
- **SHA-256 Signed Router Quarantine Remediation (`quarantine_drifting_router`):** Approval-gated `@tool(min_scope="WRITE_SAFE", dangerous=True)` writes `router_quarantine.json` with a canonical `directive_sha256` and marks the drifting router quarantined.
- **Reusable OpenMinion `0.1.25` Manifest Plugin (`plugins/cordoctor_plugin.py` + `plugins/cordoctor_plugin.manifest.json`):** Declarative `ToolFamilySpec` + `REGISTRAR = build_registrar(...)` natively loaded by `APIRuntime` via `OPENMINION_PLUGIN_PATHS`, exposing `plugin.cordoctor.inspect_workspace` and `plugin.cordoctor.probe_poi_sla`.
- **OpenMinion `0.1.25` Native Session Timeline & Durable Audit Telemetry:** Extracts `openminion.cli.presentation.session_timeline` (`build_timeline`, `timeline_payload`), `group_approval_events`, `ControlPlaneAuditLog` status, sanitized `agents.json` before/after diff, and canonical `receipt_sha256`.
- **Zero-Install Interactive HTML Diagnostic Workbench (`src/cordoctor/workbench.py` → `docs/index.html`):** Self-contained GitHub Pages evidence dashboard (`cordoctor export-workbench`).
- **New Flagship Scenario (`poi-consensus-drift`)** and expanded **17 offline + 1 live** pytest verification suite.

### Changed
- Upgraded runtime & verification target from `openminion==0.1.22` to **`openminion==0.1.25`**.
- Updated regression test for upstream PR [`#771`](https://github.com/openminion/openminion/pull/771) to verify our shipped fix in `openminion>=0.1.23` (literal `""` resolves to `<data_root>/state/openminion.db`; whitespace filenames remain intact).
- Relicensed to **MIT License** for full compliance with `cortensor/community-projects`.
- Updated `docs/BUILDING_BLOCKS_TESTED.md` and `docs/WHAT_WE_LEARNED.md` with cross-version `0.1.22 → 0.1.25` verification findings, plus two new maintainer-verified upstream OpenMinion fix PRs: [`#1034`](https://github.com/openminion/openminion/pull/1034) (**Merged to `dev` `a2f7d043`**, `Refs #1029`) and [`#1033`](https://github.com/openminion/openminion/pull/1033) (`Refs #1028`).

---

## `v0.1.0` (2026-11-15) — Initial Cortensor Hackathon #5 Release (`openminion==0.1.22`)

- Built initial 5-stage diagnostic & approval-gated remediation workflow (`APIRuntime`, `Agent.run_stream`, `subagent`, Pydantic `output_type`, `approval_callback`, `MemoryBundle`, `RuntimeTurnHandle.stream`).
- Discovered original `openminion==0.1.22` `storage.path=""` SQLite crash, filed Issue [`#766`](https://github.com/openminion/openminion/issues/766), and merged upstream Fix PR [`#771`](https://github.com/openminion/openminion/pull/771) (shipped in `openminion 0.1.23`).
- Published 1m 54s narrated demo video (`v0.1.0` GitHub Release) and live sanitized run receipts.
