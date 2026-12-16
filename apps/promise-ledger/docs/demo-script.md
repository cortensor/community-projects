# Demo Script (Target Runtime: 2m 45s)

Keep the terminal font large (16pt+), clear the screen before recording, and run against the synthetic 4-week corpus (`examples/corpus/`). You can either narrate the CLI directly or walk through the three focal moments in the local Web UI (`python -m promise_ledger ui`) alongside a second pane showing live logs/tests.

## Focal Moment 1: Grounded Extraction & Deterministic Board (0:00 – 0:55)

1. Show `examples/corpus/week-03.md` and `week-04.md` side by side (`release-lead` moves `c-01` to `2026-12-18` in W50; `backend-lead` cites stale `2026-12-11` in W51).
2. Run interactive review on a single note directory without `--yes` (showing the full grounded plan table and `[y/N]` prompt), then run the full 4-week ingest + board:
   ```bash
   python -m promise_ledger ingest examples/corpus --preset gemini --yes
   python -m promise_ledger board --as-of 2026-12-16
   ```
3. Point out the 4 flags (`CONFLICT`, `OVERDUE`, `MOVED`, `SILENT`), highlighting `[CONFLICT] c-01` with **both verbatim quotes** and SHA-256 note prefixes.

## Focal Moment 2: Approval-Gated Dangerous Tool (0:55 – 1:40)

1. Run nudge with deny (default) and highlight `approval_events` showing `write_nudge` with `allowed: false`, `approval_id`, and `outbox/` empty (`0` files):
   ```bash
   python -m promise_ledger nudge c-01 --as-of 2026-12-16 --preset gemini
   ```
2. Run nudge with `--allow`, highlight `allowed: true` + the new `approval_id`, and display `outbox/c-01.md`:
   ```bash
   python -m promise_ledger nudge c-01 --as-of 2026-12-16 --preset gemini --allow
   ```

## Focal Moment 3: Handover Absorbs Real Upstream FK Crash + Attribution (1:40 – 2:45)

1. Run cross-runtime handover:
   ```bash
   python -m promise_ledger handover --preset gemini
   ```
2. Highlight the JSON output:
   - `"upstream_import_succeeded": false`
   - `"upstream_error": "IntegrityError: FOREIGN KEY constraint failed"`
   - `"rebuilt_from_ledger": true`
   - `"target_active_count": 6`
3. Run three-layer attribution first cleanly (`5/5 consistent`) and then with `--inject skip-supersede` (showing `c-01` and `c-05` flipping to `store_divergent`), followed by `pytest -q`:
   ```bash
   python -m promise_ledger attribute --preset gemini
   python -m promise_ledger attribute --preset gemini --inject skip-supersede
   pytest -q
   ```
4. Close on the 4 strict `xfail` regression tests and the two verified fix patches under `docs/findings/patches/`.
