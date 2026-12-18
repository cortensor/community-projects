# Reproductions

Self-contained scripts for the OpenMinion behaviours described in `WHAT_WE_LEARNED.md`. None needs a model or
network access. Run them with the openminion release you want to check installed in the active environment.

| Script | Shows |
|---|---|
| `storage_path_absolute.py` | `config init` writes an absolute `storage.path`; the same config under a second data root writes its sessions into the first root's database |
| `mcp_stdio_windows.py` | on Windows, `openminion mcp test` against any stdio MCP server fails with `WinError 10038` (the transport calls `select()` on a pipe); passes on Linux |
| `mcp_stdio_systemroot_windows.py` | on Windows, a stdio server started with the default sandbox has no `SystemRoot`, so a server that imports asyncio fails with `WinError 10106`; `inherit_env_allowlist: ["SYSTEMROOT"]` fixes it (needs the openminion#1291 change to get past `WinError 10038`) |
| `power_user_scope.py` | an approved `@tool(min_scope="POWER_USER")` call is denied with `missing_tool_scope` while the run reports `completed`; the same tool declared `WRITE_SAFE` runs |

```bash
pip install openminion==0.1.26 git+https://github.com/RaYYeR220/tallyman
python repro/storage_path_absolute.py
python repro/power_user_scope.py
python repro/mcp_stdio_windows.py
```
