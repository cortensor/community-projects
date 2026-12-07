# Benchmark summary

`uv run python scripts/bench.py --runs 5 --label <version>`: 5 runs × 2 example modules per version,
OpenAI `gpt-4.1-mini`, `openminion==0.1.25`, writes auto-approved. Raw data: `bench/results.jsonl`.

**Scoring is objective.** Each example has one seeded defect. Every "source bug" MinionTest reports is re-run
against `bench/oracle/` (the same module with the defect fixed):
- **true positive:** the test passes on the fixed module, so it was caught by the seeded bug;
- **false positive:** the test still fails, so the test itself was wrong.

**SUCCESS** means at least one true positive and zero false positives.

| version | change | runs | success | found seeded bug | false positives | errors | avg tokens/run | avg time/run |
|---|---|---|---|---|---|---|---|---|
| v2 | spec-only writing + respect SDK size limits | 10 | 3/10 | 8/10 | 8 | 0 | 41,484 | 46s |
| v3 | + helper docstrings for triage, skeptical VERIFY agent | 10 | 3/10 | 5/10 | 3 | 1 | 108,822 | 100s |
| v4 | + one assert per test (verdicts per case), network retries | 10 | 5/10 | 7/10 | 2 | 1 | 74,903 | 69s |
| **v5** | + code-enforced docstring-example guard, rewrite on load errors | 10 | **6/10** | **9/10** | 3 | **0** | 90,721 | 89s |

Per module, v5:

| module | seeded bug | success | found | false positives |
|---|---|---|---|---|
| `examples/pricing.py` | `shipping_cost`: `> 100` instead of `>= 100` | 2/5 | 4/5 | 2 |
| `examples/inventory.py` | `normalize_sku`: no `strip()` | 4/5 | 5/5 | 1 |

v5 had 0 SDK task-context refusals (F5 workaround) and about 33 LLM calls per run (about 7 per `Agent.run`, see F11).

## What the numbers taught us

- **v2 → v3:** precision went up (8 → 3 false positives), but recall dropped. The skeptical verifier judged whole
  parametrized tests, and when one case was ambiguous it discarded the real bug along with it.
- **v3 → v4:** one assert per test made every verdict apply to one case, and recall recovered.
- **v4 → v5:** in 2 runs the *fixer* rewrote a failing test to match the buggy output
  (`normalize_sku(' ab 12 ') == '-AB-12-'`). Prompts cannot rule that out, so v5 enforces it in code: an edit that
  changes a documented `input -> output` example is rejected and reported as a source bug.
- **Remaining false positives** are model arithmetic or assumptions about undocumented cases
  (e.g. several inner spaces). The oracle catches them, but MinionTest itself still reports them.

## After v5: quote grounding (not benchmarked)

While recording the demo, a run reproduced a v3-era failure: the VERIFY agent claimed the docstring said
"over 100.00" (it says "100.00 or more"), labeled the real bug `test_bug`, and FIX rewrote the test to match the
bug. Fix, enforced in code: every `test_bug`/`source_bug` verdict must carry a `quote` that appears word for word
in the docstrings. Ungrounded verdicts are rejected; if no agent grounds its verdict, the test goes to
*needs human review* and is neither fixed nor reported as a bug. Covered by unit tests; no new benchmark run.
