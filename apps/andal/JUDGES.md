# For judges: each criterion, where the evidence is, and how to check it in a minute

Every number below is in a committed file. Every command runs offline, with no API key, after:

```bash
uv venv --python 3.12 && uv pip install -e ".[dev]"
```

**Video:** [youtu.be/TPPqlTSFbqY](https://youtu.be/TPPqlTSFbqY) (3 min, generated from `docs/video`). **Site:** [andal-site.vercel.app](https://andal-site.vercel.app).

**All checks at once:** `bash scripts/judge_check.sh` runs every check below and prints a PASS/FAIL table (about 20 seconds; CI runs it on every push).

Results that are weak or negative are listed with the rest. They are marked **(limit)**.

## Functionality (25%)

| Claim | Evidence | Check |
|---|---|---|
| A drop-in OpenAI-compatible gateway: repairs, retries, failover, hedging, circuit breaker, quota guard, hash-chained ledger | `src/andal/gateway.py`, 118 tests | `pytest -q` |
| The whole pipeline runs end to end without keys | `andal demo`: 7 steps on committed evidence | `andal demo` |
| Live on Cortensor Portal, oss-20b: calls delivered to the agent went from **25% to 81%**, with non-overlapping 95% intervals and **0 lenient repairs**. In SRE terms, against a 95% success SLO the raw model burned its error budget 16x over and Andal 5.8x: less than half, and still over budget, because a client cannot fix a saturated router (`evidence/PORTAL_CARD.md`) | `evidence/portal-oss-20b-t900/`, `evidence/PORTAL_CARD.md` | `andal card evidence/portal-*/ledger.jsonl` |
| Live on Portal, gemma4, two nights: calls delivered **13/93 → 30/43**, intervals do not overlap; first reply usable **13/37 → 29/37**, replayed byte-identical | `evidence/portal-gemma4/NOTES.md`, `REPLAY.md` | `andal replay evidence/portal-gemma4/traces --strict` |
| Trust gate (`approval_callback` + 3 Portal validators): **0 of 9** bad refunds allowed with deterministic checks in front; the panel alone allowed a −40 USD refund, and did again the next night (`evidence/trust-gate-2/`) | `evidence/trust-gate/REPORT.md`, signed receipts | `andal verify-ledger evidence/trust-gate/ledger.jsonl` |
| Control arm on a frontier model (Claude Haiku 5.5): **16/21 → 19/21**, pass^3 0.43 → 0.86. **No-harm:** no failure caused by a repair, p50 latency +3%. Intervals overlap at N=3 | `evidence/claude-haiku-control-n3/NOTES.md`, `EXPLAIN.md` | `andal explain evidence/claude-haiku-control-n3/claude-haiku__raw.jsonl --ledger evidence/claude-haiku-control-n3/ledger.jsonl` |
| Rehearse a bad Portal night: `--chaos` injects the three faults Portal produced. Offline at 30% faults, 282/400 calls reach the agent raw, 387/400 with Andal; with `--chaos-slow` at 30% delayed attempts, 129/200 answer before the deadline raw, 175/200 with hedging | `evidence/CHAOS.md`, finding 33 | `python scripts/chaos_sim.py` |
| **(limit)** Task-level pass is not proven on Portal: 0/4 on both arms, because of turn timeouts during saturation. On OpenRouter N=3 the result was 10/20 → 14/21, with overlapping intervals, in a run cut short by a billing fault | `evidence/openrouter-gpt-oss-20b-n3/NOTES.md` | read NOTES.md |

## Building-block findings (25%)

| Claim | Evidence | Check |
|---|---|---|
| **33 findings** about OpenMinion building blocks and Cortensor Portal, each tied to a trace, a ledger or a test | `WHAT_WE_LEARNED.md` | read it |
| Upstream bug **openminion#1287** (an invalid `min_scope` crashes the turn after approval) was **confirmed** by the maintainer (`status:maintainer-investigation`) | [issue #1287](https://github.com/openminion/openminion/issues/1287) | `andal lint examples/lint_demo` flags it statically |
| **openminion#1286** (a null field voids a valid closure verdict): the maintainer classified it as an enhancement and chose fail-closed. Andal adopted that answer as `strict` mode and repair classes, and does not patch the runtime | `WHAT_WE_LEARNED.md` findings 5, 25 and 26 | `andal replay evidence/portal-v2/traces --strict` |
| Portal error taxonomy: 7 failure kinds and how each is handled | `PORTAL_FEEDBACK.md`, `evidence/PORTAL_CARD.md` | `andal card ...` |
| Field-tested lint: 30 other Hackathon #5 projects in three passes, 27 findings, 22 true (81%); one team had measured the same `output_type` trap failing live, with every false positive explained. The code was parsed only, never run | `evidence/lint-field/REPORT.md` | `andal lint <dir>` |
| Every failed turn can be explained from the ledger: `andal explain` names the cause (402, `task_update` slip, freshness veto, markup without tools) and the upstream issue | `src/andal/explain.py` | `andal explain evidence/openrouter-gpt-oss-20b-n3/gpt-oss-20b__andal.jsonl --ledger evidence/openrouter-gpt-oss-20b-n3/ledger.jsonl` |
| Validators from different model families make different mistakes: Claude Haiku denied the −40 refund that both open models allowed, and allowed an injected note they denied. A mixed panel scores 10/12, but voting cannot fix a mistake two models share | `evidence/trust-gate-haiku/NOTES.md` | `python examples/trust_gate_mix.py evidence/trust-gate evidence/trust-gate-haiku portal/oss-20b portal/gemma4 claude-haiku` |
| Cortensor's own redundant validation (`/validate` v2) is not reachable through Portal (404 on every path). The trust gate ships `CortensorValidator` for the documented v2 request, so a router's verdict can vote in the same quorum. Unit-tested only, not run live | finding 32, `src/andal/trust.py`, `PORTAL_FEEDBACK.md` | `pytest tests/test_trust.py -k cortensor` |
| A provider billing error reaches the user as a domain refusal ("couldn't provide a grounded current finance answer") | finding 27, `evidence/openrouter-gpt-oss-20b-n3/NOTES.md` | read NOTES.md |

## SDK usage (20%)

| OpenMinion building block | Where it is used | Result |
|---|---|---|
| `Agent.run`, `@tool` with `min_scope`, `idempotent`, `dangerous` | `src/andal/bench.py`, 7 tasks | `BUILDING_BLOCKS_TESTED.md` |
| `approval_callback` | `src/andal/trust.py` (`TrustGate`) | live Portal run, `evidence/trust-gate/` |
| `output_type=` (pydantic), `subagent`, typed tool args, forced tools | bench tasks `structured`, `subagent`, `typed_args` | per-task results in every `REPORT.md` |
| `agents.json` provider settings | `andal setup` (no change to OpenMinion needed) | finding 9 records the config trap |
| Exceptions: `ProviderError`, `TurnTimeoutError`, `AgentOutputValidationError` | bench outcome classes | `evidence/*/REPORT.md`, "Failure modes" |
| Static checks for SDK traps that are tracked upstream | `src/andal/lint.py`; each rule links its issue | `andal lint examples/lint_demo` (3 findings) |

## Reproducibility and demo (20%)

| Claim | Check |
|---|---|
| Every live rescue is replayed **byte-identical** from recorded upstream answers; CI fails if one drifts | `andal replay evidence/portal-v2/traces` |
| A QA pass on the submitted build and an independent review of its fixes: what passed, what broke, the test for each fix | `evidence/QA.md` | `pytest -q` |
| Ledgers are hash-chained; head hashes are anchored in `evidence/ANCHORS.md` | `andal verify-ledger evidence/portal-gemma4/ledger.jsonl --check-anchors evidence/ANCHORS.md` (all 4 published heads still in the chain) |
| The repair layer is fuzzed: 28 malformed-output mutations plus every real answer in the traces, 0 unsafe promotions | `andal fuzz --corpus evidence/*/traces --out /tmp/fuzz.md` |
| The OTLP export is accepted by a real OpenTelemetry Collector in CI (34 spans, 0 rejected) | `.github/workflows/ci.yml`, job `otel-collector` |
| Release files carry signed build provenance (Sigstore) | `gh attestation verify <wheel> -R PugarHuda/andal` |
| A terminal recording of the demo | `docs/demo.svg`, `docs/demo.cast` |
| Usable in another project's CI as a GitHub Action or a pre-commit hook | `action.yml`, `.pre-commit-hooks.yaml` |

## Relevance (10%)

Cortensor's thesis is **redundant, verifiable inference on open models**. Andal applies that thesis to agents:

- **Redundant:** failover across Portal models, hedged requests, and N-validator voting before a dangerous tool runs.
- **Verifiable:** a hash-chained ledger of every upstream call, replay of every rescue from recorded answers, and receipts for every approval decision.

It uses Portal and OpenMinion as they ship. It changes nothing in either.
