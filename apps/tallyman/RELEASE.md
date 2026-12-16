# Release Notes – Tallyman

## v0.1.0 update — 2026-12-16

- Checked OpenMinion 0.1.27: the eight newly shipped fixes, and every accepted probe again on the new wheel (`tallyman regress 0.1.27`, `--stored` to re-decide recorded runs).
- A fix whose files are all outside the wheel (docs, tests, contributor files) is reported `NOT_VERIFIABLE_HERE` with the file list, before any model call.
- A check whose observations differ only by the release version or a file digest no longer counts as evidence for a verdict or a regression; regressions consider defect checks only.
- `redecide` re-judges recorded replays with the same rules.

## v0.1.0 — 2026-12-14

- `tallyman verify`, `sweep`, `replay`, `show`, `regress`, `watch`, `eval`, `board`, `post`, `init`.
- Release resolution from maintainer-reported pull requests and tag containment.
- Per-release environments from the official wheels, with every installed file checked against the wheel RECORD.
- OpenMinion agent with seven tools, a code-enforced approval policy and read budget, one session per attempt.
- Verdict rules with a negative control; reports in the shape used for published-package acceptance.
- Linux leg under WSL.
