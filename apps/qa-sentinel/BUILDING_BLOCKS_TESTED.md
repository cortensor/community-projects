# Building Blocks Tested

Environment: Python 3.12, openminion 0.1.27 (PyPI), 2026-12-18.

- Agent execution: `openminion config init --provider echo` creates
  `~/.openminion/agents.json`; `openminion run "<prompt>"` completes a
  one-shot turn, exit code 0. The full agent path
  `python3 qa_sentinel.py --openminion` runs triage, then the OpenMinion
  turn, and prints both, exit code 0.
- Tools / permissions boundary: model access is isolated in
  `OpenMinionRunner`. Its output is printed only; no shell, file or network
  action is taken from model text, and the release verdict is computed
  before and independently of the model step.
- Sessions / memory: delegated to OpenMinion (`openminion run` one-shot
  turns); QA Sentinel keeps no session state of its own, so a rerun is
  reproducible from the issue list alone.
- Diagnostics: adapter failure is caught, reported on stderr with the
  failing command, and the deterministic report still stands with exit 0.
  This path was exercised for real, see the config finding below.
- Adapter contract: covered by an injected-runner unit test
  (`test_openminion_adapter_injected`), 9 tests total, all passing.

## Finding: config discovery is working-directory relative

With a valid `~/.openminion/agents.json` in place, running
`openminion run "..."` from any other directory exits 2 with
`config file not found: <cwd>/.openminion/agents.json`. The same command
from the home directory succeeds. For an agent that shells out to
OpenMinion from its own project folder, this makes the documented
`openminion run` surface fail out of the box.

Workaround shipped here: `OpenMinionRunner` passes `--config` explicitly
(`$OPENMINION_CONFIG`, else `~/.openminion/agents.json` when it exists),
which makes the adapter working-directory independent. Verified: the full
`--openminion` run succeeds from the project folder after the fix and
failed with exit 2 before it.

Suggestion: fall back to `~/.openminion/agents.json` when no
`<cwd>/.openminion/agents.json` exists, or name the searched paths in the
error so the fix is obvious.

## Not tested

- A live model provider or Cortensor Portal run: no provider key or Portal
  access was available in this environment, so the echo provider was used
  and no model-written output is claimed. The integration point is the
  same `openminion run` turn a real provider would answer.
