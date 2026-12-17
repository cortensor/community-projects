# What We Learned Building on OpenMinion 0.1

Six concrete, actionable findings for the OpenMinion and Cortensor engineering teams:

1. **Expose a minimal 4-method public Memory SDK surface.**
   In `openminion==0.1.27`, building a memory-dependent application required importing internal `openminion.modules.memory` symbols via `runtime.resolve_memory_assembly(agent_id).service`. A small public API on `APIRuntime` covering `write_record`, `supersede_by_contradiction`, `export_bundle_snapshot`, and `import_bundle_snapshot` (plus typed `list_active_records`) would remove the need to pin against internal modules.

2. **Make SQLite bundle import handle self-referential supersession cycles in two passes.**
   `memory_records` enforces foreign keys on both `supersedes_id` and `superseded_by_id`. Any bundle containing a superseded pair crashes `import_bundle_snapshot` with `sqlite3.IntegrityError: FOREIGN KEY constraint failed` in both `preserve` and `regenerate` ID modes. Inserting records with nulled links first and patching remapped links in a second pass fixes both modes cleanly (verified patch included in `docs/findings/patches/0001-memory-import-two-pass-supersession-links.patch`).

3. **Scope `setup --provider cortensor-portal` to `model_connections` instead of global `providers.openai`.**
   Overwriting `providers.openai` silently redirects sibling OpenAI agents in the same workspace to Cortensor Portal (`oss-20b` + `CORTENSOR_API_KEY`). Writing Portal settings exclusively under `model_connections[].provider_config_overrides` prevents cross-agent hijacking.

4. **Stop scanning valid assistant answer text in `_looks_like_offchain_result_pending`.**
   Once `_response_has_text_or_tool_calls(payload)` is `True`, scanning non-answer metadata fields rather than `json.dumps(payload)` avoids false-positive retry storms on ordinary answers containing `"not found"` or `"s3"` (such as `"The draft runbook was not found in the shared folder"`). Verified patch included in `docs/findings/patches/0002-cortensor-pending-check-skip-answer-text.patch`.

5. **Propagate provider `timeout_seconds` into SDK turn defaults and surface Portal incident state accurately.**
   SDK calls (`Agent.run` / `submit_turn`) default to `90.00s` (`runtime.chat_turn_timeout_seconds`), which prematurely kills slow Portal/Router turns (live `/public/stats/summary` on `2026-12-16` showed `54.22%` 24h failures and `p95` pinned at the `420s` upstream timeout ceiling while `/health` still reported `"ok"`). Passing explicit `timeout_seconds` per preset and running extraction with `memory_enabled: false` cuts token usage and avoids auto-capture pollution.

6. **Forward `Agent(output_type=...)` JSON schemas to the Brain/LLM and harden `action_policy` / `task_context` contracts.**
   In `0.1.27`, `Agent(output_type=Model)` validates final text client-side without forwarding `Model.model_json_schema()` to the Brain (`openminion/api/agent.py:159-200`), `action_policy.rules` rejects glob rules (`file.*`) while system prompts still list built-in `enabled_tools`, `freshness_classify` rejects session-recall questions containing `"current"`, and `submit_turn` can leak internal `task_update` JSON fences into `final_text`.
