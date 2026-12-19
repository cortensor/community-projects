# Building Blocks Tested — OpenMinion 0.1.26

Environment: Linux aarch64 VM (2 vCPU, 11 GiB), Python 3.11, `openminion==0.1.26` from PyPI.
Model provider: OpenAI-compatible hosted endpoint (`openai` provider adapter, custom `base_url`); the pipeline is provider-neutral.

| Building block | Used how | Result |
| --- | --- | --- |
| Declarative `Agent` | Recorder (7 tools, 3-turn session), Analyzer, Publisher | works |
| `@tool` decorator with `min_scope`/`idempotent`/`dangerous` | 7 sample tools + analyzer + publisher tools; risk metadata correctly flows into `policy.db` `risk_spec_json` | works |
| `derive_tool_risk_registry` / `derive_tool_risk_spec` | demo inventory derivation and replay-registry shape (`name` plus `name.default`) | works — dangerous fixtures correctly derive `destructive` |
| Multi-turn durable sessions (`session_id`, `resume=True`) | Recorder's check/write turns continue the same session | works — model used prior turn context correctly |
| Action policy engine (`action_policy` mode/rules) | compiled candidate applied and re-run | works — hardened re-run logged `CONFIG_RULE_AUTO`/`CONFIG_RULE_ASK` |
| `PolicyCtl` in-memory evaluation | per-invocation replay, red-team probes, before/after scorecard verdicts, monotonicity checks | works — zero mocked policy logic |
| `policy_config_from_action_policy` | candidate/base → engine config conversion | works |
| `policy.db` durable decision ledger | authoritative input to compilation | works, with two documented consumer traps: rewritten session ids and approval-pair rows |
| `stable_invocation_hash` | trace↔decision correlation | works, but hashes args exactly as passed; dual as-passed/defaults-stripped hashes were required |
| `approval_callback` | Publisher gate and recorder write gate: exact `(tool_name, args, approval_id)` | works — deny left target byte-identical; approve enabled exactly one write |
| Approval binding around the callback | trusted path equality + candidate SHA-256 + one-use grant consumption | works in unit tests and live deny/approve runs |
| `output_type` (Pydantic) | Analyzer `PolicyAuditSummary` | strict validation works; hosted small-model JSON emission was flaky and sometimes needed a repair turn |
| `forced_tools` | Publisher single-tool forcing | works with real provider |
| `OpenMinionConfig.from_dict` | candidate validation before disk writes | works — rejects globs/`tool_category` exactly as parser documents |
| Echo provider (`config init --provider echo`) | credential-free smoke test | **rough edge — silent zero-tool completion** |
| Ollama provider | local model path | **rough edge — environment-dependent on small boxes** |

## Rough edges found (details in WHAT_WE_LEARNED.md)

1. **Stored session ids are rewritten** to `<sid>::conv:<sid>:<hex>`, so exact filtering misses all rows.
2. **Bare risk-registry keys are never read** for default-method invocations; use `name.default` as the runtime deriver does.
3. **Invocation hashes include defaults exactly as passed**, so `{}` and `{"root": ""}` are different evidence rows.
4. **`policy_decisions` stores only `invocation_hash`, never sanitized arguments.** You cannot reconstruct *what* was invoked from the ledger alone.
5. **Approved write invocations log as two rows sharing one `invocation_id`** (`require_confirm` then `allow`). Correct as an audit trail, but naive consumers double-count invocations.
6. **Echo provider silently never executes tools** even with `forced_tools`.
7. **Small-model structured output needs explicit schema instructions and repair.** Strict `output_type` validation caught malformed replies correctly, but the model did not always produce valid JSON.
