# Building Blocks Tested — ReplayMinion

Environment for every entry below unless stated otherwise:
`openminion==0.1.26` (PyPI, installed 12 Dec 2026), Python 3.12.3, Linux x86-64.
Note: docs/competitors reference 0.1.24–0.1.25; PyPI served 0.1.26 on install
day, so that is what we pinned and tested.

## Summary matrix

| Building block | Used how | Result |
|---|---|---|
| Agent execution | `Agent(instructions, tools, output_type)`, one `run()` per decision point | Works; needs config first (F1) |
| Tools | `@tool(min_scope="READ_ONLY"/"WRITE_SAFE", idempotent=...)` | Decorator + scopes accepted; echo never calls tools (F3) |
| Typed output | `output_type=TypedDecision` (pydantic `BaseModel`; dataclasses can never validate, F9) | Strict coercion, clear error type (F4) |
| Permissions / approval | `dangerous=True` tool + `approval_callback` on `run()` | Verified with real model: publish denied, in-lab writes allowed (F8) |
| Sessions | `result.session_id` recorded per report when returned | Recorded on echo + 8-decision Gemini demo run; null on the 15-decision run where every turn ended in validation error (F10) |
| Memory | Own durable lesson ledger + `recall_lessons` tool | Works (app-level); 2 lessons recorded from real run |
| Providers / models | `setup --list-providers`, presets incl. `cortensor-portal`; `custom-openai-compatible` to Gemini `gemini-3.1-flash-lite` | Real run recorded (examples/real-run-gemini.md); echo missing from setup (F2); NO_PROXY trap (F7) |
| Diagnostics | `AgentOutputValidationError`, result fields | Typed, catchable, carries `raw_text` (F4/F10) |

## Findings (reproducible)

### F1 — `Agent(...)` without config fails with a bare file-path error
Repro (fresh directory, no `.openminion/`):
```python
from openminion import Agent, tool
@tool(min_scope="READ_ONLY", idempotent=True)
def add(a: int, b: int) -> int:
    """Add two numbers."""
    return a + b
Agent(instructions="Use tools.", tools=[add], model="echo").run("add 2 and 3")
```
Actual: `ConfigManagerError: config file not found: <cwd>/.openminion/agents.json`
Expected: the facade either bootstraps a default config or the error tells you
the one command that fixes it (`openminion config init` /
`openminion setup --provider ...`). A first-time builder following the Python
facade example hits this immediately, with no pointer to the remedy.
Workaround used: run `openminion config init` in the project directory first.

### F2 — `echo` exists in `config init` but not in `setup --provider`
Repro:
```bash
openminion setup --provider echo --no-chat
# Setup failed: Unsupported provider preset 'echo'. Supported presets: ...
openminion config init            # defaults to echo, works
openminion config init --help     # --provider {echo,openai,...,cortensor}
```
The credential-free demo path is real but undiscoverable from `setup`, which is
where the docs send you first. Expected: `setup --provider echo` accepted (or
the failure message pointing at `config init`).

### F3 — Echo provider silently ignores tools and `forced_tools`
Repro (after `config init`): agent with an `add` tool, also with
`forced_tools=["add"]`, prompt "add 2 and 3".
Actual: reply text is `openminion: add 2 and 3`; the tool is never called; no
warning that forced tools were ignored.
We understand echo is not a model — but silently ignoring an explicit
`forced_tools` contract makes wiring tests pass/fail for the wrong reason.
Expected: echo either simulates a tool call, or `run()` surfaces a diagnostic
("provider echo does not support tool calling; forced_tools ignored").
Impact on us: our agent loop had to treat "no decision committed via tool" as a
first-class fallback path (labelled in the log), which is good defensive design
but was discovered by surprise, not documentation.

### F4 — Typed output coercion is strict and the error is good (positive)
`output_type=TypedDecision` with echo raises
`AgentOutputValidationError: Reply could not be coerced to ... missing 2
required positional arguments`. Typed, catchable, names the class and fields.
We count these in our report (`model_output_validation_failures`) instead of
hiding them. (Update from F10: the exception does carry the raw reply as
`raw_text` — our initial wish was already granted; it just was not in the
error message we first read.)

### F5 — Cold import cost ~7.6 s
`from openminion import Agent, tool` took 7.64 s on first import in a fresh
venv (subsequent runs faster). For CLI tools that import the SDK at startup
this is user-visible. We lazy-import OpenMinion inside the agent brain so the
offline demo/tests/MCP paths start instantly. A documented lazy-import pattern
(or lighter facade import) would help every CLI builder.

### F6 — Result object surface is discoverable (positive)
`AgentRunResult` exposes `text`, `output`, `session_id`, `thread_id`,
`run_id`, `stats`, `metadata` — enough to record provenance per run without
digging into internals. `inspect.signature(Agent.__init__)` is fully typed,
which made the facade learnable from the REPL alone.

### F7 — Bracketed IPv6 in `NO_PROXY` breaks every provider call, opaquely
Environment: `NO_PROXY=localhost,127.0.0.1,::1,[::1],...` (a common
corporate/VM value). OpenMinion's transport builds
`httpx.Client(follow_redirects=True, trust_env=True)`, and httpx's env-proxy
parsing chokes on the `[::1]` entry.
Actual: every `agent.run()` raised
`ProviderError: ... (InvalidURL: Invalid port: ':1]')` after ~11 s of
retries; zero requests reached the provider. Our first "real" run was
15/15 labelled fallbacks for this reason alone.
Workaround: run with `NO_PROXY=localhost,127.0.0.1` **and**
`no_proxy=localhost,127.0.0.1` — httpx reads the lowercase variable too, and
cleaning only the uppercase one reproduced the exact same 8/8-fallback
failure in our demo-run attempt. Expected: SDK either
sanitises env proxy values or surfaces the transport error unwrapped with
the offending variable named. "Please retry or switch models" sent us
debugging the model for a local env-parsing bug.

### F8 — Approval callback contract is `(tool_name, args, approval_id) -> bool`, and getting it wrong silently denies writes
Our first callback took one `request` argument and returned `"deny"` /
`"allow_once"` strings (the interactive prompt's vocabulary). Result: every
`WRITE_SAFE` tool call was denied with no error surfaced, the model could
never commit a decision, and each turn ended in typed-output fallback.
The real contract (found by reading `openminion/api/agent.py`):
`Callable[[str, dict, str], bool]`. With that signature, in-lab writes are
allowed and the `dangerous=True` publish tool is denied exactly as
intended — verified in the recorded run (`approval_log` in
examples/real-run-gemini.json: 29 `place_decision` approvals, 1
`publish_report` denial, `published: false`).
Expected: the facade docstring/type hints show the callback signature, and
a callback that raises or returns a non-bool produces a diagnostic instead
of a silent deny. Note `WRITE_SAFE` tools also go through approval, not
only `dangerous=True` ones — reasonable, but worth documenting.

### F9 — Typed output only really supports pydantic `BaseModel`; dataclasses can never validate
`_coerce_output` in 0.1.26: `BaseModel` subclasses are validated from JSON
(with a prose-wrapped-JSON recovery path); any other class is called as
`output_type(text)` with one positional argument. A natural
`@dataclass class Decision: action: str; size_pct: float; reason: str`
therefore fails every turn with "missing 2 required positional arguments",
however good the model's JSON is. Fix on our side: `TypedDecision` is now a
pydantic `BaseModel` (with a dataclass fallback for the stdlib-only offline
path). Expected: docs state "output_type must be a pydantic BaseModel", or
dataclasses are coerced via `json.loads` + kwargs like BaseModels.

### F10 — Brain loop synthesises its own final text, so typed-output coercion fails after successful tool commits
With F8/F9 fixed and Gemini `gemini-3.1-flash-lite` deciding through tools,
14/15 decisions committed via `place_decision` with model-written reasons —
yet `model_output_validation_failures` was 15/15. Minimal repro shows why:
the tool commits, then the final reply text is OpenMinion's own synthesis
(`openminion: "Determine market action" is a broad objective...`), not the
model's instructed JSON, and coercion of that text to `TypedDecision`
fails. The exception does carry `raw_text` (good; updates F4's wish), which
is how we diagnosed it.
Impact: builders cannot use `output_type` as the success signal for
tool-driven agents in 0.1.26; we now count
`validation_failures_after_tool_commit` separately from true fallbacks.
Expected: when `output_type` is set, the final text is the model's reply
(or the SDK validates the tool-committed payload), and a turn whose tool
committed is not reported as a validation failure.
Latency note from the same run: 15 decision turns took ~11 min wall and
~130 provider requests (internal loop/memory calls included), vs 2–5 s for
a direct chat completion. Budget demo time and free-tier quota accordingly;
no 429 observed on Gemini free tier.

### F11 — Tool results are fed back into the same turn: return receipts, not revealed state (builder pattern)
Not an SDK bug — a trap in our own first design, caught in review. Our
`place_decision` originally returned the post-reveal market state, and the
turn prompt also embedded the current state. Integrity held (decision
hash-logged before reveal, one-decision turn gate), but the revealed chunk
entered the deciding turn's context via the tool result, and "the model only
sees state through tools" was not literally true. Fix, verified in the
8-decision demo run (examples/demo-run-gemini.md, 8/8 tool commits, 0
fallbacks): prompt carries no market data, `place_decision` refuses to
commit until `get_market_state` was called that turn, and it returns a
receipt only (decision + hash). Lesson for tool-driven agents generally:
treat every tool return value as same-turn model input, because it is.

## Not yet tested (honest list)

- Cortensor Portal `oss-20b` run: still pending Portal access (no public
  signup path found; see WHAT_WE_LEARNED §6). The recorded real-model run
  used Gemini free tier through OpenMinion; Portal is a one-command switch
  in README and remains the comparison we want to publish.
- SDK-native memory/sessions continuity (`resume=True`, thread continuation)
  across processes — we currently keep lessons in our own ledger.
- Delegation/subagents and skills: not used by this workflow; not claimed.
- Streaming (`run_stream`): not used yet.
