# Status

v0.1.1, working. Tested on OpenMinion 0.1.25 (`openminion==0.1.25`) with `gemini-3.1-flash-lite`.

- Offline tests: 18 passing (`pytest -q`, no model needed), including `check()` paths with a fake
  Agent: no-work guard, 503 retry, no retry on 401, 0 claims checked.
- `python eval.py 5`: every completed run found all 4 planted mismatches in `demo_repo`; 0 false
  positives on the clean control repo `demo_clean`.
- Real repos: found the `research-brief` quickstart bug in openminion-examples in 2 of 2 runs
  (`examples/real-run-openminion-examples.md`). On the larger openminion-eval it found no real
  drift and hit the SDK token budget (`examples/real-run-openminion-eval.md`).
- No Cortensor Portal or Gemma4 run: no access.
