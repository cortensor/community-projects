# Building Blocks Tested — TriageMinion

What we used, what worked, what did not. Evidence lives in
`logs/phase1-real-model.md`, `logs/evidence-*/`, and
`findings/findings.md` (finding IDs referenced as F*/K*).

| Building block | How TriageMinion exercises it | Worked? | Evidence |
|---|---|---|---|
| Agent execution | `Agent` context manager, one `run()` per issue, per-run `timeout_seconds=900`, provider profile from `openminion setup` (Ollama preset) | ✅ Yes — genuine model-backed turns complete end-to-end at zero cost | `logs/evidence-*/evidence.json`, Phase 1 log |
| Models / provider profiles | `ollama` preset with two local models (qwen2.5 3B / 1.5B instruct); swap = config change + `OPENMINION_HOME` switch, zero code change | ✅ Yes | `docs/model-comparison.md` |
| Sessions | Fresh session per issue/attempt for isolation; session IDs recorded in raw evidence | ✅ Yes, used inversely to the usual pattern (isolation, not continuity) — see `docs/sdk-workflow.md` | raw outputs in evidence runs |
| Structured output (`output_type`) | Tested exactly as documented (`examples/real_model_check.py`) | ❌ **No** — returns prose, raises `AgentOutputValidationError` after ~11 min; official example dies on an uncaught 90 s `TurnTimeoutError` | Finding K2, K4; `logs/real-model-check.json` |
| Memory (project store + SDK `MemoryBundle`) | Durable JSON memory of finalized decisions drives cross-run dedup; export via the public `MemoryBundle` type | ✅ Yes, with a discoverability caveat (companion helpers not exported — K1) | `tests/`, `export-memory` command |
| Permissions / approval posture | Model output staged as proposals; explicit human approve/reject gate before any finalized write (mirrors the config's `default_action=require_confirm` posture) | ✅ Yes (enforced at the application layer — stated honestly in `docs/sdk-workflow.md`) | `tests/test_workflow*.py`, evidence gate results |
| Diagnostics (`doctor`, `status`, readiness) | `openminion doctor --check-turn` during setup and Phase 1 | ✅ Yes — it surfaced the proxy-related provider failure before project code did | `logs/doctor-check-turn*.log` |
| Scheduling pattern | Re-scan entry point (`examples/scheduled_rescan.py`) that stages only new/changed work and can never approve | ✅ Yes as an entry point; the SDK's internal task store was not exercised and is not claimed | `tests/test_workflow_edges.py` |
| Tools (`@tool`) | Evaluated; deliberately not in the product path | ⚠️ Trust caveat: the flagship example under `echo` exits 0 while the forced tool never fires (F2) | Recon §4–§5 |
| Delegation / subagents | Evaluated in recon (concept B); not used | ⚠️ Not viable under measured latency: every extra provider call costs ~2–6 min on CPU | Phase 1 fallback assessment |
| Cortensor Portal provider | Not used (access is team-issued, coordination still TBD) | ⏸ Untested by us; team-documented instability recorded as F3 | Recon §3 |
| Error surface (`ProviderError`, `TurnTimeoutError`, `AgentOutputValidationError`) | All three encountered and handled/logged during Phase 1 and this build | ✅ Typed errors are genuinely useful — when they are raised; the gap is the timeout that escapes uncaught (K4) | Findings K2–K4 |

## Headline results

- A real, zero-cost, model-backed agent workflow **does** run on
  modest CPU hardware through OpenMinion — after two configuration
  barriers are removed (proxy-sensitive HTTP client behaviour in
  sandboxed environments, and a 60 s provider timeout that is
  incompatible with the runtime's own prompt sizes; K3).
- The documented structured-output path is the one block that did not
  work as advertised on the only credential-free provider; the project
  demonstrates a local extraction + validation pattern that does
  (K2, `src/triageminion/parse.py`).
