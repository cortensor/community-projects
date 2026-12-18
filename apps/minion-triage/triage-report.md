# Issue triage — openminion/openminion

4 open issue(s) classified by MinionTriage (OpenMinion 0.1 SDK).

## Highlights

The maintainer should focus first on issue #1051, as it is a P1 bug causing test failures on clean checkouts. Next, address #1050 and #1052 to resolve closure judge errors and missing test configurations.

## P1

- **#1051 test_self_improvement_product_loop: opt-in closed run test fails on clean checkout (ctx fake missing context_llm_call_id)** (bug)
  - An end-to-end self-improvement product loop test fails on a clean checkout due to a missing context_llm_call_id attribute on a types.SimpleNamespace object.
  - Suggested labels: bug, tests, memory
  - Why: This is a concrete test failure on a clean checkout caused by a recent commit missing an attribute on a mock object, impacting test execution.

## P2

- **#1054 daemon serve outlives its deleted home and re-creates an empty skeleton on the next connection (0.1.25)** (other · ⚠ needs info)
  - Classification unavailable in this run.
  - Suggested labels: —
  - Why: Automated classification failed after retries (AgentOutputValidationError); a maintainer should triage this issue manually.
- **#1052 test-configs directory not in repo breaks 9 tests on a clean clone** (other · ⚠ needs info)
  - Classification unavailable in this run.
  - Suggested labels: —
  - Why: Automated classification failed after retries (AgentOutputValidationError); a maintainer should triage this issue manually.
- **#1050 Closure judge fails when final_answer is a JSON string: OpenRouter adapter decodes it into a dict** (bug)
  - Closure judgment validation fails because the OpenRouter adapter decodes a JSON string final_answer into a dict instead of retaining the string expected by ClosureJudgment.
  - Suggested labels: bug, adapter, closure-judge
  - Why: This is a clear bug report with observed behavior and version details where schema validation fails due to type mismatch between adapter decoding and model expectations.