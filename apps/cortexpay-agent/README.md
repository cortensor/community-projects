# [Hackathon #5] CortexPay Agent — a read-only Stellar payment reviewer

[Source and setup](https://github.com/Seggy90/cortexpay-agent) · [Demo video](https://cortexpay-agent.seggybuddyawan99.chatgpt.site/Demo.mp4) · [Explore recorded runs](https://cortexpay-agent.seggybuddyawan99.chatgpt.site/)

A payment operator needs to know why a request should stop and what to check next. CortexPay uses OpenMinion 0.1.27 to run a local Qwen model with a read-only payment tool. A deterministic cap and demo allowlist control the decision. The model suggests a next step. A human can acknowledge a review without sending funds.

Try Nova at 150 XLM against a 100 XLM cap. Inspect the tool timing and account evidence in the exported JSON. Reduce the amount to 50 XLM and rerun to isolate the recipient check. The public page replays captured cases. Local inference runs with the Python SDK and llama.cpp.

[Building Blocks Tested](https://github.com/Seggy90/cortexpay-agent/blob/main/docs/BUILDING_BLOCKS_TESTED.md) · [What We Learned](https://github.com/Seggy90/cortexpay-agent/blob/main/docs/WHAT_WE_LEARNED.md) · [Run evidence](https://github.com/Seggy90/cortexpay-agent/blob/main/examples.json)

AI-assisted development. Testnet data only. No paid API, Portal or Gemma4 required.

In the three recorded cases all tool-conditioned drafts matched the expected next action. The filmed BLOCK case completed normally. The SDK marked the final REVIEW and ALLOW responses unverified. We expose both stages and report these limitations.

## Run the working example

On Linux x86-64 with Python 3.12, use the [tested source revision](https://github.com/Seggy90/cortexpay-agent/tree/6f6a4dc0017bd1a71d0a61e64530612ac47e7979).

    git clone https://github.com/Seggy90/cortexpay-agent.git
    cd cortexpay-agent
    git checkout 6f6a4dc0017bd1a71d0a61e64530612ac47e7979
    python3.12 -m venv .venv
    .venv/bin/python -m pip install -r requirements.txt
    .venv/bin/python -m unittest
    .venv/bin/python verify_runs.py
    bash start-model.sh

From a second terminal in the same directory run the agent.

    .venv/bin/python agent.py --recipient Nova --amount 150 --limit 100 --live

Expected policy decision is BLOCK. Omit --live to use the recorded account snapshot. The model runs locally and the application has no signing key.
