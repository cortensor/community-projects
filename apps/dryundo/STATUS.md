# Status

Version v0.1.0. The judge demo is live as a local server and as this repository.

## What is live

- Replay Mode in the web UI. One button. No API key.
- Real SQLite copy, SHA-256 checksum, row-loss diff, rollback MATCH / MISMATCH / DOWN_FAILED / UP_FAILED, and Approve / Deny.
- Deny checks the real file bytes. Approve writes the up SQL and a receipt.
- Session rule carried across a second migration in the same project.
- OpenMinion 0.1.27 echo stamp on receipts when the SDK imports. Echo does not choose the verdict.
- Labelled benchmark committed under `runs/benchmark/`.
- `openminion doctor` and `doctor --check-turn` for the echo profile, committed under `runs/doctor/`.

## Replay vs live model

| | Replay (this environment) | Live |
|---|---|---|
| SQLite copy, diff, checksum, file hash | Runs | Runs (same engine) |
| Down SQL | The fixture's down SQL, or SQL the operator pastes | `subagent` rollback-author, then the same checksum proof |
| Verdict sentence | `dryundo/replay.py` | `Agent(..., output_type=MigrationVerdict)` |
| Approval | Browser gate, then the engine writes or does not | `approval_callback` on `agent.run` for `apply_migration` |
| Receipt ids | Echo `session_id` / `run_id` / `thread_id` when the stamp succeeds, otherwise `replay-` ids marked `openminion_ids: false` | The live turn's ids |

Live mode is wired through `DRYUNDO_PROVIDER`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, and `CORTENSOR_API_KEY`. It was not executed. No key was present, and no model trace was invented.

## Roadmap

- Run the same suite on one live model and commit that trace next to the replay trace.
- Postgres, using the same checksum idea on a scratch schema rather than a file copy.
- Let a live rollback-author propose down SQL, then keep the checksum as the only proof.

## Limits

SQLite only. Custom SQL cannot attach another database or write the file out with VACUUM INTO. A session can keep 40 projects. The proof covers the data in the copy at dry-run time. A restart of the server drops project files (they live under `/tmp` or `DRYUNDO_WORKSPACE`). The hosted process, if the platform's disk is ephemeral, behaves the same way: run the demo again after a restart. Replay text is not a model's opinion.
