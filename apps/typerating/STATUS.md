# Status

- State: working prototype, v0.1.0, tested with `openminion==0.1.25` on macOS (Apple M4 Pro, 48 GB) and `mlx-community/Qwen3-14B-4bit` served by `mlx_lm.server` 0.32.2.
- Not rated yet: memory, skills, scheduled tasks, handoff with approval. The card prints them as "not rated".
- Not tested: Cortensor Portal and Router endpoints (no access key). `ride` accepts any OpenAI-compatible `--upstream`, so a Portal run is one command once a key is available.
- Known limits: five prompt variants per manoeuvre, greedy decoding; one local model; the raw arm has no permission layer, so the permission manoeuvre has no control; the session follow-ups (M4s, M4t) were added after M4 failed.

## Roadmap

1. Memory and skills manoeuvres.
2. Portal/Router arm with the same prompts.
3. `--compare` mode that diffs two cards (SDK upgrade or model swap) in CI.
