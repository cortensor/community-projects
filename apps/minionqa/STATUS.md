# Status — MinionQA

- **State:** working, submitted for Cortensor Hackathon #5
  (OpenMinion 0.1 building-block stress test).
- **SDK:** openminion==0.1.26 (Python 3.11+; developed on 3.12).
- **Providers verified:** `echo` (pipeline bring-up), `ollama` with
  qwen2.5:1.5b local model (real tool trajectories), `fake` scripted
  self-test (labelled, not a model run).
- **Tests:** 18 pytest unit tests, no model/network required.
- **Evidence:** committed under `evidence/` — echo full suite (0/6,
  echo never calls tools), echo-vs-Ollama matrix (big-add and
  big-multiply PASS with exact trajectories; missing-tool-trap FAIL by
  design), plus count-words PASS and price-then-discount FAIL
  (correct trajectory, wrong quoted answer) on Ollama.
- **Known limits:** one OpenMinion turn on CPU-only hardware takes
  minutes (several LLM calls, ~2–3k-token prompts), so real-model
  suites should budget case counts; the matrix supports subset columns
  for slow providers. Hosted providers (OpenRouter/DeepSeek/etc.) work
  through the same `agents.json` mechanism but were not run for the
  committed evidence.
- **License:** MIT.
