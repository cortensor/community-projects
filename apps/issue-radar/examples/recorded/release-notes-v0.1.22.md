# openminion/openminion — v0.1.22

## Highlights
- Runtime audit events are persisted, including kill-switch interventions (#914).
- A manual `memctl consolidate` command runs one memory-consolidation cycle (#916).
- Approval requests are durable and include a restart-safe pending list (#911).

## Added
- Persist runtime audit events and kill-switch interventions
- Add manual memory consolidation
- Persist approval requests

## Fixed
- Fail fast on cross-thread shared-runtime handoff tool registration
- Fail closed when the closure judge raises
- Remove Pyodide from the sandbox registry and mark it untrusted
