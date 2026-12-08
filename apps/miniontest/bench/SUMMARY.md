# Benchmark summary

`uv run python scripts/bench.py --runs 5 --label <version>`: 5 runs per example module per version,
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
| v5 | + code-enforced docstring-example guard, rewrite on load errors | 10 | 6/10 | 9/10 | 3 | 0 | 90,721 | 89s |
| v6 | + quote grounding, documented-exception guard, needs-review; 4 modules | 20 | 14/20 | 16/20 | 2 | 0 | 75,671 | 90s |
| **v7** | + import guard on fixes; first drafts kept | 20 | **16/20** | **19/20** | **3** | **0** | 77,112 | 80s |

v2–v5 used two modules (pricing, inventory). v6 adds two modules with new kinds of bug. On the two original modules
alone, v6 scored 6/10 success, 8/10 found and 2 false positives, against 6/10, 9/10 and 3 in v5. That is about the same
within the noise of 10 runs. The new guards target failure modes those two modules rarely trigger.

Per module, v7 (v6 in parentheses):

| module | success | found | false positives |
|---|---|---|---|
| `examples/pricing.py` | 4/5 (2/5) | 5/5 (3/5) | 1 (1) |
| `examples/inventory.py` | 3/5 (4/5) | 5/5 (5/5) | 2 (1) |
| `examples/billing.py` | 4/5 (4/5) | 4/5 (4/5) | 0 (0) |
| `examples/grades.py` | 5/5 (4/5) | 5/5 (4/5) | 0 (0) |

With 5 runs per module, one run is 20 points, so most of these differences are noise. The import guard can only
explain the grades change; the pricing gain is not something v7 changed. v7 had 0 SDK refusals and averaged about
30 LLM calls per run.

Per module, v6:

| module | seeded bug (kind) | success | found | false positives |
|---|---|---|---|---|
| `examples/pricing.py` | `shipping_cost`: `> 100` instead of `>= 100` (boundary) | 2/5 | 3/5 | 1 |
| `examples/inventory.py` | `normalize_sku`: no `strip()` (missing step) | 4/5 | 5/5 | 1 |
| `examples/billing.py` | `split_bill`: extra cents go to the last shares (order; sum stays exact) | 4/5 | 4/5 | 0 |
| `examples/grades.py` | `parse_percent`: clamps out-of-range input instead of raising `ValueError` (error contract) | 4/5 | 4/5 | 0 |

Per module, v5:

| module | success | found | false positives |
|---|---|---|---|
| `examples/pricing.py` | 2/5 | 4/5 | 2 |
| `examples/inventory.py` | 4/5 | 5/5 | 1 |

v5 and v6 had 0 SDK task-context refusals (F5 workaround). v5 averaged about 33 LLM calls per run (about 7 per
`Agent.run`, see F11).

## Why billing and grades were added

Each seeds a defect that a test written by reading the code would accept, of a kind the first two modules did not
cover:
- `billing`: the sum stays exact and the shares differ by at most one cent, so only the spec's "the extra cents go to
  the first shares" exposes the bug.
- `grades`: every documented example still holds, so only the spec's error contract ("Raises ValueError ... outside
  0..100") exposes that invalid input becomes plausible data.

An offline test checks that every example differs from its oracle only in the seeded function, with identical
docstrings.

## What the numbers taught us

- **v2 → v3:** precision went up (8 → 3 false positives), but recall dropped. The skeptical verifier judged whole
  parametrized tests, and when one case was ambiguous it discarded the real bug along with it.
- **v3 → v4:** one assert per test made every verdict apply to one case, and recall recovered.
- **v4 → v5:** in 2 runs the *fixer* rewrote a failing test to match the buggy output
  (`normalize_sku(' ab 12 ') == '-AB-12-'`). Prompts cannot rule that out, so v5 enforces it in code: an edit that
  changes a documented `input -> output` example is rejected and reported as a source bug.
- **After v5, quote grounding:** while recording the demo, the VERIFY agent claimed the docstring said "over 100.00"
  (it says "100.00 or more") and the real bug was "fixed" away. Since then, every `test_bug`/`source_bug` verdict must
  quote the docstrings word for word, or the test goes to *needs human review*. v6 is the first benchmark with it.
- **grades, before v6:** the first manual run on grades exposed a new failure. WRITE produced the right tests
  (`parse_percent('101%')` and `('-1%')` must raise), and all 15 tests passed on the oracle. But TRIAGE and VERIFY
  both labeled the two failures `test_bug`: they quoted the right sentence and still drew the wrong conclusion. FIX
  then raised the `ValueError` inside the test itself, and the report said "suspected source bugs: none". Two fixes,
  enforced in code:
  - *Documented-exception guard:* when pytest says `DID NOT RAISE X`, the `pytest.raises(X)` block calls exactly one
    public function, and that function's docstring says "Raises X", the verdict is `source_bug`. The model is not
    asked. The guard trusts the test's choice of input, and the oracle measures whether that trust is misplaced.
  - *Nothing disappears:* a test still failing after the last fix round goes to *needs human review*.
  In v6, grades found the bug in 4/5 runs with 0 false positives.
- **The v6 grades miss (run 3):** the guard did not fire on the first version of the two tests. That version was not
  saved, so the reason is unknown. FIX then rewrote both tests with a broken import (`from grades import
  parse_percent`). They failed with `ModuleNotFoundError` and were classified as spec gaps. Next steps: save the
  first test file of every benchmark run, and reject a fix whose test no longer imports the module under test.
  *Both are implemented and were first measured in v7 (below).* `replace_test_function` rejects any import that does not
  resolve, and `bench.py` keeps `<module>-<time>-first.py` next to the final file. Run offline against the kept
  v6 files, the guard flags exactly the two broken tests of `grades-202555.py` and nothing in the other runs.
- **v7, what the first drafts show:** every v7 run kept its first test file, so each fix can be read as a diff.
  FIX changed the file in only 3 of 20 runs. No kept file has an unresolved import, and grades found its bug 5/5.
  The one miss (billing, run 1) is a guard gap, not model noise. The first draft asserted the documented
  `split_bill(1000, 3) == [334, 333, 333]` and failed on the bug. FIX then rewrote it to `[333, 333, 334]`,
  commented "based on observed behavior", and the bug disappeared from the report. The example guard did not stop it
  because it only reads `input -> output` examples of one-argument functions, and this one is a two-argument call
  written with `==`. Next step: extend the guard to `f(args) == value` examples in docstrings.
- **Remaining misses and false positives** are mostly model judgment: arithmetic, assumptions about undocumented
  cases (for example, several inner spaces), and verdicts that quote the right sentence but conclude wrongly. The
  oracle catches the false positives, but MinionTest itself still reports them.
