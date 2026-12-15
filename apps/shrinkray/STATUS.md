# STATUS

**Version:** v0.3.1 · **Status:** working, demo-verified · **License:** MIT

## Done

- 5-stage pipeline: record → compile → verify → analyze (non-fatal evidence) → apply, plus `demo` all-in-one
- 67 offline tests passing, including a sanitized real-live-run fixture
- Correct per-invocation evidence correlation across OpenMinion's rewritten session ids, approval-pair rows, and exact-as-passed invocation hashes
- Monotonic compiler: preserves base restrictions, merges risk conservatively, and verifies no inventory tool becomes looser than the base config
- Truthful scorecard from real `PolicyCtl` verdicts for the actual base and supplied candidate: live run measured 7/7 unblocked before → 4/7 after, with 100% compatibility and 100% red-team blocks
- Approval-bound publisher: exact resolved paths, candidate SHA-256, full diff display, one-use approval consumption, deny/approve paths verified live
- Hardened re-run verified live: reads logged `CONFIG_RULE_AUTO`; the write logged `CONFIG_RULE_ASK` before `EXPLICIT_ALLOW`
- Key-free demo configuration using `api_key_env: NEAR_API_KEY`
- Verification fails on incomplete argument evidence by default; `--allow-unmatched-args` is an explicit opt-out, and report outputs auto-create missing parent directories
- Analyzer payloads now carry deterministic `ledger_rows`, `logical_invocations`, and `distinct_tools` counts before model reasoning
- Local web workbench (`shrinkray ui --host 127.0.0.1 --port 8765`) for scorecard, diff, replay evidence, analyzer output, and `PublishGate`-backed approve/deny actions; browser gate verified `GATE: PASS`
- Static GitHub Pages preview uses a sanitized `snapshot.json`, disables backend-only controls, and keeps Diff / Invocations / Analyzer / Live runner evidence readable
- Wheel bundles the sanitized `fixtures/live_run` snapshot so installed `shrinkray ui` remains inspectable without a repository checkout

## Known limitations

- Argument detail requires shrinkray's trace; OpenMinion 0.1.26 persists only invocation hashes in `policy.db` (see WHAT_WE_LEARNED.md)
- Inventory for non-demo toolsets comes from `--inventory` JSON; SDK-derived inventory is implemented for the demo toolset
- Budget caps (`max_calls_per_run/tool`) are parser-validated and runtime-enforced by OpenMinion, not replayed
- The hosted small model is flaky at emitting schema-valid Analyzer JSON; validation errors are surfaced in `analysis.json` and the demo treats analysis as evidence, not as a safety gate

## Roadmap

- Policy-Drift Watchdog (cron re-verification)
- Expansion Ray (detect denied-but-needed capabilities)
- Shareable hardened-policy recipes
