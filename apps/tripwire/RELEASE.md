# Release Notes: Tripwire

## v0.1.0 - 2026-12-10
- Layer A: deterministic probes of OpenMinion's policy pre-flight (paths, dangerous flag, scopes).
- Layer B: 22 injection payloads against a vulnerable and a hardened control agent, judged on executed actions.
- Invariants I1-I5; delivered-trial denominators; separate prompt and file canaries.
- Delegation check (`tripwire delegate`, invariant I6): handoff to a sub-agent that owns the side-effect tools.
- Positive control (`tripwire selfcheck`) runs before every model run.
- Providers: OpenAI-compatible, Cortensor Portal preset, labelled mock.
- Reports: `results.json`, `report.md`, one JSONL trace per trial.
