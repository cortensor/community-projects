# Build Report: Delegation Ledger

Cortensor Hackathon #5 entry. Built 2026-12-16 on satira-twin
(2 cores, 3.8 GB RAM, Ubuntu 24.04), Python 3.12.3,
openminion==0.1.25, local Ollama qwen2.5:1.5b for every live run.
AI-assisted development, as the brief allows.

## What was built

A working agent application for operations triage where the delegation
itself is auditable:

- Web desk and CLI, same core. Paste a task, pick a model route, run.
- Phase A evidence agent: three decorated read-only tools
  (search prior receipts, extract signals, fetch a public URL with an
  SSRF guard), forced tools, approval callback, typed evidence schema,
  streamed phase and tool events with timings.
- Phase B brief agent on the same session: verdict, priority, summary,
  next steps, risks. Optional typed brief and bounded subagent review.
- Human approval gate. Approve or reject, either decision files a
  receipt: task, brief, tool log, signals, route, model, session, run,
  decision, hashed with the previous receipt hash into a SHA-256 chain
  in SQLite.
- Ledger search and decision filter, chain verification, Markdown
  export, and replay of any receipt on any route.
- Seven provider routes: Ollama, Cortensor Portal, Cortensor Router,
  OpenRouter, OpenAI, Pollinations, echo. Keyed routes name the env
  var, never store a secret.

## Verification

- 14 unit and API tests pass (`python -m unittest discover -s tests`):
  signals, chain linking, tamper detection, search, brief parsing,
  labelled fallback, provider config shape, fetch guard, HTTP API.
- Real model runs on the local route filed receipts into the chain;
  `verify` recomputes it clean. The second sample run searches the
  ledger and finds the first receipt, which is the demo's duplicate
  detection beat.
- Desktop and mobile screenshots in `screenshots/`, taken from the
  live server on satira-twin with real filed receipts.
- avoid-ai-design scanner run over the web UI, output in
  `docs/anti-slop-scan.txt`.

## Honest gaps

- No Cortensor Portal or Router live call: no `CORTENSOR_API_KEY`,
  access is coordinated by the team, Portal is optional for
  qualification per the brief. Routes are wired from the documented
  presets and config-tested. A key would close this in one run.
- Demo video file exists (demo/delegation-ledger-demo.mp4, 70s,
  captioned frames from a real run). Public repo push and video
  upload are submission-sitting steps,
  listed with exact commands in SUBMISSION-PACK.md. The build machine
  held no GitHub login, so no push is claimed here.
- A 1.5B local model writes an imperfect brief and misses typed
  schemas. Fallbacks are labelled on the receipt, and the human gate
  is the control. Stronger routes are one dropdown away.
- Approval callback is wired and denies non-read-only tools on record,
  but no run triggered it because read-only tools are pre-approved.
