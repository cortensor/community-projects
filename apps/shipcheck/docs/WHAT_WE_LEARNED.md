# What We Learned

- `forced_tools` is the right lever for an audit agent: the model cannot
  answer from vibes, it must run the checks first.
- Deterministic Python scoring (model only narrates) makes the verdict
  reproducible and unit-testable without a model.
- A leaked secret must override the score: instant NO-GO.
- The echo provider is easy to mistake for a real run; demos must label
  provider + model explicitly.
- On a small machine, first local run is dominated by model provisioning
  (weights/RAM), not SDK code; a documented tiny-model path would help
  participants without Portal access.
- Real local-model run (18 Dec 2026): Qwen2.5-0.5B-Instruct Q4_K_M via
  llama-cpp-python behind a minimal Ollama-compatible shim, OpenMinion
  provider=ollama. The agent executed its forced tools, but the turn
  ended "closure judgment unavailable": the 0.5B model could not satisfy
  the closure judge's structured schema. Turning that schema into a
  llama.cpp grammar OOM-killed the shim (schema is huge). Lesson: tiny
  local models need a lighter closure path, or a bigger judge model.
- httpx `trust_env` + a bracketed `[::1]` entry in lowercase `no_proxy`
  breaks every provider call with `InvalidURL: Invalid port: ':1]'`.
  Fix: `no_proxy=127.0.0.1,localhost` for local providers.
