# Cortensor Hackathon #5 — AI Missy CareRelay

CareRelay helps a family hand off clinic transport, accompaniment and
essentials shopping. The reference workflow uses a synthetic roster and a real
local model. OpenMinion interprets the request and invokes the read-only
availability lookup. The family approves the proposal in the terminal, and a
SQLite board tracks acceptance, pending reminders and completion.

## Review materials

- Public source and setup: [freshcanibowl/CareRelay](https://github.com/freshcanibowl/CareRelay)
- Working example: default Wednesday request in `README.md`
- Demo: [1 min 35 sec demo](https://github.com/freshcanibowl/CareRelay/blob/main/demo/care-relay-demo.mp4)
- SDK and model evidence: `BUILDING_BLOCKS_TESTED.md` and `demo/transcript.txt`
- Product feedback: `WHAT_WE_LEARNED.md`

Portal and Gemma4 access were outside this run. The local OpenAI-compatible
server runs the reference model on CPU, so the demo can be repeated without a
hosted-model credential.
