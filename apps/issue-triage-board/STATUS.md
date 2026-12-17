# Project Status – issue‑triage‑board

- **Version**: v0.1.0 (2026‑12‑14)  
- **Owner**: @JUNNN26  
- **Status**: **active** – usable for offline fixtures and live GitHub repos (with a personal access token).  
- **Roadmap**:
  - **v0.2.0** (target Jan 2027)
    - Add optional `--tools-proof` auto‑enable for reliable providers.
    - Implement per‑turn latency telemetry (`--log-metrics`).
    - Provide a richer memory‑diff renderer.
    - Refine approval‑callback ergonomics (`@requires_approval` decorator).
  - **v0.3.0** (target Mar 2027)
    - Support delegation to sub‑agents for large repos (>200 issues).
    - Add optional integration with Cortensor Portal (once access granted).
- **Known Issues**:
  - High latency on free providers (60‑240 s per issue turn).  
  - `fetch_issues` tool may timeout; use fixture or `--tools-proof`.  
  - `NO_PROXY` with bracketed IPv6 crashes; set `NO_PROXY=localhost,127.0.0.1`.  
  - Occasionally the model returns `task_update` JSON; a single retry mitigates it.
