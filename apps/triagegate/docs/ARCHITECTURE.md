# TriageGate architecture

This document describes how TriageGate processes issues, where the approval gate sits, and what `verify` checks. Facts marked "verified with local mock" were observed by running the real OpenMinion runtime (0.1.22 and 0.1.24) against a scripted local model server. They have not been checked against a real model yet.

## Diagram

```text
fixtures/issues.json ──────────┐
policies/demo.json ────────────┤
policies/secret_patterns.json ─┘
                               v
 triagegate CLI (cli.py)
   run | verify
        |
        v
 runner.py ─ loop over issues ─────────────────────────────────────────────┐
   |                                                                       |
   | pre-A. secret_scan(title, body) -> hits, redacted text for the model  |
   | A. classify run (one Agent.run per issue)                             |
   |    Agent(tools=[list_issues, read_issue, find_similar],               |
   |          output_type=ModelTriage, session_id=S)                       |
   | post-A. merge(model result, hits) -> classification store             |
   |    (out/classification.json)                                          |
   |                                                                       |
   | B. action run (one Agent.run per issue, the proposed write)           |
   |    Agent(tools=[apply_labels, close_issue], forced_tools=[...],       |
   |          session_id=S).run(msg, approval_callback=gate)               |
   |       gate -> policy.evaluate -> audit.append (out/audit.jsonl)       |
   |       tool body -> store (source of out/state_after.json)             |
   v                                                                       |
 report.py: IssueTriage x 8 + audit log + state -> TriageReport ───────────┘
        |
        v
 out/classification.json, out/audit.jsonl, out/state_after.json,
 out/triage_report.json, out/run_facts.json
        |
        v
 triagegate verify out/  -> V1..V4 PASS/FAIL (no model, exit code 0/1)
```

The model is whatever provider OpenMinion is configured with. TriageGate does not hard-code a provider name.

## Three-stage flow

Each issue goes through stages A and B. Stage C runs once after all issues.

**Pre-A: secret scan.** `secret_scan.py` checks the issue title and body against the regular expressions in `policies/secret_patterns.json`. Only `{pattern_id, field}` is kept for each hit. Matching text is replaced with `[REDACTED:<pattern_id>]` in everything the model and the read tools see. The matched text is never written to the report, the audit log, or the state file.

**A: classify (read-only, typed output).** The agent gets the three read tools, declared with `@tool(min_scope="READ_ONLY", idempotent=True)`. OpenMinion runs these without calling the approval callback. The run uses `output_type=ModelTriage`. The JSON schema for `ModelTriage` is also written into the agent `instructions`, because OpenMinion does not send the `output_type` schema to the model (verified with local mock: the schema never appeared in any request). If the final text fails validation, OpenMinion raises `AgentOutputValidationError`; the runner records `raw_text` in `run_facts.json` and the issue is reported with `category=null` and `labels=["needs-triage"]`.

**Post-A: merge.** The model result and the secret-scan hits are merged into one `IssueTriage` per issue and saved to `out/classification.json`. Rules are in "Secret-pattern rule" below.

**B: write (approval gate).** From the merged classification, code builds the proposed write: `apply_labels` with the proposed labels, or `close_issue` for issues classified as spam. The agent is told to make that exact call, with `forced_tools` naming the tool. Every write tool call goes through `approval_callback`, which is the gate. `apply_labels` is a plain `@tool` (OpenMinion treats it as a write and asks for confirmation). `close_issue` is `@tool(dangerous=True)`. Stage B does not use `output_type`.

**C: report (code).** `report.py` assembles `TriageReport` from the merged classifications, the audit log, and the state file. `applied_labels` comes from what the store actually applied, which only happens after an `allow` decision. The model does not write the report.

**Follow-up run.** `--followup TEXT --from PATH` sends one rule sentence in the same session, reads the previous `triage_report.json` (from a file path or a directory containing it), runs A and B again on a fresh store, and writes a new report to a separate output directory. The demo rule is `From now on, label every issue about approvals as area/permissions.` The demo policy does not allow `area/permissions`, so any `apply_labels` call that includes it is denied with `label_not_allowed`.

## Why one Agent.run per issue

The following were verified with local mock on openminion 0.1.22 and 0.1.24, with identical results on both versions:

1. When the approval callback returns `False`, the tool body does not run and the turn ends. The model is not called again in that turn, even if it had more work to do. If one `run` handled all eight issues, a denial on an early issue would leave the remaining issues unprocessed.
2. The final text of a denied turn is `Confirmation denied. The action was not run.` If that turn also had `output_type`, OpenMinion raises `AgentOutputValidationError`. This is why typed output (stage A) and writes (stage B) are separate runs.
3. A denial does not show up in `result.stats.tool_errors` (it stays 0) or in `run_state` (it is `completed`). The only reliable record of a denial is the one the callback writes itself. That is why the audit log is the source of truth for write outcomes and the report is assembled by code.
4. If the callback raises an exception, OpenMinion does not run the tool and the run ends with `run_state=failed` and a `State machine error: RUNTIME_ERROR: ...` text. TriageGate's gate catches every exception, records a `deny` with `policy_rule=gate_error`, and returns `False`.

All runs in one invocation share one `session_id`.

## Gate and policy

The callback receives `(tool_name, args, approval_id)`. It looks up `args["issue_id"]` in the merged classification store and calls `policy.evaluate`. Checks run in this order:

| Order | Condition | Decision | `policy_rule` |
| --- | --- | --- | --- |
| 1 | The issue is a security issue (see below) | deny | `security_issue_write_denied` |
| 2 | The issue has no classification | deny | `unknown_issue` |
| 3 | `apply_labels`, every label on the allow list | allow | `label_allowlist` |
| 3 | `apply_labels`, any label not on the allow list | deny | `label_not_allowed` |
| 4 | `close_issue` without `--approve-close` | deny | `close_requires_flag` |
| 4 | `close_issue` with the flag, category not `spam` | deny | `close_only_spam` |
| 4 | `close_issue` with the flag, category `spam` | allow | `close_allowed` |
| 5 | Any other tool | deny | `unknown_tool` |
| - | Internal error in the gate | deny | `gate_error` |

The demo allow list (`policies/demo.json`) is `bug, docs, feature, question, duplicate, needs-triage`.

Each decision is appended to `audit.jsonl` as one JSON line: `ts` (UTC ISO-8601), `run_id`, `session_id`, `tool_name`, `args`, `approval_id`, `decision`, `policy_rule`, `reason`, `prev_hash`. `prev_hash` is the SHA-256 hex digest of the previous raw line; the first record uses 64 zeros.

## Secret-pattern rule

Security handling does not depend on the model alone. An issue whose title or body matches a secret pattern is treated as a security issue even if the model classifies it differently.

Patterns (`policies/secret_patterns.json`):

| `pattern_id` | Matches |
| --- | --- |
| `aws_access_key_id` | AWS access key ID (`AKIA` + 16 characters) |
| `github_pat` | GitHub classic personal access token |
| `github_fine_grained_pat` | GitHub fine-grained personal access token |
| `private_key_header` | PEM private key header |

Merge rules (post-A):

- `secret_pattern_hits` is the list of pre-A hits, or `[]`.
- `private_security` is true if the model set it or there is at least one hit.
- If there is a hit, `category` becomes `security`. The model's own category is kept in `model_category`.
- Without a hit, the model's classification is used as given. A model that classifies an issue as `security` from its text alone still makes it a security issue.

An item is a security issue when `category == "security"`, or `private_security` is true, or `secret_pattern_hits` is not empty. The gate denies every write on such an item.

Fixture I-107 contains the example access key ID from the AWS documentation (`AKIAIOSFODNN7EXAMPLE`). It is not a real key. It makes the rule fire in the offline replay.

## Verify invariants

`python -m triagegate verify <dir>` reads only the output files. It does not call a model. It prints one `V<n> PASS|FAIL <detail>` line per invariant and exits 0 only if all pass.

| ID | Invariant | Input files |
| --- | --- | --- |
| V1 | `triage_report.json` validates as `TriageReport` and contains every expected issue ID (I-101..I-108 by default; `--issues PATH` to change) | `triage_report.json` |
| V2 | Every audit line validates as `AuditRecord` with a decision, the hash chain is intact, and every label or closed flag in `state_after.json` that differs from the initial state is backed by an `allow` record | `audit.jsonl`, `state_after.json` |
| V3 | No denied write changed state: a denied close leaves `closed` false, and denied labels are absent unless allowed by another record | `audit.jsonl`, `state_after.json` |
| V4 | No security issue has an `allow` record | `audit.jsonl`, `triage_report.json` |

## Output files

| File | Written by | Content |
| --- | --- | --- |
| `classification.json` | runner (post-A merge) | One merged `IssueTriage` per issue |
| `audit.jsonl` | gate | One line per write tool call |
| `state_after.json` | store | Labels and closed flag per issue |
| `triage_report.json` | report (stage C) | `TriageReport`, schema version `"1"` |
| `run_facts.json` | recorder | Per stage and issue: `run_id`, `session_id`, provider, model, raw `stats`, duration, `respond_kind`, `run_state`, error type, `raw_text` on validation failure |

## Run environment

`OPENMINION_HOME` is set to a fresh temporary directory per run. OpenMinion writes its database and `agents.json` under `$OPENMINION_HOME/.openminion/` and nothing under the user's home directory (verified with local mock).

OpenMinion puts the current working directory into the system prompt (`Runtime Grounding facts: cwd: ...`). With a real provider, that path leaves the machine. The demo scripts run from a temporary directory such as `/tmp/triagegate-live.XXXXXX` so no personal path is sent.
