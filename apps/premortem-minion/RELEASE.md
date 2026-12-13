# Release History

## v0.1.0 — 2026-12-13 (Cortensor Hackathon #5 Release)

### Added
- **3-Minion OpenMinion Swarm (`SaboteurMinion`, `BreakerMinion`, `SurgeonMinion` + `ReVerifyBreakerSubagent`)** orchestrating chaos discovery, live fault injection, `MemoryBundle` persistence, surgical patching, and post-patch re-verification.
- **Built-In `PulsePay` Demo Target** (`demo_target/billing_api.py`) exhibiting division-by-zero, null webhook dereference, negative refund acceptance, and concurrent TOCTOU double-charge race conditions.
- **Security Layer (`security.py`)** enforcing sandbox path containment, loopback-only SSRF prevention, fail-closed `ApprovalGate`, `ast.parse()` patch safety, and telemetry secret redaction.
- **OpenMinion 0.1.26 SDK Telemetry & Dossier (`telemetry.py`, `SDK_FINDINGS.md`)** capturing 7 concrete, reproducible building-block findings with exact SDK file/line citations.
- **CLI & Automated Tests (`__main__.py`, `tests/`)** covering `demo`, `run`, and `audit` subcommands plus full unit and end-to-end test coverage.

