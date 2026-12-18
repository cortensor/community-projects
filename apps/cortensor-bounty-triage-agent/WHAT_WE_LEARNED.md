# What We Learned — Actionable OpenMinion 0.1.27 Feedback

<a id="nine-offline-comparisons"></a>

## Ten offline comparisons

After installing the pinned SDK, run `python repro_sdk_matrix.py`. [Windows output](examples/sdk-checks.txt) includes both the inputs and observations. Start with #1236 to follow the [recorded GO decision](examples/issue-1236.json) through to a reproducible experiment. The agent name survives the same save/load operation that drops the vector options.

The live agent calls `APIRuntime.run_turn` and validates one report locally. #1218 tests that contract against the higher-level SDK. The registry check also runs the project's decorated GitHub tool against a fixture. The remaining cases isolate SDK behavior with synthetic inputs. None of these comparisons invokes a model or counts toward the 53 application tests.

| Report | Controlled observation on 0.1.27 | Practical recommendation |
|---|---|---|
| [#1218](https://github.com/openminion/openminion/issues/1218) · Single report | Swapping two reports in an array changes the accepted verdict. | Reject valid JSON of the wrong shape before attempting text recovery. |
| [#1233](https://github.com/openminion/openminion/issues/1233) · Tool arguments | Page 3 maps to index 2 directly and index 1 through the registry. | Pass validated arguments to the handler once. |
| [#1234](https://github.com/openminion/openminion/issues/1234) · Tool results | Scores survive while provider names and endpoints disappear. Renaming both keys preserves the records. | Clarify filtering rules and provide a documented way to return public identifiers. |
| [#1235](https://github.com/openminion/openminion/issues/1235) · Handoff | Both completed and failed targets return positive success and verification flags. | Distinguish delivery from target success. Check the target state before accepting work. |
| [#1236](https://github.com/openminion/openminion/issues/1236) · Persistence | Both dictionary modes and a temporary file reset enabled, search size and batch size. | Include vector settings in serialization and verify a round trip. |
| [#1237](https://github.com/openminion/openminion/issues/1237) · Isolation | Editing an export changes two independent retrieval budgets from 5 to 17. Editing the input changes both to 21. | Copy nested provider settings on import and export. |
| [#1238](https://github.com/openminion/openminion/issues/1238) · Boolean parsing | Native false works. Textual false enables flags and can trigger the unsupported watch path. | Parse explicitly or reject strings at the configuration boundary. |
| [#1239](https://github.com/openminion/openminion/issues/1239) · Cron | Recomputing one second before a pending run skips an hour. A 180-second stagger produces 180-second gaps on a minute schedule. | Account for pending occurrences and test offsets longer than the interval. |
| [#1240](https://github.com/openminion/openminion/issues/1240) · Windows time | A 09:30 job runs at 17:30 local time when the zone is omitted. Explicit Shanghai and UTC controls agree with their respective clocks. | Supply an IANA zone and warn when local detection falls back to UTC. |
| [#1260](https://github.com/openminion/openminion/issues/1260) · Saved runtime settings | Turning off tool schema shortlisting in the saved runtime block leaves it enabled. The reverse edit works. The neighboring context budget changes in both directions of the flag edit. | Check the generated copy in `system.runtime`. For a file you generated from one setting, remove only the duplicate flag before editing the top-level value. Retain deliberate system overrides. |

For #1235 through #1240 and #1260, `DIFF` means the result differs from the proposed behavior, which maintainers may choose to define differently. A successful exit means controls passed and observations were collected. #1240 prints `SKIP` outside Windows China Standard Time. The script reads the configured zone without changing it.

## From a GO decision to a reproducible report

The [recorded GO decision](examples/issue-1236.json) recommended checking vector settings after save/load. Run `python repro_config_roundtrip.py` after setup to follow that lead, then inspect the [captured output](examples/config-roundtrip.txt). The script uses synthetic settings, a temporary JSON file and no model calls.

| Test | What changed | What stayed stable |
|---|---|---|
| [#1236](https://github.com/openminion/openminion/issues/1236#issuecomment-7810594264) | Six one-field changes and one combined change each reverted to defaults through three routes. Even a disabled vector configuration lost a custom search size. | All six omitted/default controls kept their effective values. Both dictionary modes omitted the default section. |
| [#1237](https://github.com/openminion/openminion/issues/1237#issuecomment-7810594665) | Editing the source or an export changed both separately parsed configs. The effect persisted after a fresh export and parse. Both a nested retrieval limit and a list of provider tags showed this behavior in both export modes. | The typed agent name stayed isolated across all eight cases. |

On Windows, installed 0.1.27 (Python 3.12) and the [dev source tree](https://github.com/openminion/openminion/tree/fb0095b2c3c16c1129d11cbdfccad038e8a4d35d) (Python 3.11) produced identical output. The 29 differences are cases across two reports. Use `--strict` to exit with status 1 if differences remain. Both proposals await implementation approval.

### Separate upstream contribution

[LoganZ2 reported #875](https://github.com/openminion/openminion/issues/875). After a [maintainer handoff](https://github.com/openminion/openminion/issues/875#issuecomment-7801936359), QZIRAN contributed [PR #1241](https://github.com/openminion/openminion/pull/1241) to correct six error paths for invalid identity budget settings. [The maintainer confirmed the merge and 18 passing checks](https://github.com/openminion/openminion/issues/875#issuecomment-7806030919). Published-package verification is pending. This contribution is separate from the ten reports above.

<a id="four-github-review-checks"></a>

<a id="seven-github-review-checks"></a>

## Ten GitHub review and CI checks

Run `python repro_pr_review.py` after setup, or read the [recorded output](examples/pr-review-checks.txt). These checks exercise the SDK's GitHub integration and recurring review routine. Our live triage agent reads issues directly, so the following are separate SDK observations. The inputs are synthetic. No GitHub account, network call or model is required.

| Report | Observation | What to verify before acting |
|---|---|---|
| [#1261](https://github.com/openminion/openminion/issues/1261) | With the all-state filter, the routine reports a closed PR as newly opened. The open-only control excludes it. | Keep PR state when normalizing results and check it before classifying work. |
| [#1262](https://github.com/openminion/openminion/issues/1262) | An unavailable list tool and a successful empty list both mark PRs 7 and 8 closed. A missing context aborts. | Distinguish an unavailable snapshot from a confirmed empty list. |
| [#1263](https://github.com/openminion/openminion/issues/1263) | With complete successful snapshots, one closure repeats on the second empty poll. | Compare consecutive active sets separately from review history. |
| [#1264](https://github.com/openminion/openminion/issues/1264) | A fixture with 150 issue comments and a 100-row page cap returns only 100 at limit 150. Limits 99 and 100 work. | Request subsequent pages up to the combined limit. The fixture models a cap, not a particular live HTTP response. |
| [#1265](https://github.com/openminion/openminion/issues/1265) | A successful 20-row listing marks PR #1 closed when a 21st open PR arrives. Reading all 21 with the same cursor clears the false closure. | Verify missing PRs before announcing closures. |
| [#1266](https://github.com/openminion/openminion/issues/1266) | Two identical findings render twice. Separate rows for one PR retain only the last row’s hashes. | Group by PR and deduplicate before rendering and saving. |
| [#1267](https://github.com/openminion/openminion/issues/1267) | With only PR #7 in the facts, a skipped entry for #99 appears in the artifact and triggers the condition. A reviewed entry for #99 is dropped. | Check skipped entries against the same PR facts. |
| [#1268](https://github.com/openminion/openminion/issues/1268) | Moving the only failure from job 300 to 301 changes failure to success on an incomplete list. | Preserve observed failures and avoid a definitive pass when the unfiltered list is incomplete. |
| [#1269](https://github.com/openminion/openminion/issues/1269) | With a passing Actions run and zero legacy statuses, the default result stays pending. Naming the same check yields success. | Distinguish absent statuses from active ones. The fixture follows the [CI run](https://github.com/QZIRAN/cortensor-bounty-triage-agent/actions/runs/50096802151) on our own submission. |
| [#1270](https://github.com/openminion/openminion/issues/1270) | A clean approval without a summary leaves the same commit actionable on the next poll. Adding a summary prevents this. | Record validated approvals independently of notification text. |

The output matched on installed 0.1.27 and the [dev tree](https://github.com/openminion/openminion/tree/fb0095b2c3c16c1129d11cbdfccad038e8a4d35d). The [maintainer's review of #1261 through #1270](https://github.com/openminion/openminion/issues/1262#issuecomment-7830697532) describes independently running all ten fixtures and prioritizes incomplete observations in #1262, #1265 and #1268. The [separate review of #1260](https://github.com/openminion/openminion/issues/1260#issuecomment-7830698189) confirms the stale configuration mirror. Both reviews request proposals and keep implementation on hold.

## Single-report validation

[Upstream report #1218](https://github.com/openminion/openminion/issues/1218) covers the single-report contract in OpenMinion 0.1.27. Run `python repro_output_shape.py` alongside `agent.py`. This experiment uses a fixed runtime reply and the real public `Agent.run` and `Agent.run_stream` methods with our Pydantic `TriageReport`. It isolates SDK parsing from provider variability. No model service or credentials are needed.

| Reply | SDK result for both methods | Application result |
|---|---|---|
| One report for 541 | GO for 541 | GO for 541 |
| Array containing only 541 | GO for 541 | Reject |
| Array containing 274 then 541 | SKIP for 274 | Reject |
| Array containing 541 then 274 | GO for 541 | Reject |
| Array containing 274 then an empty object | SKIP for 274 | Reject |
| Empty array | Reject | Reject |

The SDK selected a nested object in eight of the twelve controlled calls. This counts chosen fixtures, not the frequency of errors from live providers. Pydantic itself rejects every array for the single-report schema. The SDK recovery step looks for an object after validation fails, even when the entire reply is already a JSON array.

The application uses `APIRuntime.run_turn` directly. Its earlier parser rejected JSON array strings but treated Python lists as message histories. Only an explicit `messages` history ending in an assistant message now takes that route. A report must also match the requested issue and repository. This is an application-side change. [A maintainer confirmed the behavior](https://github.com/openminion/openminion/issues/1218#issuecomment-7793793172) and asked us to hold SDK implementation pending coordination with #1169.

## Earlier configuration findings

We reproduced two previously reported configuration problems on Windows with Python 3.12.10 and OpenMinion 0.1.27. Earlier reports cover [the migration hint (#1066)](https://github.com/openminion/openminion/issues/1066) and [unsupported model keys (#1075)](https://github.com/openminion/openminion/issues/1075). This project contributes an offline comparison, a local diagnostic patch and a runtime integration example. No original discovery or upstream acceptance is claimed.

---

## Finding #1 (Bug): Contradictory Legacy Config Error Message
- **File**: `openminion/base/config/parser/payload.py` (lines 60–66 vs. lines 86–90)
- **Local check** — Run `python repro_sdk_finding.py` and inspect Case 3.
- **Steps to reproduce**:
  1. Pass a legacy `"provider": {...}` block to `OpenMinionConfig.from_dict(...)`.
  2. Line 86 raises:
     `ConfigError: Legacy config shape 'provider' is no longer supported. Use 'agent.provider' and 'providers.<name>' instead.`
  3. Follow that exact error message and add `"agent": {"provider": "openai"}`.
  4. Line 60 immediately rejects it:
     `ConfigError: Legacy 'agent' top-level block is no longer supported. Move fields to 'runtime.*' (system-wide) or 'agents.<id>.*' (per-agent).`
- **Impact**: New SDK users hit a contradictory dead-end loop during initial setup.
- **Upstream work.** [Issue #1066](https://github.com/openminion/openminion/issues/1066) and [PR #1067 by tunansong06-png](https://github.com/openminion/openminion/pull/1067) cover the diagnostic correction. Our [local comparison](patches/0001-fix-legacy-provider-error-message.patch) illustrates how line 89 could point to `agents.<id>.provider` and `providers.<name>`. It is separate from our merged contribution on #875.

The comparison uses installed-package paths. The OpenMinion source checkout adds a `src/` directory. To check the diff without modifying any files, run the following from the OpenMinion checkout root, replacing the example path with your local path to this project.

```bash
git apply --check --ignore-space-change --directory=src "/path/to/cortensor-bounty-triage-agent/patches/0001-fix-legacy-provider-error-message.patch"
```

The check passed against [the parser at fb0095b](https://github.com/openminion/openminion/blob/fb0095b2c3c16c1129d11cbdfccad038e8a4d35d/src/openminion/base/config/parser/payload.py#L89). The whitespace option accommodates Windows checkouts with CRLF line endings. This checks the file path and surrounding lines only. Case 3 above demonstrates the actual runtime behavior.

---

## Finding #2 (Bug): Silent Model Override Drop under `agents.<id>`
- **Reproducible script**: Run `python repro_sdk_finding.py`
- **Expected**: Setting `"model": "my-custom-model"` under `agents.default` overrides the active model (or raises a validation error).
- **Observed**: `OpenMinionConfig.from_dict(...)` silently ignores `agents.default.model` and falls back to `providers.openai.model = "gpt-4.1-mini"`.
- **Workaround**: Use `providers.openai.model` for shared configuration. Case 2 also verifies that the parser retains `agents.default.provider_config_overrides.model` for an individual agent. This check covers parsing only.
- **Recommended Improvement**: Emit a `ConfigValidationError` (or warning) when unknown keys such as `model` appear under `agents.<id>`.

---

## Finding #3 (SDK Ergonomics / Onboarding Gap): `APIRuntime` Python Surface
- **Observed**:
  - `APIRuntime.from_config(...)` requires keyword-only arguments (`config=`, `home_root=`, `data_root=`), does not support `async with`, and exposes `run_turn(payload=...)` rather than `run(...)`.
  - Minimal Python SDK quickstart snippets are absent from the PyPI wheel metadata.
- **Recommended Improvement**: Include a 15-line Python SDK quickstart in the PyPI README and optionally implement `__aenter__` / `__aexit__` on `APIRuntime` so `async with APIRuntime.from_config(...)` works idiomatically.
