# cortensor-router-mini (v0.3.9)

Current version: `cortensor-router-mini==0.3.9`

Lightweight Python client for Cortensor Router sessions.

## Public API Exports

- `RouterClient` — connects to a Cortensor Router endpoint.
- `submit_inference_task` — enqueues a prompt on an active session.
- `legacy_stream_tokens` — streams token deltas over WebSocket.

## CLI Usage

```bash
cortensor-mini --endpoint http://127.0.0.1:5010 --session-id 12 --legacy-auth-mode
```
