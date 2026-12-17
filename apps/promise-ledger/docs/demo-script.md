# Demo Script (Recorded Walkthrough Runtime: 3m 54s - https://youtu.be/n1dNXR4Iph8)

Run against the 4-week synthetic corpus (`examples/corpus/`) via the zero-dependency Web UI (`python -m promise_ledger ui`) backed by SQLite + `gemini-3.5-flash-lite`.

## Scene 1: Commitment Register & Character-Span Traceability (0:00 - 1:03)

1. Open View 1 (`Register [1]`) showing `4 flagged · 4 open · 1 closed`, `chain verified` badge, and master-detail timeline (`c-01` Freeze v2.4 API schema `2026-12-04 -> 2026-12-11 -> 2026-12-18 != 2026-12-11`).
2. Click evidence on `c-01`: the source note pane verifies the file SHA-256 on disk (`on disk: verified`) and highlights the exact line span in `2026-W51`.
3. Inspect `[OVERDUE] c-03` (`5d late`) and `[MOVED] c-05` (`+3d`), then return to `c-01`.

## Scene 2: Grounding & Reconciliation Gate Sandbox (1:03 - 1:51)

1. Switch to View 2 (`Grounding Gate [2]`, zero DB writes).
2. Click **Fixture 2 (Quote vs due contradiction)** (`due_contradicts_quote`) showing rejected rewrite from `2026-12-11` to `2026-12-25` with red inline span underline.
3. Click **Fixture 3 (Version bait v2.4)** proving `v2.4`, `W51`, and `48h` are excluded as calendar dates (`due_unverified`).

## Scene 3: Live `gemini-3.5-flash-lite` Approval Gate & Grounded Ask (1:51 - 2:44)

1. Switch mode selector to `Live (gemini-3.5-flash-lite)` on `c-01` and click **Draft Nudge**.
2. Inspect the `ApprovalBroker` panel (`target: outbox/c-01.md`, byte size, `args_sha256` hash binding) and click **Deny (0 bytes)** -> `outbox/` stays empty (`0 files`).
3. Click **Draft Nudge** again and click **Approve and write** -> `outbox/c-01.md` writes atomically with verified bytes and SHA-256.
4. Submit the sticky **Ask ledger** question about `c-01`; OpenMinion `submit_turn` streams sanitized status events and returns clean prose grounded in `2026-12-18` vs restated `2026-12-11`.

## Scene 4: Dark Mode Memory Diagnostics & Three-Layer Attribution (2:44 - 3:28)

1. Toggle **Dark** mode and switch to View 3 (`Memory Diagnostics [3]`).
2. Run **Handover Check** showing the live upstream `openminion==0.1.27` SQLite FK `IntegrityError` absorbed and rebuilt cleanly from ledger (`4 active == 4 open`, `0` partial records).
3. Run **Attribution Check** (`L1 Ledger` -> `L2 OpenMinion Store` -> `L3a Context` -> `L3b Model`), then walk through upstream bug cards `openminion/openminion#1208`-`#1211`.

## Scene 5: Closing Verification Card (3:28 - 3:54)

1. Show final verified summary: deterministic SQLite ledger + grounded gate + `ApprovalBroker` + `MemoryMirror` recovery (`48 passed, 4 strict xfailed`, `ruff 0`, GitHub Actions `4/4`, `cortensor/community-projects#225`).
