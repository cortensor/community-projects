# Status

v0.1.0, working. Tested on OpenMinion 0.1.24 with `gemini-3.1-flash-lite`.

- Offline tool tests: 11 passing (`pytest -q`, no model needed).
- `python eval.py 5`: every completed run found all 4 planted mismatches in `demo_repo`; 0 false
  positives on the clean control repo `demo_clean`.
- Known limits: the lite model sometimes flags sample output tables in a README; some runs hit the
  OpenMinion guardrail reply from #870 and fail with `NoWorkDone` on purpose.
