# Project Status – 2B-Sieve

**Maintainer:** @safwaankira  
**Current Version:** v0.1.0  
**Status:** Hackathon #5 entry

## Current state

- Working CLI: deterministic exact reconciliation, typed model review, approval-gated write.
- Real OpenMinion 0.1.27 run recorded with local Ollama `qwen2.5:3b`.
- 28 tests pass without a model or network.
- Static report and 2:21 captioned demo are in the source repository.

## Next steps

- Try a stronger OpenMinion-configured provider, including Cortensor Portal when access is available.
- Add credit notes, B2BA amendments and import/ISD document classes.
- Measure more real supplier formats without publishing client data.

## Known issues

- qwen2.5:3b sometimes omits rows in a multi-row typed prompt. The app retries omitted rows and refuses to commit if a candidate row is still missing.
- The exact model tag is not exposed by `AgentRunResult`; the report separates the measured provider/model role from the operator label.
- The public video is a 16:9 captioned demo; no live hosted app is required because the product is a local CLI.
