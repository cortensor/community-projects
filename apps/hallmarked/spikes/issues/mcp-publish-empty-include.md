# `mcp_publish` with an empty `include_tools` publishes every runtime tool

**Environment:** openminion 0.1.25 (PyPI), Python 3.12, Linux.

## Summary

`MCPPublishConfig` defaults to `enabled: false` and `include_tools: []`. Setting only
`runtime.mcp_publish.enabled: true` makes `openminion mcp serve` list all 181 runtime tools,
because an empty include list means "all" (`tools/mcp/server/published.py:427-430`). A user who
enables publishing to share one tool gets the whole registry instead.

Calls keep the normal registry and policy path (`published.py:447-497`), so the most dangerous
tools stay gated. Measured over stdio `tools/call`:

| Tool | Result |
|---|---|
| `openminion.tool.exec.run` | `Denied by policy: operation requires explicit confirmation` (nothing ran) |
| `openminion.tool.file.write` | `Denied by policy: operation requires explicit confirmation` (nothing written) |
| `openminion.tool.file.mkdir` | executed (directory created) |

So the effect is a larger published surface than the user asked for, with some local-mutation
tools callable without confirmation, not a policy bypass.

## Reproduce

Set `"runtime": {"mcp_publish": {"enabled": true}}` in `agents.json`, then send `initialize`,
`tools/list` and `tools/call` to `openminion mcp serve` over stdio. With
`"include_tools": ["time.*"]` only the 9 `time.*` tools are listed (control).

## Suggestion

Treat an empty `include_tools` as "publish nothing" (or require it when `enabled` is true), and
have `openminion doctor` warn when publishing is enabled without an include list.
