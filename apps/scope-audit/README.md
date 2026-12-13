# scope-audit

Check that OpenMinion `@tool` declarations match what the tool code actually does.

OpenMinion decides whether a tool call needs confirmation from the tool's
declaration, not from its code. A function declared
`@tool(min_scope="READ_ONLY")` runs **without confirmation** under the default
action policy. If that function writes a file, inserts a row, or posts to a
webhook, the approval gate never sees it. `scope-audit` finds those mismatches
before an agent ships, and suggests the smallest correct declaration.

```
$ scope-audit fixtures/sample_project --static
- Tools found: 11
- Findings: 4 high / 2 medium / 4 low
- HIGH SA001 `save_note` (tools.py:23) - Declared READ_ONLY but performs file_write ...
  - suggested: `@tool()`
```

Demo (2:30): https://github.com/kimdooo-a/scope-audit/releases/download/v0.1.0/scope-audit-demo.mp4

## How it works

1. **Discover** every OpenMinion tool in a project with `ast` (nothing is
   imported or executed): `@tool` / `@openminion.tool` functions and plugin
   `ToolDecl(handler=...)` entries.
2. **Trace effects** deterministically: file writes, deletes, subprocesses,
   HTTP writes, SQL writes and commits, outbound reads - including effects
   reached through helper functions in the same file (up to three calls deep).
3. **Apply rules** derived from the `openminion.tool` contract (0.1.24):

   | Rule | Severity | Meaning |
   |---|---|---|
   | SA001 | high | `READ_ONLY` but writes, deletes, or sends data |
   | SA008 | medium | `READ_ONLY` but starts a host process (fine for `git log`, not for `pytest`) |
   | SA002 | medium | `tags=("read_only",)` without `min_scope` - tags do not declare risk |
   | SA003 | medium | deletes or executes without `dangerous=True` |
   | SA004 | low | `idempotent=True` on a network write, delete or exec |
   | SA005 | low | no side effects found, yet every call asks for confirmation |
   | SA006 | low | no docstring/description for the model-facing contract |
   | SA007 | low | `READ_ONLY` tool that makes outbound requests |
   | SA100 | medium | concern raised by the model review only (needs a human check) |

4. **Model review (OpenMinion `Agent`)**: each flagged tool goes to one
   OpenMinion agent turn with `output_type=str`. The raw response is normalized,
   then validated with `ToolReview` (verdict, suggested declaration, rationale,
   evidence lines, hidden effects). Implementation: `parse_review` in
   [`judge.py`](src/scope_audit/judge.py),
   `response_value`, `OpenMinionJudge.review`. The review
   handles what static analysis cannot - effects behind third-party clients,
   cross-module calls, or arguments that select a write.
5. **Reconcile in code**: cited lines outside the tool are dropped; a model
   "consistent" never clears a static high finding; a model-only concern
   becomes SA100 only when it cites a line inside the tool.
6. **Report**: `report.md`, `report.json` and a `suggested.patch` that rewrites
   single-line decorators. The patch is never applied automatically.

## Install

Python 3.11+.

```bash
python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

## Run

Static only (no model provider needed):

```bash
scope-audit path/to/project --static --out out/
```

With the model review, using any provider configured for OpenMinion
(`openminion setup`, or `openminion config init --provider <name>`):

```bash
openminion doctor --check-turn
scope-audit path/to/project --agent default --review flagged --out out/
```

Options: `--review flagged|all|none`, `--timeout SECONDS` (per tool turn),
`--session ID`, `--fail-on high|medium|low|none` (exit code for CI, default
`high`).

### CI

```yaml
- run: pip install git+https://github.com/kimdooo-a/scope-audit@v0.1.0
- run: scope-audit . --static --fail-on high
```

## Test

```bash
pytest
```

The tests cover discovery, effect tracing through helpers, every rule, the
patch writer, and reconciliation with a scripted reviewer. No provider or
network access is needed.

For real-model and corpus measurements and SDK limitations, see
[Building Blocks Tested](docs/BUILDING_BLOCKS_TESTED.md) and
[What We Learned](docs/WHAT_WE_LEARNED.md).

## Limits

- Effects are traced within one file; calls into other modules or objects
  (`store.put_order(...)`) are invisible to the static pass and left to the
  model review.
- Method names are matched by shape (`.write_text`, `.post`, `.execute("INSERT ...")`),
  so an unusual client can be missed, and a look-alike method can be flagged.
- Multi-line decorators are reported but not rewritten in `suggested.patch`.
