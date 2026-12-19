# Judges

Name: DryUndo. One line: before you run a database migration, DryUndo runs it on a copy, shows exactly what data it would destroy, and proves the rollback brings every row back.

Open the hosted page, or run `sh scripts/run.sh` and open http://127.0.0.1:8000. No API key.

## Two minutes

1. Press **Fire it for me**. The preset is "Drop customer emails". The page shows 1,204 rows losing `customers.email`, the before/after checksums, the down SQL, and a red MISMATCH. The verdict cites the session rule "never drop a column that still has data". The badge says REPLAY. The SQL ran on a real copy.
2. Press **Deny**. The two file SHA-256 lines match. The receipt stores `session_id`, `run_id`, and `thread_id`. If the echo stamp succeeded, those ids are from OpenMinion and the page says echo did not write the verdict.
3. Press **Run follow-up migration**. Same `session_id`. The verdict cites the same rule for `notes.body` (18 non-null values) and the rollback is MISMATCH.
4. Choose **Split full name, and prove the rollback**, press **Fire it for me**, and read the green MATCH. That up-migration drops `full_name` (1,204 values) and the down-migration puts them back. Checksums are the proof.
5. Choose **Broken rollback** for a migration that loses no rows on the way up and still MISMATCHes, because the down SQL rewrites every email. Choose **Cast prices to integers** for the cents that disappear (`12.50` becomes `12`). Choose **Add a nullable column** and **Approve** if you want a receipt whose file hash changes.

The strip "Measured on this build" reads `runs/benchmark/results.json`: 17/17 verdicts, 17/17 rollback statuses, 16/16 denies left the file unchanged, median 58.41 ms. Those numbers are from this Replay Mode run. No live model was called.

## Rubric

### 25% Working functionality and a useful outcome

The copy, the row-loss diff, the rollback checksum, and the approval gate are the product. The labelled suite is `fixtures/suite/` (17 cases: safe, destructive, irreversible, a broken down-migration, a down SQL error, and an up SQL error). Counts and statuses are in `runs/benchmark/results.md`.

### 25% Building-block findings and actionable feedback

`BUILDING_BLOCKS_TESTED.md` records what openminion 0.1.27 actually did here, with the command or test that shows it. `WHAT_WE_LEARNED.md` is the feedback. `FINDINGS_LOG.md` is the same evidence in the order it was found. No upstream issue was opened.

### 20% Meaningful OpenMinion 0.1 SDK usage

Used for the job, not as a hello-world: `Agent`, `@tool` read scope and a dangerous write tool, `approval_callback`, explicit `session_id`, Pydantic `output_type` (`MigrationVerdict`, `RollbackPlan`, `ReviewDecision`), `subagent` for the rollback author, and `Handoff` for an optional reviewer. `openminion doctor` output is in `runs/doctor/`. The echo provider was run for real. A Groq, OpenRouter, or Cortensor model was not, because no key was set. The UI does not pretend otherwise.

### 20% Reproducibility and a short demo

`sh scripts/run.sh` is the local command. Replay Mode needs no key. `runs/e2e/replay-trace.json` is a committed end-to-end trace with real checksums and a real echo `run_id`. `make test` runs the pytest suite. Demo video: https://youtu.be/TRrOujbWzF8

### 10% Relevance to Cortensor builder workflows

Migration safety is a builder workflow: prove the rollback before the real file changes. Provider selection includes `cortensor-portal` (`DRYUNDO_PROVIDER=cortensor-portal`, key `CORTENSOR_API_KEY`). That path was not executed here. `runs/doctor/` and the findings note the difference between the `cortensor` runtime name and the portal preset.

## Same name everywhere

DryUndo in prose. `dryundo` in `PROJECTS.yml`, the package, and the repo. Owner `@Mzee04`.
