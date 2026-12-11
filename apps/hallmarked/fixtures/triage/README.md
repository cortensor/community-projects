# Recorded triage snapshots

`openminion-1030/` was recorded once with `hallmarked.triage.fetch_triage_snapshot`
(read-only `gh api --method GET` calls) on 2026-12-08T03:00:09Z (the snapshot's `fetched_at`):
repository `openminion/openminion`, issue #1030, pinned commit
`a9a798c2e2ee2c6b0667b66fdb67803b044f1475` (the default branch head at that time).

Kept as recorded: the issue (number, title, body, labels), the repository's 35 labels, and the
193 open and recently closed issues the fetch returned (pull requests dropped).

Trimmed: the tree and `files/` were cut from 5576 text files to the four files the tests use
(`pyproject.toml`, `src/openminion/services/health/probes.py`,
`src/openminion/modules/llm/setup_catalog.py`,
`src/openminion/modules/llm/providers/cortensor/adapter.py`), so a finding citing any other path
of the real repository is `fabricated` against this fixture. The files are unmodified copies from
OpenMinion (Apache-2.0).
