# VerdictGate · Cortensor Hackathon #5

## BUIDL draft

**Tagline**  
Preflight an x402 verdict quote against a catalog and budget with a real OpenMinion agent and replayable evidence.

**Description**  
An automated buyer needs to know whether a paid endpoint's challenge matches the advertised terms. VerdictGate checks the owned risk-verdict API's health and catalog, applies a budget in whole atomic USDC, then inspects one unpaid HTTP 402 quote. It compares the exact amount, chain, asset, recipient and scheme. A mismatch, malformed challenge, service error or budget overrun produces a visible hold. Every run records its observations and policy result for offline replay.

**OpenMinion integration**  
VerdictGate uses the public OpenMinion 0.1.25 `Agent` and `@tool` Python APIs. The Agent loads a local Ollama profile, restricts the entry point to the health tool, dispatches the native tool calls and returns a completed session with tool evidence. Qwen 2.5 3B chooses the follow-up tools and submits a one-field advisory judgment. Python validates the quote and writes the evidence archive. [SDK workflow](SDK_WORKFLOW.md)

**Working example**  
The public Agent ran health, catalog, the HTTP 402 quote and the review tool with local Qwen. It completed the matching fixture with `CLEAR` and the 20,000 versus 30,000-unit mismatch fixture with `HOLD`. The gate rejected a later `CLEAR` attempt in the mismatch run. Both records passed offline replay. In the earlier live run, the owned API answered HTTP 200, 200 and 402, with both receipts quoting 20,000 atomic Base USDC under a budget of 25,000. That live run used the internal SDK `LLMCTL` interface. [Public matching archive](evidence/runs/model-agent-fixture-match.json) · [Public mismatch archive](evidence/runs/model-agent-fixture-price-mismatch.json) · [Earlier live archive](evidence/runs/model-live.json)

**Demo video**  
[VerdictGate MP4](demo/verdictgate.mp4) · 2:06. English captions and recorded logs show both public Agent fixtures with local Qwen, the earlier real live quote and offline replay. Paste its public watch URL into the BUIDL once the video is published.

**Materials**  
[README and setup](README.md), [Building Blocks Tested](BUILDING_BLOCKS_TESTED.md), [What We Learned](WHAT_WE_LEARNED.md), [SDK feedback](FEEDBACK.md), [MIT license](LICENSE)

**AI assistance**  
AI assistance was used in implementation, testing and drafting. The evidence captures actual Qwen/Ollama inference and explicitly labels each API source.

## Publication checklist

| Requirement | Status |
|---|---|
| SDK used in the runtime and one reproducible workflow | Public Agent verified with local Qwen and fixture HTTP observations |
| Real model-backed run and 1–5 minute demo | Public Agent fixture, earlier live archive and local video |
| Public source with README, run steps, working example, workflow and findings | Source materials prepared locally. Public repository URL pending publication. |
| Public video link | Local MP4 prepared. Public viewing URL pending publication. |
| DoraHacks BUIDL and organizer-required PR | Owner submission pending. Confirm the PR destination using the latest organizer instructions. |
| Cortensor Portal | Optional. Recorded workflow uses Ollama. |

The supplied DoraHacks deadline is **2026-12-19 07:59 UTC**, or **15:59 China Standard Time**. The organizer's [$500 first-place tier](https://docs-v2.cortensor.network/ecosystem/hackathon-5/) is the target. See the [DoraHacks event](https://dorahacks.io/hackathon/2418/detail).
