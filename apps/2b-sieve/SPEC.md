# 2B-Sieve

## Goal
Give a small Indian CA/accountant a local-first monthly GSTR-2B vs purchase-register reconciler that locks exact matches in deterministic code, sends only the residual exceptions to a qwen2.5:3b OpenMinion agent, and never lets a suggested match become claimed ITC without an explicit approval callback. The interactive default asks a person; the recorded run labels its unattended `--approval allow` path.

## Type
build

## Problem and evidence
An accountant or CA article at a small Indian firm reconciles a Tally/ERP purchase register against the GST portal's GSTR-2B JSON during the monthly GSTR-3B window. Cloud reconciliation uploads client invoice data, while rigid rules fail on two opposite cases:

- A hard-coded ₹1 rounding tolerance turns valid ₹2–₹3 per-item rounding bills into manual mismatches. [india-compliance #5278](https://github.com/resilient-tech/india-compliance/issues/5278), opened 30 Nov 2026, asks for a configurable tolerance while keeping "Exact Match" strict.
- Loose matching can allocate different invoice numbers to each other. [india-compliance #4642](https://github.com/resilient-tech/india-compliance/issues/4642) reports exactly that.
- Format drifts such as `ADS247-105761553` are flagged as missing in the purchase register. [india-compliance #4843](https://github.com/resilient-tech/india-compliance/issues/4843).

The hackathon's own submission checklist asks for safe evidence with "secrets removed"; sending client GSTINs, invoice numbers and unit prices to a hosted model is the opposite. A local model plus deterministic accounting rules is the useful middle.

## References
- [DoraHacks Hackathon #5](https://dorahacks.io/hackathon/2418/detail) and [official rules](https://docs.cortensor.network/community-and-ecosystem/hackathon/hackathon-5.md) — objective, submission checklist and weights.
- [OpenMinion 0.1.27](https://github.com/openminion/openminion) — documented SDK surface; `Agent`, `@tool`, sessions, structured output and `approval_callback` are exercised.
- [Cortensor community-projects](https://github.com/cortensor/community-projects) — searched 176 open Hackathon #5 PRs; no GST/GSTR-2B entry found.
- [Public Sandbox GSTR-2B sample](https://in-co-sandbox-gst-test-storage.s3.ap-south-1.amazonaws.com/gstr-2b-reconciliation/gstr-2b.json) — used only to shape the portal JSON fields; the committed fixture is synthetic.

## Decisions
- Concept picked from OpenBot Teammate's three: **2B-Sieve** (GST reconciliation for Indian MSME accountants), chosen over DRC-Shield and RecoBench-2B because it has the clearest real user, the strongest local-privacy reason and no near-twin in the event.
- Exact matching is deterministic and zero-tolerance. Tolerance applies only to suggestions and never auto-claims ITC.
- The agent may propose matches. A validator and then an approval callback decide what enters the claimed ledger. The default mode prompts a person; the recorded run uses `--approval allow` and the report states that no human was prompted.
- Scope v1: GSTR-2B B2B invoices only; no credit notes, imports, ISD, reverse charge or GSTR-2A.
- Provider: local Ollama `qwen2.5:3b` for the demo; any OpenMinion-configured provider can replace it. Portal is not required by the rules and no key is assumed.
- The input fixture is synthetic and labelled. No client data is used or committed.
- No feature is posted, submitted, pushed or opened as a PR by this build.

## Hard rules
- No login, wallet, extension or API key on the judge path.
- No claimed ITC above GSTR-2B eligible ITC; no auto-claim of a number mismatch without an explicit alias.
- Secrets and personal data stay local. Public files must not contain real client GSTINs, names or invoice data.
- The demo must show the recorded real model run and approval callback; it must not invent output.
- Submitted repo PR must include README, working example, 1–5 minute video, Building Blocks Tested and What We Learned.

## Stack / tools
- Python 3.11, OpenMinion 0.1.27, Pydantic, pytest, local Ollama `qwen2.5:3b`.
- One static HTML report generated from a real run; no web server needed for the report.

## Art & tone direction
- Palette: paper `#f4efe4`, ink `#16213a`, expense red `#b23a2b`, credit green `#23684a`, tax gold `#c49a3f`.
- Type: Georgia for the report headline and ruled paper, system monospace for figures and the terminal.
- Signature look: a ruled paper ledger with a large "₹ safe ITC" number and rubber-stamp tiers: Exact, Reviewed, Unresolved and Blocked.
- Wow moment: the wrong-invoice trap visibly receives a **BLOCKED** stamp from deterministic code while the approved rows receive **REVIEWED**.

## Acceptance criteria
- [x] `python -m pytest -q` passes with no model or network.
- [x] `python -m two_b_sieve analyze ...` produces a deterministic reconciliation with 32 exact matches and 8 purchase-side exceptions on the committed 40-invoice fixture.
- [x] A real OpenMinion qwen2.5:3b run returns a validated proposal batch; accepted suggestions require an approval callback and are listed separately from exact matches.
- [x] The validator rejects a wrong-number match and never lets an ineligible 2B invoice through.
- [x] `CLAIMED ITC <= GSTR-2B ELIGIBLE ITC` is checked before any output is written.
- [x] The static report shows locked, pending and blocked rows with real numbers and the model/provider used.
- [x] README, BUILDING_BLOCKS_TESTED.md, WHAT_WE_LEARNED.md, demo video and the community-projects PR package exist.

## Testing seam
The highest seam is the CLI result JSON and report HTML: all deterministic rules are tested through `reconcile()` without a model; the model/approval path is monkeypatched in unit tests and exercised once with a real local Ollama run recorded in `demo/evidence/`.

## Out of scope
- GSTR-1/3B filing, DRC-01C drafting, e-invoice validation, tax advice, or any actual government portal upload.
- Credit notes, e-commerce, imports, ISD, reverse-charge and annual reconciliation.
- Multi-client/organisation accounts, hosted storage, or a web login.

## Progress log
- 2026-12-18 — Read rules and OpenMinion. OpenBot Teammate returned three concepts; picked 2B-Sieve. Near-twin search: no GST entry in 176 Hackathon #5 PRs.
- 2026-12-18 — Deterministic engine, synthetic 40-invoice fixture, agent review/approval flow and report built. 16 tests initially passing.
- 2026-12-18 — Muse code review found the stale-approval risk, reverse-charge gap, output-before-cap ordering and incomplete-review path. Fixed and expanded to 28 tests.
- 2026-12-18 — Teammate final review found count/label confusion in the report, a missing 2B-ITC column, a stored prompt that was only the template, and missing community-project files. Fixed: 32 exact + 4 reviewed + 4 unresolved register rows; 2B ITC column; actual per-batch prompts; full PR folder.
- 2026-12-18 — Real OpenMinion run recorded: 32 exact, 8 exceptions, 5 candidate rows sent to the model, 5 model match proposals plus 3 rule escalations, 4 matches accepted, the 7777→7771 trap rejected by code, 1 approval batch. The run is in `demo/evidence/run.json`.
- 2026-12-18 — 2:21 captioned video, root report, README, Building Blocks Tested and What We Learned produced. No submission, push or PR made.
