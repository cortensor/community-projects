# VerdictGate status

## Public SDK verification · 2026-12-17 UTC

- The model-backed CLI now uses the public OpenMinion `Agent`, `APIRuntime` and `@tool` APIs with local Qwen 2.5 3B.
- The matching fixture returned `CLEAR` and SDK state `completed` in 282.18 seconds. The archive passed read-back, digest verification and offline replay. [Run log](evidence/model-agent-fixture-match.txt) · [Archive](evidence/runs/model-agent-fixture-match.json)
- The mismatch retry returned `HOLD` and SDK state `completed` in 356.84 seconds under a 480-second limit. The gate rejected a later `CLEAR` attempt and exited 1 after read-back and replay. [Run log](evidence/model-agent-fixture-price-mismatch.txt) · [Archive](evidence/runs/model-agent-fixture-price-mismatch.json)
- A clean CPython 3.13.5 environment installed the locally reviewed wheels. `pip check` and all 28 offline tests passed. [Installation](evidence/clean-venv-facade.txt) · [Tests](evidence/unit-tests-facade.txt)
- The 126-second demo includes both public Agent fixtures and offline replay. The original live footage identifies the earlier LLMCTL interface. [Video](demo/verdictgate.mp4)
- The original live `CLEAR` and two fixture archives from the internal `LLMCTL` path remain available for replay. This pass made zero live Verdict API requests. [Earlier replays](evidence/replay.txt) · [Timeout diagnosis](evidence/agent-facade-timeout-analysis.txt)
- Repository publication, the DoraHacks BUIDL and any organizer-required PR are submission steps; this source tree is the final public export. Machine-specific absolute paths in text logs were replaced with `<workspace>` or `<home>` during packaging; run archives and the video were not altered. [Submission draft](SUBMISSION.md)
