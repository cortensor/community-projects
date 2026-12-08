# Project Status – cassette

**Maintainer:** @drchamchi2-oss
**Current Version:** v0.1.0
**Status:** Active

---

## ✅ Current State

- `record`, `replay`, `compare`, `diff`, `inspect` work against real OpenMinion runs (openminion 0.1.25).
- Recorded on 2026-12-08 with a local Ollama Qwen3-0.6B on CPU only: 3-call run recorded in 51.33 s, replayed with no model in 21.27 s, identical output hash `db1f4a93…`.
- A tool-using agent turn (`agent/opsbrief.py`, 4 tools, approval callback, typed output) recorded as 8 calls in 100.5 s.
- Strict replay fails with exit code 2 on prompt drift and prints the first diverging message.
- 7 offline tests pass with no model and no network.
- Demo video (3:03): https://youtu.be/BksLnSni3hI

## 🔧 Next Steps

- Match requests by key as well as by order, so an inserted call can be replayed without re-recording.
- Record streaming responses as chunks rather than a single collapsed response.
- Cover `/api/embed` and other Ollama endpoints so retrieval agents can be replayed end to end.

## 🐞 Known Issues

- Replay is order-based: if the runtime changes how many model calls it makes, the cassette runs out and replay fails loudly instead of guessing.
- Drift compares the conversation and tool surface, not the runtime's injected system state; `--strict` widens it but cannot see inside the runtime.
- The proxy speaks Ollama `/api/chat` and OpenAI `/v1/chat/completions`; other endpoints pass through unrecorded.

## 📚 Findings

- `BUILDING_BLOCKS_TESTED.md` — 10 building blocks exercised, 6 defects with reproduction paths.
- `WHAT_WE_LEARNED.md` — 7 concrete requests for the OpenMinion runtime.
