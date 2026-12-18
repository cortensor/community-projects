# Why It Failed

An OpenMinion agent that reads failed transactions on Cortensor's own chain (Mainnet Full, chain 4485770) and says
which call failed, with which arguments, why, and who has to do what.

- **Source:** https://github.com/bongbongcrypto/why-it-failed (MIT), v0.1.0 at commit [`6868e84`](https://github.com/bongbongcrypto/why-it-failed/tree/6868e8470ea94ea0af4a6320fa6d3db4ee6eff51). This folder holds the submission notes; the code lives there.
- **Demo video:** https://youtu.be/KtuDZQhW8C0
- **DoraHacks BUIDL:** https://dorahacks.io/build/55188
- **Notes:** [Building Blocks Tested](BUILDING_BLOCKS_TESTED.md), [What We Learned](WHAT_WE_LEARNED.md)

## Why

In a scan of 2,000 blocks on 2026-12-17, 317 of 2,001 user transactions had failed ([record](https://github.com/bongbongcrypto/why-it-failed/blob/main/repro/failure_rate-2026-12-17.txt)). The explorer shows the revert text
but not the method, because the protocol contracts are not verified there. A node operator sees `0x51e1ba76` and "The
task is already ended", and still has to work out which call that was and what to change.

## Working example

Run [49947161970](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49947161970), written by the model
(Gemini 3.6 Flash) after its own receipt check:

- **Call:** `SessionQueue.end2(sessionId=172, taskId=2378, forceEnd=true)`
- **Why:** "The task is already ended". The same call, re-run on the state just before its block, gave the same revert.
- **Who:** the sender
- **What to do:** check the task state before calling `end2`, and filter out repeated completion triggers.

Full report: [example-report.md](example-report.md)

## Run it

No model and no key (Linux x86_64, CPython 3.12):

```bash
git clone https://github.com/bongbongcrypto/why-it-failed && cd why-it-failed
bash ci/install-openminion.sh
.venv/bin/python -m wif explain --provider local --model local-model --no-model --max-failures 1 --lookback-blocks 200 --out reports
```

This finds the latest failure and reports it by fixed rules. For a model-written report, set `GEMINI_API_KEY` and use
`--provider gemini` without `--model` and `--no-model`. To run it in GitHub Actions instead, see the source README.

## OpenMinion SDK workflow

1. `openminion setup --no-chat`, then an explicit read-only network in `agents.json`.
2. `execute_tool_run` collects facts with `blockchain.inspect` and `blockchain.debug`.
3. Fixed rules pick the cause class.
4. `Agent(tools=[...], forced_tools=["blockchain.inspect"], output_type=...)` checks the receipt itself, then writes
   the summary, who must act and what to do.
5. If that answer is not typed, a second `Agent` turn without tools rewrites it once.
6. The session store is read to count the model's own tool calls. A run with a model is red unless a model-written
   report has a working one.
