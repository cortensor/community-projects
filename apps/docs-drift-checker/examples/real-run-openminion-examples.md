# Real run: openminion-examples / research-brief

Target: [openminion/openminion-examples](https://github.com/openminion/openminion-examples) `dev` at
`f16850c`, folder `research-brief/`. At that commit the docs fix
([openminion-examples#2](https://github.com/openminion/openminion-examples/pull/2)) is not merged yet.

```bash
python main.py path/to/openminion-examples/research-brief --ci
```

Model `gemini-3.1-flash-lite`, OpenMinion 0.1.24, 2 runs on 2026-12-11. The raw JSON for each run is
below the tables. Each finding was then checked by hand against `src/research_brief/app.py`.

## The real bug

`main()` stops with `--config or OPENMINION_CONFIG is required` when neither is set
(`app.py`, after `parse_args()`), but the quickstart runs `research-brief "..."` without either. The
README only mentions `OPENMINION_LIVE_CONFIG`, which is for the live test. **Both runs reported
this.** The tool first found it on 2026-11-28, which led to the fix PR.

## Findings, checked by hand

| run | severity | finding (short) | verdict |
|---|---|---|---|
| 1 | LOW | `OPENMINION_CONFIG` is used by the code but not documented | **true**: the real bug, rated too low |
| 1 | MEDIUM | `--config`, `--db`, `--artifacts` not documented | **partly true**: `--config` is required; the other two have defaults |
| 1 | MEDIUM | `research-brief "..."` is not runnable, use `python -m ...` | **false**: it is a console script in `pyproject.toml` |
| 2 | HIGH | required env vars not documented (`OPENMINION_CONFIG`) | **true**: the real bug; it also lists `OPENMINION_LIVE_CONFIG`, which is documented |
| 2 | HIGH | `--config`, `--db`, `--artifacts` not documented | **partly true**: same as run 1 |
| 2 | HIGH | `research-brief` fails with `ModuleNotFoundError` | **false**: our sandbox ran the script without `pip install -e .` first |

Precision: 2 true + 2 partly true + 2 false out of 6. The real bug was found in 2 of 2 runs.

The two false positives point at two limits. First, the agent ignored the `console_scripts` entry
that `list_code_surface` showed. Second, `run_help` runs code in an environment where the package
is not installed. Both are listed in [FINDINGS.md](../FINDINGS.md) as known limits.

## Raw output

Run 1 (`--ci`, exit 0):

```json
{
  "repo": "openminion-examples/research-brief",
  "claims_checked": 3,
  "findings": [
    {
      "doc_file": "README.md",
      "line": 12,
      "claim": "Suggests usage via research-brief '...'",
      "evidence": "Command is not directly executable as documented.",
      "severity": "MEDIUM",
      "suggested_fix": "Replace the usage example with the correct entry point (e.g., python -m research_brief.app)."
    },
    {
      "doc_file": "README.md",
      "line": 16,
      "claim": "Mentions OPENMINION_LIVE_CONFIG for configuration.",
      "evidence": "Docs omit OPENMINION_CONFIG, which is also a supported environment variable.",
      "severity": "LOW",
      "suggested_fix": "Include OPENMINION_CONFIG in the configuration section."
    },
    {
      "doc_file": "README.md",
      "line": 0,
      "claim": "Documentation of supported flags.",
      "evidence": "Fails to mention supported flags: --artifacts, --config, and --db.",
      "severity": "MEDIUM",
      "suggested_fix": "Add a section listing the available flags (--artifacts, --config, --db)."
    }
  ],
  "summary": "The documentation in README.md contains inaccuracies regarding the tool's usage, environment configuration, and supported flags."
}
```

Run 2 (`--ci`, exit 1 because of HIGH findings):

```json
{
  "repo": "openminion-examples/research-brief",
  "claims_checked": 3,
  "findings": [
    {
      "doc_file": "README.md",
      "line": 0,
      "claim": "The README.md documents usage but lacks information on critical configuration flags.",
      "evidence": "Codebase supports --artifacts, --config, and --db flags which are not mentioned in README.md.",
      "severity": "HIGH",
      "suggested_fix": "Add a Usage section to README.md documenting --artifacts, --config, and --db."
    },
    {
      "doc_file": "README.md",
      "line": 0,
      "claim": "The README.md does not specify required environment variables.",
      "evidence": "Code relies on OPENMINION_CONFIG and OPENMINION_LIVE_CONFIG which are not documented.",
      "severity": "HIGH",
      "suggested_fix": "Add a Configuration section to README.md detailing OPENMINION_CONFIG and OPENMINION_LIVE_CONFIG."
    },
    {
      "doc_file": "README.md",
      "line": 0,
      "claim": "The documented command 'research-brief' is functional.",
      "evidence": "Execution fails with ModuleNotFoundError: No module named 'research_brief'.",
      "severity": "HIGH",
      "suggested_fix": "Update installation instructions in README.md to ensure the research_brief package is correctly installed and resolvable."
    }
  ],
  "summary": "The documentation for the research-brief repository shows significant drift, including missing command flags, undocumented environment variables, and an execution failure for the documented command."
}
```
