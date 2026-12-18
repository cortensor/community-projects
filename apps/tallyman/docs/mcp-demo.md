# An OpenMinion agent asks Tallyman over MCP

Tallyman serves its recorded verdicts as a read-only MCP server (`tallyman mcp`). Any MCP client can use it; here
an OpenMinion agent answers a maintainer's question with it.

Recorded run: openminion 0.1.26 from PyPI, Linux (WSL Ubuntu 24.04, Python 3.12.3), model `minimax-m3-1-flash`.
The same setup does not work on Windows: OpenMinion's stdio MCP transport fails there with WinError 10038
(see `WHAT_WE_LEARNED.md` and `repro/mcp_stdio_windows.py`).

```bash
git clone https://github.com/RaYYeR220/tallyman && cd tallyman && pip install ".[mcp]"
openminion setup --no-chat --provider custom-openai-compatible --base-url https://api.venice.ai/api/v1 --model minimax-m3-1-flash
openminion mcp add tallyman --trusted --approval-mode never --cwd /path/to/tallyman --command tallyman mcp
openminion mcp test tallyman        # "ok": true
```

```python
from openminion import Agent

with Agent(config_path=cfg, session_id="maintainer-question") as a:
    r = a.run("Which openminion issues waiting for a release check have already been proven on the published "
              "wheel? Use the tallyman tools, then give the issue numbers with their releases.")
```

The agent made 15 MCP tool calls and 7 model calls. Its answer (abridged; it used the results recorded at the
time):

> Three openminion issues that were waiting for a release check have been proven on the published wheel:
>
> | Issue | Release proven |
> |---|---|
> | #752 | openminion 0.1.23 |
> | #857 | openminion 0.1.25 |
> | #941 | openminion 0.1.26 |
>
> Each proof was made against the official PyPI wheel: the wheel SHA256 was recorded, every installed file
> matched the wheel RECORD, imports resolved to the clean site-packages install with no checkout on the path, and
> a fail-on-prior-release negative control confirmed the check actually detects the defect.
>
> The other issues on the board are **not** proven and should not be treated as such: NOT_SHIPPED (fix merged but
> in no published release yet) … PROBE_ERROR … VACUOUS …

The tools are declared `readOnlyHint=True`, `idempotentHint=True`, `openWorldHint=False`. Without those hints
OpenMinion classified `mcp.tallyman.tallyman_board` as an unknown-reversibility write and stopped the turn for a
confirmation.
