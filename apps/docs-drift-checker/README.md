# Docs Drift Checker

An agent built on the **OpenMinion 0.1 Python SDK** that finds places where a repo's markdown docs
disagree with its real code: a command that no longer exists, a renamed flag, a wrong env var.
Built for Cortensor Hackathon #5.

**Demo video (1 min):** https://youtu.be/RsJm3CP_xcw (the approval prompt `Allow? [y/N]` is at 0:25)

**For judges, where the evidence is:**

| criterion | evidence |
|---|---|
| works, useful outcome | [eval results](#result-on-the-demo-repo); real bug found in openminion-examples: [report](examples/real-run-openminion-examples.md), [fix PR #2](https://github.com/openminion/openminion-examples/pull/2); limits on a larger repo: [report](examples/real-run-openminion-eval.md) |
| SDK usage | [drift/tools.py](drift/tools.py) (`READ_ONLY` tools, approval-gated write), [main.py](main.py) (`approval_callback`, `output_type`, `result.stats`, typed errors) |
| reproducible | `openminion==0.1.25` pinned; `pytest -q` runs 18 offline tests with no key; [eval.py](eval.py) |
| findings, feedback | [FINDINGS.md](FINDINGS.md) (10 findings, re-checked on 0.1.25, plus "What we learned"); issues [#852](https://github.com/openminion/openminion/issues/852), [#853](https://github.com/openminion/openminion/issues/853), [#870](https://github.com/openminion/openminion/issues/870) |

**At a glance**

```bash
pip install -r requirements.txt && export GEMINI_API_KEY=...
openminion setup --provider gemini --model gemini-3.1-flash-lite --agent default --no-focus
python main.py demo_repo        # answer y to the approval prompt
```

Real output on the demo repo (from a saved report):

| Documented | Actual | Severity |
|---|---|---|
| `python todo.py remove 3` | Command `remove` does not exist | HIGH |
| `python todo.py export --format csv` | Command `export` does not exist | HIGH |
| `python todo.py list --done` | Flag `--done` does not exist, code has `--all` | HIGH |
| `TODO_FILE` (env var) | Code reads `TODO_PATH` | MEDIUM |

- Found all 4 planted mismatches in every completed eval run, with 0 false positives on a clean
  control repo ([results](#result-on-the-demo-repo)).
- 10 OpenMinion rough edges written up in [FINDINGS.md](FINDINGS.md); 3 filed upstream
  ([#852](https://github.com/openminion/openminion/issues/852),
  [#853](https://github.com/openminion/openminion/issues/853),
  [#870](https://github.com/openminion/openminion/issues/870)).
- The tool found a real doc bug in OpenMinion's own examples: the `research-brief` quickstart runs
  without the required `OPENMINION_CONFIG` / `--config`, so it exits with an error. Found in 2 of 2
  runs, checked by hand; full output and precision (2 false positives out of 6):
  [examples/real-run-openminion-examples.md](examples/real-run-openminion-examples.md). Fix PR:
  [openminion-examples#2](https://github.com/openminion/openminion-examples/pull/2).
- Limits, shown honestly: on a larger repo (openminion-eval, 160 `.py` files) 6 runs found no real
  drift, gave false positives that led to 3 tool fixes, and then hit the SDK token budget. Those
  runs now fail loudly instead of passing CI:
  [examples/real-run-openminion-eval.md](examples/real-run-openminion-eval.md).
- Works in CI: `python main.py <repo> --ci` exits 1 on any HIGH finding.

## What it does

1. Lists the repo's markdown docs and reads them (with line numbers).
2. For each concrete claim (CLI command, flag, path, config key) it checks the code:
   greps the source, or runs `python script.py --help` / `--version`.
3. Reports only findings backed by a tool result, with file, line, evidence, severity and a suggested fix.
4. Asks the human before writing the report file. It never edits code or docs.

## OpenMinion SDK workflow

| Building block | How it is used |
|---|---|
| `@tool(min_scope="READ_ONLY", idempotent=True)` | 5 read-only tools run without prompting: `list_doc_files`, `read_file`, `search_code`, `run_help`, `list_code_surface` (env vars, subcommands and flags the code really defines, so fixes name the right replacement) |
| `@tool()` + `approval_callback` | `write_report` is a write, so the CLI asks y/n before it runs |
| `Agent(output_type=...)` | Structured `DriftReport` (findings, severity, fixes) |
| `session_id` / `thread_id` | Stable session per repo; follow-ups need `thread_id` (see FINDINGS #10) |

Safety limits in [drift/tools.py](drift/tools.py): paths cannot escape the repo, and the only command
that can run is `python <script> --help|-h|--version` (no shell).

## Run it

Requires Python 3.11+ and an API key for a model provider (tested with Gemini).

```bash
python -m venv .venv
.venv/Scripts/activate            # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt

export GEMINI_API_KEY=...         # PowerShell: $env:GEMINI_API_KEY="..."
openminion setup --provider gemini --model gemini-3.1-flash-lite --agent default --no-focus

python main.py demo_repo          # answer y when it asks to write the report
```

`demo_repo/` is a tiny CLI whose README has 4 planted mismatches. The answer key is in
[EXPECTED_DRIFT.md](EXPECTED_DRIFT.md). Offline tests for the tools (no model needed): `pytest -q`.

## CI mode and eval

```bash
python main.py path/to/repo --ci   # no prompts, JSON out, exit 1 if any HIGH finding
python eval.py 3                   # 3 runs on demo_repo: detected / correct fix / false positives
```

To run it on every pull request, copy [examples/docs-drift.yml](examples/docs-drift.yml) to
`.github/workflows/` and add a `GEMINI_API_KEY` secret.

## Result on the demo repo

`python eval.py 5` with `gemini-3.1-flash-lite`:

| run | demo_repo: detected | correct fix | extra findings | demo_clean: false positives |
|---|---|---|---|---|
| 1 | 4/4 | 3/4 | 0 | 0 |
| 2 | 4/4 | 3/4 | 0 | 0 |
| 3 | 4/4 | 4/4 | 0 | 0 |
| 4 | failed: `NoWorkDone` (canned reply, [#870](https://github.com/openminion/openminion/issues/870)) | | | 0 |
| 5 | 4/4 | 3/4 | 0 | 0 |

- `demo_repo` has 4 planted mismatches ([EXPECTED_DRIFT.md](EXPECTED_DRIFT.md)). Every completed
  run found all 4. The usual miss is `remove 3`: the agent says "remove from docs" where the key
  expects `done <id>`. That key is debatable (`done` marks a task finished, it does not delete it).
- `demo_clean` is a control repo whose README is correct. 0 false positives in 5 runs.
- Second model, `gemini-3.5-flash` (`eval.py 3`, 2026-12-11): the one completed run found 4/4 with
  4/4 correct fixes, including `remove 3` -> `done <id>`. Of the other runs, 1 hit the #870 canned
  reply (caught as `NoWorkDone`) and 4 hit the free-tier rate limit, so this is a single data point.
- Run 4 is the SDK bug from #870. The app detects that no tool ran and fails loudly instead of
  reporting "no drift".

How it runs: turn 1 does the work with tools and saves the report (needs approval). Turn 2 turns
that report into the `DriftReport` JSON. If no read tool was called, the run fails with `NoWorkDone`
instead of returning an empty "no drift" result.

## Building blocks tested and what we learned

See [FINDINGS.md](FINDINGS.md): what worked, plus 10 rough edges found in OpenMinion 0.1.24, 5 re-confirmed on 0.1.25 (hidden
`approval_callback` errors, `output_type` not showing the schema to the model, large default prompt
on free tiers, and more).

## AI disclosure

Written with Claude Code. The author chose the idea, the tool boundaries and the safety limits, and
ran and checked every result.
