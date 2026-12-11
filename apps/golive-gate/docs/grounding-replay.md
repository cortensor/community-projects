# Preventing false-ready reports

## Scope and judging relevance

Submission: [Go-Live Gate, BUIDL 50472](https://dorahacks.io/buidl/50472),
[submission PR #112](https://github.com/cortensor/community-projects/pull/112).
The [official Hackathon #5 criteria](https://docs-v2.cortensor.network/ecosystem/hackathon-5/#evaluation)
assign 25% to working functionality/useful outcome and 25% to building-block findings/improvement feedback.
This is a correction to my application, not a claim of a defect in OpenMinion itself.

I use the Cape Granite Connection website as the recorded example of the launch checks I perform at
Design Master Solutions. A well-formed JSON report is insufficient if its check statuses contradict the HTTP facts.
The SDK supplies typed output and permission handling; the application supplies this domain-specific validation.

## Reproduce without credentials

From the repository root, with the dependencies in `requirements.txt` installed:

```sh
python -m unittest -v test_checks test_grounding
```

The 13 tests in `test_grounding.py` use the saved 28 October facts. They inject judge replies and mock the
agent runner to exercise `gate.run` without a model call. Two publication tests call the real `save_report`
against a temporary directory. The other 15 tests exercise the HTTP checks and verdict consistency.

## Before and after

Baseline: standalone commit `bf95756` / submission branch `30bfd19`.

| Case | Before | After |
|---|---|---|
| All-pass reply with one unmet requirement, repeated for each of 11 checks | 11/11 return 0 and construct the publisher | 11/11 return 3, no publisher and no retained publication payload |
| Original good snapshot, all-pass reply | Returns 0 | Returns 0 and reaches publisher |
| 11 unmet-requirement snapshots with correct fail rows | Existing verdict rules | All reach publisher: exit 2 for the four blocking failures, 0 for the seven warning verdicts |
| Invalid JSON-LD labeled warn | Accepted | Rejected: the prompt explicitly requires fail |
| Publisher changes site, verdict or markdown | Writes altered arguments | All three rejected with ValueError before creating a directory |
| Exact validated publisher payload | Writes | Still writes report.md and facts.json; stored verdict equals the validated verdict |

The initial integration reproduction produced eleven `AssertionError: 0 != 3` failures. The later publication
reproduction produced six failures (three altered fields, unexpected files, wrong saved verdict, and JSON-LD warning).
After the correction: **28 tests, OK**. Removing the facts check would again allow the eleven false-ready cases.
These counts measure controlled injected responses, not how often a real model makes these mistakes.

## Live HTTP evidence, 11 December

[Fresh facts only](../examples/capegraniteconnection.com-20261211-facts-only/facts.json) were collected from
https://capegraniteconnection.com using the actual `checks.py` functions. The timestamp is in the JSON.
Home HTTP 200; title 63 characters; sitemap 45 URLs; missing path HTTP 404; no contradictions for an
injected all-pass row set. The historical snapshot has 44 sitemap URLs. The fresh fetch is **not** a new
model-backed run or a claim that the current model would return a particular verdict.

The [historical model-backed run](../examples/capegraniteconnection.com-20261028T174922Z/) and the demo
remain the evidence for the OpenMinion runtime. The new tests verify application behavior when its output
is inconsistent, and the exact arguments allowed at publication.

## Limits

- The baseline fixture is real collected data; the eleven defects and judge replies are deliberately injected.
- No paid API, Cortensor inference, or new real-model run was used for this correction.
- Evidence prose, proposed fixes and summaries remain model-generated; this guard validates statuses and
  preserves the validated payload, not the truth of every natural-language sentence.
- Canonical presence, sitemap URL count and other observations retain the existing check definitions.
  This change does not validate canonical destinations, every sitemap URL, or full SEO quality.
- The test's publisher mock checks routing. The two direct file-write tests check `save_report`. They do not
  retest OpenMinion's permission implementation or a live approval interaction.
- No customer time savings, adoption increase, award, or payment is claimed.
