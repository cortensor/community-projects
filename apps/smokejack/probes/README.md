# Probes

Small scripts that show the OpenMinion 0.1.4 behaviour described in `docs/what-we-learned.md`.
Run them from the repository root in an environment with OpenMinion and Smokejack installed.
The scripts marked "live" make one or two real model calls; they read the provider key from the
environment and need an `OPENMINION_HOME` with a working `agents.json` (see the main README).

| Script | Live | Shows |
| --- | --- | --- |
| `exposure_offline.py` | no | A plain `@tool` and a `Handoff` tool are hidden by the exposure service (`profile_inactive`); a default-active profile makes them visible. |
| `mcp_list_probe.py` | no | Listing an MCP server's tools and their OpenMinion posture without a model; an untrusted stdio server refuses to start. |
| `approval_probe.py <tool>` | yes | `peek` (READ_ONLY) and `wipe_cache` (dangerous) through `Agent.run(approval_callback=...)`. The callback is not called; a confirmation prompt comes back as reply text. |
| `approval_stream_probe.py` | yes | The same dangerous tool through `submit_turn` and `stream()`: no `approval` chunk is emitted. |
| `approval_reply_probe.py` | yes | Answering the text prompt with `allow_once` in the same session makes the pending tool run. |
| `tool_decorator_offline.py` | no | `tool(fn, dangerous=True, ...)` silently drops the options; `tool(fn, name=...)` returns the inner wrapper and `Agent(tools=[...])` rejects it. |
