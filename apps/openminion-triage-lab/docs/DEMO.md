# Demo script

A demo of about 3 minutes 45 seconds for the hackathon submission. The submission checklist
asks for a 1 to 5 minute video `[VERIFIED:
https://docs.cortensor.network/community-and-ecosystem/hackathon/hackathon-5]`. Every command
is copy-paste ready, and every number in the narration comes from a run that really happened
`[VERIFIED: local file reports/runs/ISS-101-20261129T163407Z.json]` and
`[VERIFIED: local file reports/diagnostics-live.json]`.

## Pick the live route first

| Route | What it is | Status |
|-------|------------|--------|
| A. Cortensor Portal | the SDK's `openai` adapter pointed at `https://api.cortensor.app/v1`, model `oss-20b`, key in `CORTENSOR_API_KEY`, no bridge | not run by this project, which has no Portal key `[UNKNOWN]` |
| B. AgentRouter through the local bridge | model `gpt-6.2-sol` through `openminion-triage bridge` | the whole demo ran live in 59 seconds on 0.1.24 `[VERIFIED: local file .openminion/logs/demo-rehearsal.log, kept out of git]` |
| C. Offline only | the SDK's own echo provider | no decision and no tool call, so it is only the fallback, and the narration says so |

Route A fits a Cortensor event best. The SDK ships a `cortensor-portal` preset with that base
URL, that key variable and `oss-20b` as the recommended model `[VERIFIED: local file
openminion/modules/llm/setup_catalog.py]`.

Record on `openminion` 0.1.24, which the project pins. On 0.1.25 every live structured-output
turn through route B stops at the closure judge; that is rough edge 14 in
`docs/BUILDING-BLOCKS.md` `[VERIFIED: local file reports/runs/ISS-101-20261209T082223Z.json]`.

## Before the recording

None of this is filmed.

1. Install, then check that the second command prints `0.1.24`:

   ```bash
   cd /path/to/openminion-triage-lab
   uv sync --all-groups
   uv run python -c "import importlib.metadata as m; print(m.version('openminion'))"
   ```

2. Route A. Write the Portal config once. It holds the name of the key variable, never the key:

   ```bash
   uv run python - <<'PY'
   from openminion_triage.agent import write_provider_config

   write_provider_config(
       ".openminion/agents-portal.json",
       "openai",
       "oss-20b",
       api_key_env="CORTENSOR_API_KEY",
       base_url="https://api.cortensor.app/v1",
       extra={"timeout_seconds": 480},
   )
   PY
   ```

   Load the key without echoing it, then run one turn and look for `state completed` and a
   decision:

   ```bash
   read -rsp "key: " CORTENSOR_API_KEY && export CORTENSOR_API_KEY && echo
   uv run openminion-triage run --issue ISS-101 --live \
     --config .openminion/agents-portal.json --model oss-20b --timeout 1800
   ```

   If it fails, keep the receipt, because it is a finding, and record on route B.

3. Route B. Start the bridge in its own terminal, which stays off camera:

   ```bash
   uv run openminion-triage bridge --port 8765 --upstream https://agentrouter.org/v1
   ```

   Write the config once:

   ```bash
   uv run python - <<'PY'
   from openminion_triage.agent import write_provider_config

   write_provider_config(
       ".openminion/agents-agentrouter.json",
       "openai",
       "gpt-6.2-sol",
       api_key_env="OPENAI_API_KEY",
       base_url="http://127.0.0.1:8765/v1",
       extra={"timeout_seconds": 300},
   )
   PY
   ```

   In the terminal that will be filmed, load the key without echoing it:

   ```bash
   read -rsp "key: " OPENAI_API_KEY && export OPENAI_API_KEY && echo
   ```

4. Rehearse the one command version below once. Every run writes a receipt into
   `reports/runs/`; keep them, they are evidence.

5. Prepare the screen: a short prompt, a clean terminal, a font of 16 points or more, a window
   about 110 columns wide and notifications off.

   ```bash
   export PS1='$ '
   clear
   ```

6. Load these tabs in the browser so they do not stall on camera:

   ```text
   https://github.com/openminion/openminion/issues/912
   https://github.com/openminion/openminion/issues/912#issuecomment-7295339732
   https://github.com/openminion/openminion/pull/975
   ```

7. Record at 1080p and test the microphone first.

## On camera

### 0:00 to 0:20, the intro

The clean terminal in the project folder.

Say: this is OpenMinion Triage Lab, my Hackathon #5 entry. It is an issue triage agent built on
the real OpenMinion SDK, version 0.1.24, plus a lab that records which SDK building blocks work,
which do not, and why. Everything you will see writes a file you can check.

### 0:20 to 1:20, the one command

Route A:

```bash
uv run openminion-triage demo --issue ISS-101 --live \
  --config .openminion/agents-portal.json --model oss-20b --timeout 1800
```

Route B:

```bash
uv run openminion-triage demo --issue ISS-101 --live \
  --config .openminion/agents-agentrouter.json --model gpt-6.2-sol --timeout 1800
```

It prints five numbered steps: the corpus, the model backed run, the receipt, the diagnostics
report and what we learned.

When step 1 shows the five issues, say: five issues in a local tracker. The agent reaches them
only through three read-only tools registered with the SDK.

While step 2 runs, about 50 seconds on route B, say: now a live turn. The SDK builds the agent
from a config file, pins the first call to `read_issue`, and validates the answer against a
`TriageDecision` schema. Then name the model: `oss-20b` on the Cortensor Portal, or
`gpt-6.2-sol` through AgentRouter with a small local bridge, because that gateway only accepts
the Responses API.

If the Portal is slow, cut the wait in the edit and caption it, for example "waited N minutes,
cut". Never fake a run.

### 1:20 to 2:10, walk back through the steps

Scroll up to step 2.

At the decision, say: state completed, one tool call, and the decision is a high priority
startup bug with a concrete next action.

At the step 3 table of claims, say: the receipt is the evidence for this exact run. Every claim
in the decision is matched to the tool call that produced it, and a claim that cannot be traced
is printed as unlinked instead of being dropped.

At the step 4 header, say: the full live probe sweep was recorded on November 29 on this SDK
version.

At the step 5 headings, say: nine findings. The most useful one is a contract, not a crash: one
optional field in a task sidecar silently turns a correct turn into a clarification. One is a
release regression: 0.1.25 stops every JSON answer at the closure judge, so the lab pins 0.1.24
and keeps the failed runs as receipts. And what worked: agents, tools, forced tools, sessions
and output validation behaved as documented.

### 2:10 to 2:45, the building blocks

```bash
uv run openminion-triage report --in reports/diagnostics-live.json | head -31 | cut -c1-120
```

Say: eighteen SDK building blocks, probed live: agent creation, tool scopes, forced tools,
output validation, subagents and the error paths. Sixteen exercised, none failed, two skipped
with the reason recorded; for example, the SDK refuses a delegated memory grant in v1
`[VERIFIED: local file reports/diagnostics-live.json]`.

### 2:45 to 3:30, the upstream bug and the fix pull request

Open the three tabs in order: the issue, the maintainer's reply, the pull request.

Say: while building this I found one real SDK bug. A provider config could not carry a custom
request header, so a gateway that requires one refuses every turn. I reported it as issue 912
with a reproduction that needs no credential, and the maintainer reproduced it and invited a
fix. Pull request 975 is that fix. The first review asked for changes. I rebuilt it on
December 9, and the second review confirmed those points are fixed and asked for three more:
keep the existing config constructors exactly compatible, tighten one test helper, and word one
validation boundary more precisely `[VERIFIED:
https://github.com/openminion/openminion/pull/975#pullrequestreview-6257421160]`. It is still in review and it is not merged.

Check the pull request on the day of the recording and say what it shows if that has changed.

### 3:30 to 3:45, the close

Say: the repository is github.com/vincentofweb3/openminion-triage-lab. The receipts, the reports
and the probe code are all in it, and the offline checks run without a key.

## Never on screen

- `.env`, `env`, `printenv`, an `echo` of a variable, or a key in any form.
- The bridge terminal of route B.
- The contents of `.openminion/`.

## If the live provider is not reachable

Stop and try once more. If the provider is down, run the offline path, which is the same SDK
with its own echo provider, and say plainly that the live path failed:

```bash
uv run openminion-triage demo --issue ISS-101
uv run openminion-triage report --in reports/diagnostics-echo.json
```

Say: the offline report is 18 probes, 15 exercised, 1 failed and 2 skipped
`[VERIFIED: local file reports/diagnostics-echo.json]`. The one failure is the structured
output, because the echo provider answers with plain text, and that is why the live path
exists.

Never edit a report or a receipt to make it look better.

## What the video must contain

| Requirement | Where it is in the video |
|-------------|--------------------------|
| the agent running | 0:20 to 1:20, one live turn |
| its result | 1:20 to 2:10, the decision and the claim links |
| the building blocks tested | 2:10 to 2:45, the live probe table |
| what worked and what did not | 1:20 to 2:10, the step 5 headings |
| the upstream report and the fix pull request | 2:45 to 3:30, issue 912 and pull request 975 |

## After the recording

1. Upload the video as an unlisted YouTube video or to Loom, and copy the link.
2. Replace the `TODO` video line in `docs/SUBMISSION.md` with the link.
3. Open the Hackathon #5 pull request in `cortensor/community-projects`, as described in
   `docs/SUBMISSION.md`.
4. Submit the build on DoraHacks.
