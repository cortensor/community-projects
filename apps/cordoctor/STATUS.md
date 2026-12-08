# CorDoctor — Project Status

- **Current Version:** `v0.2.0`
- **Status:** Active — Verified on `openminion==0.1.25` (Python 3.11 & 3.12)
- **License:** MIT
- **Maintainer:** `@pandu926`
- **Hackathon:** Cortensor Hackathon #5 (OpenMinion 0.1 Python SDK)

---

## Verified Capabilities (`v0.2.0`)

- Multi-stage OpenMinion `0.1.25` runtime workflow (`APIRuntime`, `Agent.run_stream()`, `subagent()`, `output_type` Pydantic reports, `approval_callback` with `WRITE_SAFE` + `dangerous=True`, same-session verification, and `MemoryBundle` incident runbooks).
- **Cortensor Router v2 / Portal PoI & SLA Probe (`probe_cortensor_poi_sla`):** Multi-round redundant probing computing `p50`/`p95` latency, `EMPTY_URN_CONTENT` rate, pairwise token cosine PoI consensus agreement, canonical SHA-256 evidence digests, and approval-gated SHA-256 signed `router_quarantine.json` directives.
- **Local Deterministic Cortensor Router v2 Simulator (`CortensorRouterSimulator`):** Reproducible HTTP server (`healthy`, `poi_drift`, `empty_urn_timeout`, `sla_degraded`) enabling zero-API-key offline verification via `cordoctor probe-router --sim-profile ...`.
- **Reusable OpenMinion `0.1.25` Manifest Plugin (`plugins/cordoctor_plugin.py`):** Verified SHA-256 manifest (`plugin.cordoctor.inspect_workspace` and `plugin.cordoctor.probe_poi_sla`) natively mounted via `OPENMINION_PLUGIN_PATHS` + `REGISTRAR = build_registrar(...)`.
- **OpenMinion `0.1.25` Observability Surfaces:** Captures native `SessionTimeline` (`build_timeline` / `timeline_payload`), `group_approval_events`, `ControlPlaneAuditLog` (`durable_audit_log`), and canonical `receipt_sha256`.
- **Zero-Install Interactive HTML Workbench (`docs/index.html`):** Self-contained single-file viewer for GitHub Pages and offline inspection.
- **Upstream OpenMinion Contributions (1 Merged & Shipped + 2 Maintainer-Verified Active PRs):**
  - Issue [`#766`](https://github.com/openminion/openminion/issues/766) → **Merged Fix PR [`#771`](https://github.com/openminion/openminion/pull/771)** (`3034d440`) → Shipped in official PyPI release **`openminion 0.1.23`**.
  - Issue [`#1028`](https://github.com/openminion/openminion/issues/1028) → **Fix PR [`#1033`](https://github.com/openminion/openminion/pull/1033)** (`probe_provider_session` Cortensor env overrides across `doctor`, `/health`, `onboarding`).
  - Issue [`#1029`](https://github.com/openminion/openminion/issues/1029) → **Merged Fix PR [`#1034`](https://github.com/openminion/openminion/pull/1034)** (`dev` `a2f7d043`, 18/18 CI green — `session_timeline` durable `approval.requested` / `approval.resolved` projection).

---

## Known Limitations & Roadmap

- Live Cortensor Portal/Router network testing depends on active Mainnet Full Alpha credentials; local `CortensorRouterSimulator` provides deterministic HTTP parity for offline judge verification.
- Future `v0.3.0` roadmap: live Cortensor Portal Gemma 4 benchmark matrix, scheduled daemon health-watch mode, and multi-router failover scoring.
