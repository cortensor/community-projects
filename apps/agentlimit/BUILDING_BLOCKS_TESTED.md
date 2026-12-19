# Building Blocks Tested

See the detailed source note: [docs/BUILDING_BLOCKS_TESTED.md](https://github.com/Gosho1992/agentlimit-hetzner/blob/cortensor-openminion/docs/BUILDING_BLOCKS_TESTED.md).

| Block | Use in AgentLimit | Result |
|---|---|---|
| `Agent` context manager and `Agent.run` | Own the governed assistant turn | SDK smoke test passed on Python 3.13.15 |
| `@tool` with typed arguments | Register four bounded tools | 4 integration tests passed |
| Tool scope/idempotency metadata | Distinguish read-only inspection from bounded start | Passed in integration tests |
| `ProviderError` / `TurnTimeoutError` | Surface provider and deadline failures | Public imports/signatures passed; live failure path not tested |
| Session IDs and result facts | Correlate the OpenMinion turn with AgentLimit evidence | Source/test coverage; fresh model run not verified |
| Streaming, memory, skills, tasks, delegation, Portal | Not required by this workflow | Not tested |
