# Project Status: Release note agent

**Maintainer:** @Mr-Noor-aldeen
**Current Version:** v0.1.0
**Status:** Active (Cortensor Hackathon #5 entry)

## Current state

- Works against `openminion==0.1.26` on Python 3.12.
- Two read-only tools read commit subjects and changed files; one write tool saves
  the note and waits for approval.
- Runs end to end on a hosted free model and on a local Ollama server.

## Not done

- It reads commit subjects and file names, not diffs, so a note can only describe
  what the commit message claimed.
- No Portal or Gemma4 run: no access.
- No tests beyond the manual approve and deny runs shown in the demo.

## Known issues

- Below roughly 3k tokens of context the tool schemas do not reach the model and
  the agent answers without them, with no warning. Measured on a 1.9 GB machine.
- The default turn timeout is 90 seconds and is only settable per run.
