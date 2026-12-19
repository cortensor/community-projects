# DryUndo Demo Shot List (2–3 min)

1. **0:00–0:25 — Problem & One-Click Demo:** Open the live DryUndo URL, point out the `REPLAY MODE` badge, click **Fire it for me** on `Drop customer emails` (1,204 rows lose `customers.email`, rollback `MISMATCH`).
2. **0:25–0:55 — Approval Gate (Deny & Approve):** Click **Deny** -> show real file SHA-256 unchanged (`file_unchanged: true`). Switch to `Add optional customer nickname` (`MATCH`) -> click **Approve** -> show SHA-256 changed and receipt recorded.
3. **0:55–1:25 — Cortensor State DB & Custom SQL:** Show `fixtures/cortensor.db` (`Drop Cortensor session state`, 40 rows losing `sessions.state`, `MISMATCH`) and the custom SQL dry-run check.
4. **1:25–2:05 — Real Live Model Receipt & OpenMinion 0.1.27 Findings:** Open `runs/live/receipt.json` (real OpenRouter provider, real model name, real `session_id` / `run_id`, `sdk_reported_model: "brain-orchestrator"`) and `BUILDING_BLOCKS.md` 10-block matrix.
5. **2:05–2:25 — Closing Card:** Public GitHub repo `Mzee04/dryundo`, CI green, Toyyib Olamilekan.
