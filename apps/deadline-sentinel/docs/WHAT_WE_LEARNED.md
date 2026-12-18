# What We Learned

- Echo/demo mode is a genuinely useful credential-free smoke path:
  config, storage, sessions and tool plumbing all exercise for real,
  so a hackathon team can validate the whole runtime before spending
  anything on model calls.
- Readiness labelling (`demo` vs `ready`) prevents over-claiming —
  good design for hackathon demos; we kept that honesty in our own
  README/STATUS instead of dressing the echo run up as a model run.
- Splitting a deterministic, unit-tested core from the agent layer
  makes the workflow reproducible and reviewable: judges can verify
  classification logic without a model, and the model only has to
  summarise a structured brief.
- Actionable feedback: (1) add the fix hint to the missing-config
  error; (2) expose `Agent`/`tool` in `dir(openminion)` or document
  lazy loading; (3) a `--provider` free-tier quickstart (OpenRouter
  free models / Portal trial key) in the hackathon docs would close
  the "real model-backed run" gap for builders without paid keys.
- Next: real model run via Portal/provider, memory block for
  remembering dismissed opportunities, scheduled daily brief via
  the cron substrate.
