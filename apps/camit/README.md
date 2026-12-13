# Camit

An OpenMinion agent that audits other OpenMinion agents for context loss: it shows what the model never received. Built for Cortensor Hackathon #5.

- **Source, setup and tests:** https://github.com/JohnboscoE/camit
- **Live page:** https://camit.vercel.app
- **License:** MIT

## The problem

A framework sits between your code and the model. It can cut instructions, shorten tool results or leave out the reply format, and the run still finishes normally. Our own payment-checking agent had 680 characters of instructions and only 640 arrived. The missing part was the last rule: "else BLOCK".

## Try it

You need Linux or WSL and Python 3.12 or 3.13. This example needs no API key.

```bash
git clone https://github.com/JohnboscoE/camit.git && cd camit
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export OPENMINION_HOME=~/camit-home CAMIT_STATE=~/camit-state
mkdir -p "$OPENMINION_HOME"
python -m camit audit examples.targets:payee_coordinator_v1
```

Expected: a HIGH `instructions-cut` finding that quotes the lost text, and exit code 1. The first audit also measures this OpenMinion version's limits, so it can take a few minutes.

## How it uses the OpenMinion SDK

1. The auditor is an OpenMinion `Agent` on a real model. It has three `READ_ONLY` tools and an approval callback that refuses everything.
2. Each audit builds the target agent and runs it once against a local stand-in provider that records every request.
3. Code compares what was declared with what arrived, for the agent and every helper agent it can hand work to.
4. The model ranks and explains the findings through a tool call. Findings the code did not produce are dropped.

## Hackathon notes

- [Building Blocks Tested](https://github.com/JohnboscoE/camit/blob/main/BUILDING_BLOCKS_TESTED.md)
- [What We Learned](https://github.com/JohnboscoE/camit/blob/main/WHAT_WE_LEARNED.md)
- [Bug reports](https://github.com/JohnboscoE/camit/blob/main/BUG_REPORTS.md)
- [Five scored real-model runs](https://github.com/JohnboscoE/camit/blob/main/evidence/real-runs/2026-12-13-094637/SUMMARY.md)
