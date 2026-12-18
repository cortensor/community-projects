# Project Status: Research Brief Agent

**Maintainer:** @ZQ051031
**Current Version:** v0.1.0
**Status:** Active (Cortensor Hackathon #5 entry)

## Current state

- Works against `openminion==0.1.24` on Python 3.11+.
- One read-only tool (`gather_sources`, `READ_ONLY` scope) collects evidence
  from operator-supplied public HTTPS URLs or local notes, or searches English
  Wikipedia when no sources are supplied.
- Runs end to end on a local Ollama server (`qwen2.5:3b-instruct`, CPU-only,
  8,192-token context). The model synthesizes a JSON brief through OpenMinion;
  the CLI validates cited source IDs with a Pydantic schema before rendering
  Markdown.
- Saving is gated by the operator: the full preview prints first, and only an
  explicit `y`/`yes` writes the brief. A JSON session log records tool events,
  source IDs, SDK run/thread IDs, and the save decision.
- Offline pytest suite: 28 tests passing (see `TEST_RESULTS.md`).

## Not done

- No hosted-model provider profile is checked in; the tested path is local
  Ollama only.
- No Portal or Gemma4 run: no access.

## Known issues

- CPU inference may take several minutes per brief; small models can time out
  or return malformed JSON, especially on broad questions.
- Source excerpts are capped at 1,200 characters each, and Wikipedia discovery
  works best for general topics. Supply your own sources for niche questions.
- Citation validation confirms cited IDs refer to retrieved sources; it does
  not verify each claim against the original material.
