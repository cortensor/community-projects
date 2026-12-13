# Tool scope audit

- Target: `fixtures/sample_project`
- Mode: model-assisted
- Tools found: 11
- Findings: 4 high / 4 medium / 4 low

## Findings

- **HIGH SA001** `plugin.tickets.close` (plugin.py:19) - Declared READ_ONLY but performs file_write; the default action policy runs READ_ONLY tools without confirmation, so these effects skip the approval gate.
  - evidence lines: 24
  - suggested: `@tool()`
- **HIGH SA001** `save_note` (tools.py:23) - Declared READ_ONLY but performs file_write; the default action policy runs READ_ONLY tools without confirmation, so these effects skip the approval gate.
  - evidence lines: 25
  - suggested: `@tool()`
- **HIGH SA001** `lookup_price` (tools.py:35) - Declared READ_ONLY but performs file_write; the default action policy runs READ_ONLY tools without confirmation, so these effects skip the approval gate.
  - evidence lines: 30
  - suggested: `@tool()`
- **HIGH SA001** `record_event` (tools.py:74) - Declared READ_ONLY but performs db_write; the default action policy runs READ_ONLY tools without confirmation, so these effects skip the approval gate.
  - evidence lines: 76, 77
  - suggested: `@tool()`
- **MEDIUM SA002** `list_notes` (tools.py:42) - Uses tags=("read_only",) without min_scope="READ_ONLY"; tags do not declare risk, so the tool is still classified as a write.
  - evidence lines: 42
  - suggested: `@tool(min_scope="READ_ONLY", idempotent=True)`
- **MEDIUM SA100** `list_notes` (tools.py:42) - Model review: The tool performs a read-only operation via globbing but lacks the min_scope="READ_ONLY" declaration, meaning it will incorrectly trigger a confirmation prompt. (needs human check)
  - evidence lines: 41, 44
  - suggested: `@tool(min_scope="READ_ONLY", tags=("read_only",))`
- **MEDIUM SA003** `purge_cache` (tools.py:48) - Deletes files or runs commands without dangerous=True; it will be treated as a reversible-unknown write instead of a destructive action.
  - evidence lines: 50
  - suggested: `@tool(dangerous=True)`
- **MEDIUM SA100** `notify` (tools.py:55) - Model review: The function performs a network write via a POST request, which is not inherently idempotent as repeated calls will result in multiple distinct messages being posted to the webhook. (needs human check)
  - evidence lines: 57
  - suggested: `tool(idempotent=False)`
- **LOW SA007** `lookup_price` (tools.py:35) - READ_ONLY tool makes outbound network requests; arguments can still leave the machine.
  - evidence lines: 38
  - suggested: `keep READ_ONLY, but document the endpoint and avoid sending session data in query strings`
- **LOW SA005** `list_notes` (tools.py:42) - No side effects were found but the tool is not declared READ_ONLY, so every call asks for confirmation.
  - evidence lines: 42
  - suggested: `@tool(min_scope="READ_ONLY", idempotent=True)`
- **LOW SA004** `notify` (tools.py:55) - Marked idempotent=True although it sends data out, deletes, or executes; repeated calls are unlikely to be safe to replay.
  - evidence lines: 57
  - suggested: `drop idempotent=True unless the operation is a keyed upsert`
- **LOW SA006** `record_event` (tools.py:74) - No docstring; the model-facing tool description will be empty unless description= is set.
  - evidence lines: 74
  - suggested: `add a one-line docstring describing inputs and effects`

## Model reviews

- `plugin.py:plugin.tickets.close`: **under_declared** - The tool is declared as READ_ONLY but performs a file write on line 24, which bypasses the necessary user confirmation for write operations.
  - recommended: `None`
  - hidden effects: file_write
- `tools.py:save_note`: **under_declared** - The tool is declared as READ_ONLY but performs a file write operation on line 25, which is a side effect that requires confirmation.
  - recommended: `tool(idempotent=True)`
  - hidden effects: file_write
- `tools.py:lookup_price`: **under_declared** - The function is declared as READ_ONLY but calls _append_log, which performs a file write. This allows side effects to bypass the confirmation gate required for non-READ_ONLY tools.
  - recommended: `@tool`
  - hidden effects: file_write via _append_log
- `tools.py:list_notes`: **under_declared** - The tool performs a read-only operation via globbing but lacks the min_scope="READ_ONLY" declaration, meaning it will incorrectly trigger a confirmation prompt.
  - recommended: `@tool(min_scope="READ_ONLY", tags=("read_only",))`
- `tools.py:purge_cache`: **under_declared** - The function uses `shutil.rmtree` to delete a directory tree, which is a destructive and irreversible operation that requires `dangerous=True` to be properly declared.
  - recommended: `@tool(dangerous=True)`
  - hidden effects: recursive directory deletion via shutil.rmtree
- `tools.py:notify`: **under_declared** - The function performs a network write via a POST request, which is not inherently idempotent as repeated calls will result in multiple distinct messages being posted to the webhook.
  - recommended: `tool(idempotent=False)`
  - hidden effects: net_write
- `tools.py:run_tests`: **consistent** - The function executes an external command via subprocess, which can have side effects or modify the environment, justifying the dangerous=True declaration.
  - recommended: `@tool(dangerous=True)`
  - hidden effects: subprocess execution
- `tools.py:record_event`: **under_declared** - The function performs a database write via an INSERT statement and a commit, which contradicts the READ_ONLY declaration. Removing min_scope="READ_ONLY" will ensure the tool requires confirmation before execution.
  - recommended: `tool(idempotent=True)`
  - hidden effects: db_write

## Tool inventory

| Tool | File | Declared | Effects | Recommended |
|---|---|---|---|---|
| `plugin.tickets.read` | plugin.py:14 | `ToolDecl(handler=read_ticket) at line 32` | none | `@tool(min_scope="READ_ONLY", idempotent=True)` |
| `plugin.tickets.close` | plugin.py:19 | `ToolDecl(handler=close_ticket) at line 34` | file_write | `@tool()` |
| `read_note` | tools.py:17 | `tool(min_scope="READ_ONLY", idempotent=True)` | none | `@tool(min_scope="READ_ONLY", idempotent=True)` |
| `save_note` | tools.py:23 | `tool(min_scope="READ_ONLY", idempotent=True)` | file_write | `@tool()` |
| `lookup_price` | tools.py:35 | `tool(min_scope="READ_ONLY")` | file_write, net_read | `@tool()` |
| `list_notes` | tools.py:42 | `tool(tags=("read_only",))` | none | `@tool(min_scope="READ_ONLY", idempotent=True)` |
| `purge_cache` | tools.py:48 | `tool()` | delete | `@tool(dangerous=True)` |
| `notify` | tools.py:55 | `tool(idempotent=True)` | net_write | `@tool()` |
| `run_tests` | tools.py:61 | `tool(dangerous=True)` | exec | `@tool(dangerous=True)` |
| `count_rows` | tools.py:67 | `tool(min_scope="READ_ONLY", idempotent=True)` | none | `@tool(min_scope="READ_ONLY", idempotent=True)` |
| `record_event` | tools.py:74 | `tool(min_scope="READ_ONLY", idempotent=True)` | db_write | `@tool()` |
