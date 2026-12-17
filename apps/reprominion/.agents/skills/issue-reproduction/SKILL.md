---
id: issue-reproduction
name: issue-reproduction
version: 0.1.0
description: Turn a GitHub bug report into a minimal deterministic failing Python reproduction script.
tags: [repro, bug, testing, openminion]
risk: low
---

# Skill Card
- **Goal:** produce one self-contained Python script that fails only when the reported bug is present.
- **Triggers:** bug reproduction, regression script, failing test from issue.
- **Tools:** none required; the script uses only stdlib, pydantic and the pinned package.
- **Hard rules:** offline and self-contained; assert the EXPECTED behaviour; deterministic; under 60 lines; no absolute paths, no subprocess, no network; import only APIs you are confident exist on the pinned version.

# Procedure
### Step 1 - Extract the observable contract
State the expected behaviour and the actual buggy behaviour in one sentence each, using the issue's own words. Note the version the issue reports and the version you must run on.

### Step 2 - Reduce the setup
Strip the issue to the smallest public API call sequence that shows the difference. Prefer a snippet already in the issue. Avoid providers, API keys, filesystem state and clocks.

### Step 3 - Assert the expected behaviour
Write asserts that compare actual values with expected values and quote both sides in the failure message. A buggy build must exit non-zero because an assertion fails, not because the script itself crashes.

### Step 4 - Define the deterministic criterion
Use `{"kind": "exit_nonzero"}` by default. Add a `combined_contains` criterion only for text the script prints on every failing run.

### Step 5 - State the hypothesis
One or two sentences predicting which call returns the wrong value and why this script exposes it.

# Checks
- The script runs offline with only the pinned package, pydantic and stdlib.
- On the buggy version it fails with AssertionError (or a non-zero exit after an explicit assertion).
- On a corrected version the same script would pass and print the OK line.
- Criteria can be evaluated mechanically from exit code and output.
- No absolute paths, network, subprocess, eval or exec appear in the script.

# Failure & Recovery
- ImportError or SyntaxError: the script is wrong, not the bug. Remove the guessed API and use only names visible in the issue or standard public exports.
- Assertion passes (NOT_REPRODUCED): the script is not reaching the buggy path, is masking it, or the version already fixed it. Strengthen the assertion around the documented expected behaviour; never weaken criteria just to force a match.
- Timeout: remove sleeps, loops or provider calls; keep the reproduction bounded.
