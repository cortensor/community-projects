# ADR-001: Use OpenMinion 0.1.26 Native Agent, Subagent, and Handoff Runtime

## Status
Accepted

## Context
- **Problem:** DriftGuard requires multi-step tool execution, strict permission gating before drafting filesystem patches, structured Pydantic outputs, and inspectable telemetry for Cortensor Hackathon #5.
- **Constraints:** Deadline is December 18, 2026 PT; Hackathon #5 directly evaluates meaningful usage of the OpenMinion 0.1 (`0.1.26`) Python SDK (`20%` weight) alongside testable building-block feedback (`25%` weight).

## Options Considered
| Option | Pros | Cons | Complexity |
| :--- | :--- | :--- | :--- |
| Custom Python loop calling OpenAI/Gemini HTTP APIs directly | Total control over retry loop | Violates OpenMinion SDK core hackathon requirement; duplicates session/approval logic | Medium |
| External orchestration framework wrapping OpenMinion tools only | Familiar external abstractions | Hides OpenMinion's `subagent`, `Handoff`, `MemoryBundle`, and `TurnTelemetry` surfaces under test | High |
| OpenMinion `0.1.26` native `Agent` + `subagent()` + `Handoff()` + `output_type` | Exercises all target building blocks natively; direct telemetry & approval support | Exposes SDK edge cases (e.g., `#1116` `@tool` Optional/Union coercion) that require careful tool schema design | Medium |

## Decision
Build DriftGuard orchestration strictly on OpenMinion `0.1.26` native primitives:
- Top-level `Agent` (`DriftCoordinator`) with `forced_tools` for deterministic initial claim scanning and `output_type=DriftAuditReport` for typed validation.
- Bounded `subagent(parent, ...)` (`EvidenceVerifier`) for isolated read-only claim verification.
- Peer `Handoff(target=...)` (`PatchDrafter`) gated behind `approval_callback` for patch proposal generation.
- `openminion.modules.memory.portability` (`MemoryBundle`, `export_bundle`, `load_bundle`, `save_bundle`), `session_id` / `resume=True`, interactive `thread_id` continuation, and `Agent(config_path=..., agent_id=..., model=...)`.

## Rationale
Using OpenMinion's first-class runtime directly fulfills the hackathon's SDK and building-block testing objectives without reinventing session persistence, approval pauses, or tool dispatch.

## Consequences
- **Positive:** Maximum rubric alignment (`45%` combined SDK usage + building-block findings), minimal custom boilerplate, automatic `AgentRunResult.stats` and `run_stream(..., on_delta=...)` telemetry capture.
- **Negative:** Coupled to `openminion>=0.1.26` runtime contracts and alpha behavior.
- **Mitigation:** Keep all domain logic (`claim parser`, `CLI help parser`, `AST inspector`, `diff formatter`) in `src/driftguard/domain/` with zero dependency on OpenMinion so business logic remains testable and portable.

## Revisit Trigger
- Revisit if OpenMinion `0.2.x` introduces breaking changes to `Agent`, `subagent`, `Handoff`, or `MemoryBundle` signatures before submission.
