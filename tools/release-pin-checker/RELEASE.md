# Releases

## v0.2.0, 2026-12-17

- Moved to OpenMinion 0.1.27 and re-ran both demo checks with a local model.
- Only release assets the consumer actually downloads must be pinned; the others are listed as "not used here".
- A check that finds no download of the release says `NO DOWNLOAD FOUND (inconclusive)` instead of PASS.
- The scan gives the model a `problems` list; the report adds any problem the model's fix list missed, marked as such.
- `agent.py` prints the verdict from the report file and exits 1 on a failed or unverified turn
  (`closure judgment unavailable`, openminion#1119).
- Added `timeline.py` (model calls, tool calls, policy decisions and the closure verdict of a check, from the local
  session store) and the 17 Dec run transcripts in `runs/`.
- Re-tested openminion#797 on 0.1.27: fixed; findings in the README.
- The OpenMinion config no longer stores an absolute state path.

## v0.1.0, 2026-11-19

- First version: OpenMinion agent with two READ_ONLY tools, deterministic scan, reports for `gonka-ai/gonka@aa3c763`
  and the fix branch, minimal repro for openminion#797.
