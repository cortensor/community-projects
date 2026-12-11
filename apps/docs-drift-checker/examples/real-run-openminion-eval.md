# Real run: openminion-eval (a larger repo)

Target: [openminion/openminion-eval](https://github.com/openminion/openminion-eval) at `d4a34c1`
(37 markdown files, 160 `.py` files). Model `gemini-3.1-flash-lite`, OpenMinion 0.1.25, 6 runs in 3
rounds on 2026-12-11. Each finding was checked by hand.

**Result: no real drift found. On a repo this size the tool fails more than it helps.** Each round
showed a limit of the tool, and we fixed it before the next round.

## Round 1 (2 runs)

| finding | verdict | cause |
|---|---|---|
| `docs/` directory does not exist | **false**: `docs/` exists and the README links to it | tool bug: `docs/README.md` made `docs/` look like a separate sub-project, so it was hidden |
| `OPENMINION_DATA_ROOT` / `OPENMINION_HOME` not documented | **unclear**: no `.md` file mentions them, but they may not be meant for users | |
| run 2: `claims_checked: 0`, "token budget constraints", **exit 0** | **false pass** | tool bug: an empty report passed as "no drift" |

Fixes: a sub-project now needs its own code (`pyproject.toml`, `setup.py` or `.py` files), and
`claims_checked == 0` now fails with `NoWorkDone`. Tests cover both.

## Round 2 (2 runs)

| finding | verdict | cause |
|---|---|---|
| CLI flags `--target-set`, `--output-root`, ... not documented (both runs) | **false** | the flags come from internal runners in `tests/eval/runners/` and `scripts/`, not the `openminion-eval` CLI |
| docs say `python -m openminion_eval.cli`, which fails | **false** | `docs/getting-started.md` has no such command (the model made it up); the `ModuleNotFoundError` came from running it without installing the package |
| `make check` is not a user command (both runs) | **false** | the docs present it as a contributor step, and the Makefile has `check` |

Precision 0 of 5. Fix: `list_code_surface` now skips `tests/`, `test/` and `scripts/`.

## Round 3 (2 runs)

Both runs stopped with `NoWorkDone`, and the tool exited 2 instead of reporting "no drift":

- `0 claims checked: ... the task, messages, and tool schemas exceed the remaining token budget.`
- `0 claims checked: Closure judgment unavailable; unable to verify claims.`

## What this shows

- **The tool works on small and medium repos**: 4/4 on `demo_repo`, 0 false positives on
  `demo_clean`, and the real bug in `openminion-examples/research-brief`
  ([report](real-run-openminion-examples.md)). On a repo this size, the SDK's token budget runs out
  before the model checks anything (FINDINGS.md #4).
- **A lite model makes things up.** It invented a command that is not in the docs. Every finding
  needs the evidence column, and a human should read the evidence before acting on it.
- **The failures now surface.** After the round 1 fix, an empty run fails loudly (exit 2) instead of
  passing CI.

Next step if we kept going: check one docs file per run (`--doc docs/getting-started.md`), so the
context stays small.
