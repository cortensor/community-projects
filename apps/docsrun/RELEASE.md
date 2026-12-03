# Release Notes – docsrun

## v0.1.0 – 2026-12-03

First public release, built for Cortensor Hackathon #5 on openminion==0.1.25.

- Extracts every runnable example from a docs tree (Python blocks, `openminion` shell lines, example scripts) with the page's setup lines.
- Runs each one as written in a per-page sandbox, in page order, with the page's shell state.
- Rules first; then a pseudo-terminal re-run for commands that only print usage; then an OpenMinion agent (`@tool` read-only tools, an approval-gated `run_candidate`, `forced_tools`, `output_type`).
- A fix counts only after docsrun runs it and it still runs the example; a failed docs-bug fix gets one fresh-session revision.
- One-call baseline with the same facts for comparison; every number in `web/data/numbers.json`.
- Static site plus one live run at a time; offline repros for the findings in `repro/`.
