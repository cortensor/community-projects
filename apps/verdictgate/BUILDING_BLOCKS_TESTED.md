# Building Blocks Tested

SDK under test is OpenMinion 0.1.25 from PyPI. The consolidated run uses Python 3.13, native tool-calling and official Ollama 0.40.23 on four CPU cores.

| Building block | Exercise | Evidence |
|---|---|---|
| Local provider config and provider abstraction | Public `APIRuntime` loads an isolated loopback Ollama profile. The recorded Ollama version and installed model manifest identify the runtime. | [Public Agent archive](evidence/runs/model-agent-fixture-match.json), [model manifest](evidence/ollama-model.txt) |
| Public `Agent`, `forced_tools`, session and deadline | The initial selection exposes health. The model then follows the tool results and submits its review. VerdictGate verifies the completed SDK sessions, usage counters and native tool IDs for both fixtures. | [Matching fixture](evidence/model-agent-fixture-match.txt), [mismatch fixture](evidence/model-agent-fixture-price-mismatch.txt) |
| SDK tool allowlist and `@tool` | Three read-only observation tools plus a one-field review tool. Argument validation and handlers come from the SDK declarations. | [Tool tests](evidence/unit-tests-facade.txt), [SDK wiring](SDK_WORKFLOW.md) |
| Read-only and idempotent tool metadata | Declarations set `READ_ONLY` and `idempotent=True`. The application also serializes observations and caches them by step. | [Tests](evidence/unit-tests.txt), [workflow source](src/tools.py) |
| Whole-turn deadline and closure judge | The first facade experiment reached an accepted review before the outer deadline. A prompt-only experiment reached the SDK deadline. The completed turn exposes the extra post-review inference requests. | [Timing and SDK events](evidence/agent-facade-timeout-analysis.txt), [original failed archive](evidence/runs/model-agent-facade-timeout.json) |
| Internal `LLMCTL` and normalized native calls | Earlier live and fixture recordings used the SDK's lower-level native tool path. Their saved results still replay. | [Earlier live run](evidence/runs/model-live.json), [earlier mismatch](evidence/runs/model-fixture-price-mismatch.json) |
| Legacy `Agent(output_type=...)` | Two archived real model validation failures and a separate echo-provider exercise. | [Legacy evidence](evidence/legacy/README.md) |
| Python record schema and reproducible replay | Validated integer money facts, checked the model judgment and published an archive with overwrite protection. Replay accepts an independent digest. These checks are implemented by VerdictGate. | [Test log](evidence/unit-tests.txt), [replay log](evidence/replay.txt) |
