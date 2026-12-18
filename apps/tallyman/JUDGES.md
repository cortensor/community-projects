# Reviewing Tallyman in five minutes

1. **See the result.** Open the [release board](https://tallyman-board.vercel.app) (or watch the
   [three-minute demo](https://youtu.be/9nYKlY9iELM), recorded on December 15: it shows 28 accepted, before
   OpenMinion 0.1.27 and the stricter rule described in the README took three back). Each row is one `status:awaiting-release`
   issue; click it to see the probe's checks on the release before the fix and on the fixing release.

2. **Read one report.** [`results/857`](results/857) is a complete example:
   - `case.json`: how the releases were resolved (fix PR #871, merge `73bf8bdfd`, first in 0.1.25, so 0.1.24 is
     the negative control);
   - `probe.py`: the probe the OpenMinion agent wrote from the maintainer's acceptance note;
   - `verdict.json`: both runs, every check, wheel SHA256, RECORD check, timings;
   - `diagnostics.json`: the agent's attempts (run ids, sessions, token and call counts, streamed event kinds),
     each trial-run table, and every approval decision the policy made;
   - `tallyman show 857` prints the closure-ready report.

3. **Replay it without a key.** This provisions the published 0.1.24 and 0.1.25 wheels and re-runs the stored
   probe; no model is called.

   ```bash
   git clone https://github.com/RaYYeR220/tallyman && cd tallyman
   pip install .
   tallyman replay 857
   ```

4. **Check the honesty trail.** Every `REJECTED` issue has a `review.json` saying which check failed and why it was
   the probe and not the release (or why it stays inconclusive). `results/first-pass.json` is the verdict list before
   the second pass, so the improvement is visible.

5. **Check the findings.** [`WHAT_WE_LEARNED.md`](WHAT_WE_LEARNED.md) lists what broke while building, with
   upstream issue numbers. Four new reports (openminion #1224, #1225, #1226, #1292) have one-minute reproductions
   that need no model, and the fix for #1224 is draft PR
   [openminion#1291](https://github.com/openminion/openminion/pull/1291):

   ```bash
   python repro/storage_path_absolute.py
   python repro/power_user_scope.py
   python repro/mcp_stdio_windows.py              # on Windows
   python repro/mcp_stdio_systemroot_windows.py   # on Windows, with the #1291 change
   ```

6. **See an OpenMinion agent use it.** [`docs/mcp-demo.md`](docs/mcp-demo.md): an OpenMinion agent connects to
   `tallyman mcp` and answers which fixes are proven.

7. **Run the tests.** `pip install -e .[dev] && pytest` (offline; one test that provisions a real release is
   skipped unless `TALLYMAN_LIVE=1`).

Where the OpenMinion SDK carries the work: `src/tallyman/agent.py` (agent, `subagent()`, `run_stream`),
`src/tallyman/tools.py` (the seven tools and the approval policy), `src/tallyman/publish.py` (the human-approved
`dangerous` tool), `src/tallyman/config.py` (runtime settings an unattended app needs).
