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

Two examples were added after v5 and are not benchmarked yet. Each seeds a defect of a new kind that a
code-reading test would accept:
- `examples/billing.py`: `split_bill` gives the extra cents to the last shares instead of the first. The sum stays
  exact, so only the spec exposes it.
- `examples/grades.py`: `parse_percent` clamps out-of-range input (`'150%'` -> `100.0`) instead of raising the
  documented `ValueError`, so invalid data becomes plausible data.

An offline test checks that every example differs from its oracle only in the seeded function, with identical
docstrings.

**What `grades` exposed (first manual run, before the fix below):** WRITE produced the right tests
(`parse_percent('101%')` and `('-1%')` must raise), and both fail only because of the seeded bug: all 15 pass on
the oracle. But TRIAGE and VERIFY both labeled them `test_bug`. They quoted the right sentence ("Raises
ValueError ... outside 0..100") and still drew the wrong conclusion. FIX's first attempt even raised the
`ValueError` inside the test itself. After two fix rounds the report said "suspected source bugs: none", and the two
failing tests were left out of the report.

**Two fixes, enforced in code:**
- *Documented-exception guard:* when pytest says `DID NOT RAISE X`, the `pytest.raises(X)` block calls exactly one
  public function, and that function's docstring says "Raises X", the verdict is `source_bug`, with the docstring
  sentence as evidence. The model is not asked. The guard trusts the test's choice of input; the oracle measures
  whether that trust is misplaced.
- *Nothing disappears:* a test still failing after the last fix round goes to *needs human review*.

**Live runs after the fix** (one run each, OpenAI `gpt-4.1-mini`, checked against the oracle like the benchmark):

| module | failing tests | pass on oracle | result |
|---|---|---|---|
| `grades` | 2 | 18/18 | success: 2 true positives, 0 false positives; the exception guard decided both |
| `billing` | 1 | 11/11 | success: 1 true positive, 0 false positives |

In the billing run, WRITE also miscalculated a tip (`tip_cents(102, 15) == 16`; 15.3 rounds to 15). TRIAGE called it a
`test_bug` and FIX corrected it, so it was not reported as a bug. One run each is a smoke test, not a rate; the
next benchmark version will cover all four modules.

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
