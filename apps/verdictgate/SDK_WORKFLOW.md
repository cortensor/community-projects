# OpenMinion workflow

The model-backed CLI uses the OpenMinion 0.1.25 package-root `Agent`, `APIRuntime`, and `@tool` APIs. OpenMinion loads the Ollama provider, sends the native tool schemas, executes model-selected tools and completes the session. The public Python integration is shown in the pinned package's quickstart. [OpenMinion 0.1.25 on PyPI](https://pypi.org/project/openminion/0.1.25/#quick-start)

1. The CLI binds the source, target and integer budget and reads the version and installed model digest from loopback Ollama.
2. `APIRuntime.from_config_path()` loads a new local profile in a temporary workspace directory. The CLI passes that runtime and its run ID to `Agent`. The initial `forced_tools` contains just `check_verdict_api_health`. The Agent receives all four `@tool` declarations for the workflow.
3. The model starts with health and follows the returned `next_tool`. The three observation tools accept empty arguments. VerdictGate itself enforces order, caches repeated observations and stops HTTP activity on a terminal gate. For a terminal result, the model calls `record_precheck_review` with one field, `decision`. The handler accepts it only when it agrees with the Python gate.
4. The Agent completes its SDK turn after the review. The prompt requests a short answer and the 0.1.25 finalization marker. The archive records the returned SDK session and run state, usage totals and native tool-result IDs. A completed run requires a terminal gate, an accepted review, and ordered SDK native tool results matching the observations and review.
5. VerdictGate validates and atomically writes the pricing record. It reads the bytes back, checks the canonical SHA-256 and recomputes the decision from the saved HTTP observations. The same validation works for the original archives.

The default bounds are 150 seconds per Ollama request and 360 seconds for the SDK turn. The CLI exposes `--provider-timeout` and `--agent-timeout`. Provider requests and the full Agent turn have separate deadlines. An SDK failure or incomplete review produces exit 2 and a visible hold, even if the observed quote itself passed.

The matching fixture completed in 282.18 seconds with eight SDK model calls and four successful native tool results. The mismatch retry used a 480-second limit and completed with `HOLD` in 356.84 seconds after eleven SDK model calls. The gate rejected a later `CLEAR` attempt during that run. The fixtures supply the HTTP observations and make zero Verdict API calls. [Matching CLI output](evidence/model-agent-fixture-match.txt) · [Mismatch CLI output](evidence/model-agent-fixture-price-mismatch.txt) · [Offline replays](evidence/replay-facade.txt)

| SDK or application feature | Implementation |
|---|---|
| Public Agent, session ID, forced entry tool, deadline and Ollama setup | [src/agent.py](src/agent.py) |
| Read-only and idempotent tool declarations | [src/tools.py](src/tools.py) |
| Pricing policy, archives and offline replay | [src/protocol.py](src/protocol.py), [src/models.py](src/models.py), [src/archive.py](src/archive.py) |

## Local runtime

The evidence uses Qwen 2.5 3B Q4_K_M with official Ollama 0.40.23 on `127.0.0.1:11475`, four CPU cores, workspace-local model storage and cloud disabled. Bubblewrap mapped Ollama's private-key path to `/dev/null`. For reproduction, the CLI can also use an existing loopback Ollama server with the same tag. [Binary verification](evidence/ollama-download.txt) · [Model digests](evidence/ollama-model.txt)

## Earlier SDK path and timeout

The archived live and two earlier fixture runs used `openminion.modules.llm.LLMCTL`. That internal API falls outside the SDK's 0.1.x documented compatibility surface. It was selected during the original work to end at the accepted review when the full facade had timed out. The earlier files retain their original traces and replay through the CLI. [Live archive](evidence/runs/model-live.json) · [OpenMinion compatibility policy](https://github.com/OpenMinion/openminion/blob/main/API_COMPATIBILITY.md)

The first facade attempt had a 90-second Ollama request end in HTTP 500, then completed the tools. SDK events show an answer-composition call and the start of another act call after the accepted review. The 240-second external watchdog interrupted that call before the SDK's configured 270-second deadline. A prompt-only retry also hit its SDK deadline after out-of-order tool attempts. In the completed matching run, the entry tool was constrained to health. After the review, the SDK closure judge returned a conflicting continue instruction, and the SDK made another entry call before returning its completed run. The first mismatch command was externally interrupted during its closure judge. The completed mismatch retry also required a new entry call after closure judgment. [Original timeout](evidence/model-agent-facade-timeout.txt) · [Interrupted mismatch](evidence/model-agent-fixture-price-mismatch-interrupted.txt) · [SDK event and provider timing analysis](evidence/agent-facade-timeout-analysis.txt)
