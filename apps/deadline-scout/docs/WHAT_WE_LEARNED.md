# What we learned

- The SDK is genuinely provider-agnostic: the same app code ran against a
  hosted OpenAI-compatible endpoint and a local model server by editing
  only `base_url`/`model` in `.openminion/agents.json`. That is the
  strongest part of the 0.1 experience.
- Deterministic-first design matters more with small models: when the
  model only writes prose over a fixed table, even a 0.5B local model
  produces a usable brief, and it cannot corrupt dates or prizes.
- Free-tier builders hit three walls in order: prompt size (413), quota
  (429/402 with retry storms burning the allowance), and turn timeouts.
  All three are SDK-side fixable: prompt trimming profiles, provider
  cooldowns that honour `Retry-After`, and timeout defaults that scale
  with the preset (local vs hosted).
- `setup` writing config into the CWD is convenient for per-project
  agents but surprising; printing the absolute path (it does) plus a
  `doctor` line naming the active config would prevent "where is my
  config" confusion.
- For Cortensor specifically: Portal access is the hosted path, but a
  documented free/local fallback in the hackathon guide (ollama preset +
  a named small model) would let builders without Portal access still
  produce a real model-backed demo.
