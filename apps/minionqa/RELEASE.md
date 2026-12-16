# Release — MinionQA

## v0.1.0 — Cortensor Hackathon #5 submission

- YAML test cases: prompt + expected tool trajectory + assertions
  (ordered subsequence or exact sequence, argument matchers
  `{any}`/`{contains}`/`{regex}`/`{approx, tol}`, call-count bounds,
  answer contains/not-contains).
- Providers: OpenMinion `echo`, local `ollama` (native tool-call
  strategy, raised timeouts, proxy-env sanitization), scripted `fake`
  self-test provider (labelled in reports).
- Isolated `session_id` per case; crashed turns recorded as case
  ERRORs; run metadata copied into reports.
- Terminal + Markdown + JSON reports, cross-provider consistency
  matrix, CI-ready exit code.
- 18 unit tests; committed real-run evidence under `evidence/`
  (OpenMinion 0.1.26, qwen2.5:1.5b via Ollama).
- Demo video: see submission links (1–5 min, English narration +
  subtitles).

Install: `pip install -e .` (pins openminion==0.1.26, pyyaml).
Run: `python -m minionqa run cases/example.yaml --providers echo`.
