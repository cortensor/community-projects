# 2B-Sieve

**A local-first GSTR-2B reconciler that keeps the model out of the claim.**

2B-Sieve matches a purchase register to GSTR-2B at paise precision. Exact matches are locked by Python. Only the candidate rows go to a local qwen2.5:3b OpenMinion agent. The agent may propose a match; deterministic code and an approval callback decide whether it enters the claimed set.

## Judge path

| What | Where |
| --- | --- |
| One-page evidence sheet | [index.html](index.html) — no login, no server, no wallet |
| Demo video (2:21, captioned) | [1080p MP4](demo/2b-sieve-demo.mp4) · [720p copy](demo/2b-sieve-demo-720p.mp4) · [poster](demo/2b-sieve-poster.png) |
| Working example | `python -m two_b_sieve analyze` (deterministic, seconds) or `python -m two_b_sieve run` (real model) |
| What was built at this event | 17–18 Dec 2026: all application code, tests, synthetic fixture, report and demo. The `event-start` tag marks the first implementation commit; there was no pre-event code. |
| Built on | [OpenMinion 0.1.27](https://github.com/openminion/openminion) (`Agent`, typed output, `@tool`, approval callback, sessions, diagnostics) |
| Rule compliance | [SPEC.md](SPEC.md), [RESEARCH.md](RESEARCH.md), [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md), [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md) |
| Licence | [MIT](LICENSE) |

**Measured on the recorded run:** 40 purchase rows vs 40 GSTR-2B documents. Python locks 32 exact matches. Of 8 exception rows, 5 had a close candidate and went to qwen2.5:3b; 3 with no close candidate were rule-escalated without a model call. The model proposed 5 matches; deterministic code accepted 4 and **blocked the 7777→7771 wrong-number proposal**. Result: 36/40 register invoices have GSTR-2B evidence, **₹1,64,165.00 backed**, **₹6,665.50 held back**, and no ineligible or unproven match claimed. The full run is in [demo/evidence/run.json](demo/evidence/run.json); each actual batch prompt is in `agent.run.calls[].prompt`.

The held-back ₹6,665.50 reconciles to ₹6,660.00 of open book ITC plus ₹5.50 of rounding excess on the two reviewed rounding rows. The report shows both columns.

The fixture is **synthetic**. That is deliberate: a public repo must not contain real client GSTINs, invoice numbers or prices. The failure modes are copied from real public issue reports: a fixed ₹1 tolerance ([india-compliance #5278](https://github.com/resilient-tech/india-compliance/issues/5278)), a mismatched-number allocation ([#4642](https://github.com/resilient-tech/india-compliance/issues/4642)), and a format drift that hides a valid invoice ([#4843](https://github.com/resilient-tech/india-compliance/issues/4843)).

## The problem

An accountant or CA article at a small Indian firm reconciles a Tally/ERP purchase register against the portal's GSTR-2B JSON during the monthly GSTR-3B window. The register is the books; GSTR-2B is what the suppliers actually filed. A wrong automatic match can over-state input tax credit. A rigid rounding rule sends valid ₹2–₹3 bills to manual review.

Cloud AI is not an easy answer: the input is client GSTINs, invoice numbers, rates and taxable values. This build keeps the model on the local machine and keeps every accounting decision in code.

## How it works

```text
purchase_register.csv ──┐
                        ├─► exact matcher (Python, zero tolerance) ── 32 locked matches
gstr2b.json ────────────┘                    │
                                             ├─► bounded candidate rows (5 in the fixture)
                                             │
                              OpenMinion Agent on qwen2.5:3b ── typed proposals / escalations
                                             │
                              deterministic validator ── 4 accepted, 1 wrong-number trap rejected
                                             │
                              approval callback + write tool ── reviewed matches committed
                                             │
                              ITC cap: claimed ≤ GSTR-2B eligible ── report + chase list
```

1. **Exact ring.** Same GSTIN, same invoice number after punctuation normalisation, same date and every tax amount at paise precision. No tolerance. Ineligible and reverse-charge 2B documents never enter. See [engine.py](src/two_b_sieve/engine.py#L276).
2. **Candidate ring.** Only same-GSTIN documents with at least two of invoice number, date and amount evidence reach the model. The candidate keeps its evidence and delta. A wrong-number lookalike is still a candidate, but with `same_number=false` and `alias_used=false`.
3. **Agent ring.** One OpenMinion `Agent` per bounded batch with `output_type=ProposalBatch`; no tools in this turn. The model cannot write. It must return one proposal for each row it sees. See [agent.py](src/two_b_sieve/agent.py#L115).
4. **Code ring.** `validate_proposals()` re-checks GSTIN, date, number or explicit alias, tolerance, ITC eligibility and unused portal documents. See [engine.py](src/two_b_sieve/engine.py#L453).
5. **Approval ring.** Only accepted rows become a pending batch. The Agent then has one `@tool` write function. It accepts a batch id, never invoice values, and runs only after `approval_callback` allows that exact tool and batch once. See [agent.py](src/two_b_sieve/agent.py#L288) and [agent.py](src/two_b_sieve/agent.py#L320).
6. **Cap.** `claimed ITC <= GSTR-2B eligible ITC` is checked in the validator, again in the write helper, and once more before the CLI writes any output. See [engine.py](src/two_b_sieve/engine.py#L569).

The report's "Reviewed" rows in the recorded run are placed there by `--approval allow`; the report says that explicitly and says no human was prompted. Normal interactive use defaults to `--approval prompt`, which asks in the terminal. The default is the human path; `allow` exists so the run can be reproduced unattended.

## OpenMinion SDK workflow

- **Execution:** `Agent` with `output_type=ProposalBatch` validates the typed answer. Two attempts are allowed for an invalid model reply.
- **Tools:** the only write is `commit_reviewed_matches` (`@tool(min_scope="WRITE_SAFE", idempotent=False)`), forced through `forced_tools=["commit_reviewed_matches"]` in the commit turn.
- **Permissions:** `approval_callback(tool_name, args, approval_id)` allows only the expected tool and batch, once. A missing callback leaves OpenMinion's `policy_confirmation_prompt` in place.
- **Sessions:** `session_id` is explicit and shared by the review and commit turns. `openminion sessions timeline <id>` shows tool calls as tool rows. See [session-timeline.md](https://github.com/openminion/openminion/blob/main/docs/session-timeline.md).
- **Diagnostics:** `AgentRunResult.stats` records LLM calls, tool calls and durations; the report separates the 4 review batches from the approval run. `openminion doctor --json` was run separately.
- **Prompt evidence:** `agent.prompt_template` is the full 8-row template; `agent.run.calls[].prompt` is the exact text sent to the model for each bounded batch.
- **Error path:** `ProviderError`, `TurnTimeoutError` and `AgentOutputValidationError` are handled in [agent.py](src/two_b_sieve/agent.py). The provider-failure path was not live-fault-injected; tests cover the cap, malformed inputs and stale approvals.
- **Not used:** OpenMinion memory, skills, tasks, delegation and subagents. The prior-month alias file is an application-level JSON store, not `MemoryBundle`; that keeps the alias ablation deterministic. This is stated in [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md).

## Run it

Prerequisites: Python 3.11, [Ollama](https://ollama.com/download), and about 2 GB for `qwen2.5:3b`. No API key, Portal key or wallet.

```bash
git clone https://github.com/safwaankira/2b-sieve.git 2b-sieve
cd 2b-sieve
python3.11 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
# uv alternative: uv venv --python 3.11 .venv && uv pip install --python .venv/bin/python -e ".[dev]"
ollama pull qwen2.5:3b
export OPENMINION_HOME="$PWD/.openminion-home"
export OPENMINION_DATA_ROOT="$PWD/.openminion-home/.openminion"
.venv/bin/openminion setup --provider ollama --model qwen2.5:3b --no-chat

# deterministic baseline, no model
.venv/bin/python -m two_b_sieve analyze

# real model run; --approval prompt is the interactive default
.venv/bin/python -m two_b_sieve run --approval prompt

# unattended run used for the recorded report
.venv/bin/python -m two_b_sieve run --approval allow --model-label "Ollama qwen2.5:3b"
```

`run` writes `out/run.json`, `out/chase_list.csv`, `out/index.html` and, only after approval, `out/approved_matches.json`. The committed report is [index.html](index.html), generated from [demo/evidence/run.json](demo/evidence/run.json).

The model call takes minutes on a 3B local model. On the recorded run: 4 review batches, 12 review LLM calls plus 8 approval-turn LLM calls, 1 tool call, 296.8 seconds total. A stronger configured provider (including Cortensor Portal when available) can replace the local one without changing the application; no Portal access was assumed or claimed.

Tests run with no network and no model:

```bash
.venv/bin/python -m pytest -q
```

## Every claim maps to

| Claim | Evidence |
| --- | --- |
| 32 exact matches, 8 exceptions, 3 GSTR-2B docs with no close purchase candidate | `fixtures/`, [test_engine.py](tests/test_engine.py), [demo/evidence/run.json](demo/evidence/run.json) |
| 4 reviewed matches committed | `demo/evidence/run.json` → `agent.review.accepted`, [approved_matches.json](demo/evidence/approved_matches.json) |
| 1 wrong-number proposal blocked | `demo/evidence/run.json` → `agent.review.rejected`; [test_validator_accepts_four_and_blocks_the_wrong_number_trap](tests/test_engine.py) |
| ₹1,64,165.00 claimed ≤ ₹1,70,105.00 eligible | `demo/evidence/run.json` → `claim`, `guardrails`; [test_claimed_itc_is_capped_and_counts_only_approved_rows](tests/test_engine.py) |
| No reverse-charge or ineligible ITC claimed | [test_reverse_charge_is_never_exact_or_accepted](tests/test_review_fixes.py), [engine.py](src/two_b_sieve/engine.py#L208) |
| Model omission blocks the commit | [test_model_omission_blocks_the_commit](tests/test_review_fixes.py) |
| Stale approval file cannot make a run look committed | [test_stale_approved_file_is_removed_before_commit_turn](tests/test_review_fixes.py) |
| No real client data in the repo | [fixtures/README.md](fixtures/README.md), [scripts/generate_fixtures.py](scripts/generate_fixtures.py) |
| No near-twin GST entry in the event | [RESEARCH.md](RESEARCH.md) — searched 176 open Hackathon #5 PRs |

## Honest limits

- Scope is B2B invoices only. Credit notes, B2BA amendments, imports, e-commerce, ISD and reverse charge are out of scope; reverse-charge input is blocked from claims.
- The exact ring is intentionally strict: it does not resolve dates, prefixes or aliases automatically. Those go to the agent and a human.
- qwen2.5:3b is non-deterministic. The recorded run proposed the wrong-number trap and the code rejected it; a different run missed one prefix alias and left it open. The app never commits a reviewed match when a candidate row was omitted after its retries. The 3B result is evidence of the guardrail, not a claim that the model is reliable.
- The concrete model tag is not exposed as a measured field in `AgentRunResult` (OpenMinion reports `provider=ollama` and model role `brain-orchestrator`). The report shows both those measured fields and the operator label separately. See [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md).
- The report is a local static file. There is no filing, portal upload, tax advice or wallet interaction.

## Credits

- [OpenMinion 0.1.27](https://github.com/openminion/openminion) (Apache-2.0) provides the runtime, typed Agent, tool decorator, approval callback, sessions and diagnostics.
- Problem evidence is from the public [india-compliance](https://github.com/resilient-tech/india-compliance) issue tracker (#5278, #4642, #4843). No code from that project was copied.
- The portal JSON field shape follows a [public Sandbox sample](https://in-co-sandbox-gst-test-storage.s3.ap-south-1.amazonaws.com/gstr-2b-reconciliation/gstr-2b.json); no rows or supplier data were copied.
- No third-party Python packages beyond the OpenMinion dependency set and pytest (development) were added.
- AI-assisted development; the workflow, tests, run evidence and review notes are included for inspection.
- The video narration uses macOS synthetic speech (voice: Ava). The video builder requires Pillow (already in OpenMinion's dependency set), ffmpeg and `say`; none of those are needed to run the agent.
