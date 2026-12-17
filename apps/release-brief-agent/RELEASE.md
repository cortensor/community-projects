# Release Notes: Release Brief Agent

## v0.2.0 - 2026-12-12
- `summarize_commits_tool`, `READ_ONLY` and idempotent, forced via
  `forced_tools` so the model narrates from exact parsed facts.
- Unique session id per run by default; `--session-id` to pin one.
- Untrusted commit lines are delimiter-wrapped with breakout escaping;
  model output is Markdown/HTML-escaped before printing or writing.
- Deterministic Markdown changelog appended verbatim after the brief.
- Unit tests 5/5 for the tool layer; real model-backed example output in
  `examples/brief-v0.2.0.md`.
- Demo video: workflow, input, real run, output, building blocks, 2:48.
