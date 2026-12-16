# Cortensor real-URL transcript (real page, real model)

Captured 12 Dec 2026 (WIB; fetch timestamps in the run are UTC). This is
**not** a synthetic fixture: the source is the live public Cortensor
Hackathon #5 documentation page, fetched at run time via the same
`--source https://...` URL path the CLI exposes:

    https://docs-v2.cortensor.network/ecosystem/hackathon-5/

Two claims against that page: the true first-place prize ($500 in $COR,
supported) and a figure-mismatch variant ($5,000, unsupported). The
freshness window is widened to 90 days because the page is reference
documentation (last updated 2026-10-07); the window is printed in the
run, not hidden. Provider: DeepSeek V4.1 Flash via an OpenAI-compatible
gateway through a local forwarding proxy (127.0.0.1 base URL; key stayed
in the credential vault). Command:

    EVIDENCE_DESK_BASE_URL=<gateway>/v1 EVIDENCE_DESK_MODEL=deepseek-v4.1-flash \
    EVIDENCE_DESK_API_KEY=<env only> python demo/run_cortensor_demo.py --pace-seconds 45

Both claims: `mode=model`, gatherer `tool_calls: 2`, reviewer agreed.
Confidence 0.50 is the schema default (model omitted the field).

```text
EvidenceDesk Cortensor demo — provider: openai-compatible endpoint http://127.0.0.1:8791/v1 model deepseek-v4.1-flash
source (real page, fetched live): https://docs-v2.cortensor.network/ecosystem/hackathon-5/
fetched: 2026-12-11T22:02:02.144381+00:00
freshness window: 2160h (90d, reference docs)
========================================================================

[1/2] supported-500: Cortensor Hackathon #5 first place prize is $500 paid in $COR
  verdict=supported confidence=0.50 mode=model
  quote [hackathon-5 @4293:4590] "Award Total prize Liquid $COR upfront $COR in a one-month staking lock 1st place $500 $250 $250 2nd place $300 $150 $150 3rd place $200 $100 $100 4th place $100 $50 $50 5th place $50 $25 $25 Total proposed prize pool: $1,150. For each award"
  figures matched=['$500'] mismatched=[]
  freshness: Newest source date 2026-10-07 is 1582.0h old (window 2160h).
  reviewer agree=True: The cited text directly supports the claim. The row '1st place $500 $250 $250' under the headers 'Award | Total prize | Liquid $COR upfront | $COR in a one-month staking lock' establishes both the amount ($500) and the payment form ($COR, split evenly between liquid and one-month staked). The accompanying note — 'For each awarded prize, 50% will be distributed upfront as liquid $COR' — independently confirms that the award is denominated and paid in $COR, and that the headline figure equals the sum of the two $COR components ($250 + $250 = $500). The verdict therefore rests on quoted evidence that genuinely entails the claim, not on outside inference.
  stats: {"gatherer": {"input_tokens": 16624, "output_tokens": 3488, "cache_read_tokens": 2816, "llm_calls": 5, "tool_calls": 2, "tool_errors": 0, "duration_ms": 17777}, "agent": {"input_tokens": 6879, "output_tokens": 4932, "cache_read_tokens": 768, "llm_calls": 3, "tool_calls": 0, "tool_errors": 0, "duration_ms": 35922}, "reviewer": {"input_tokens": 6408, "output_tokens": 2883, "cache_read_tokens": 768, "llm_calls": 3, "tool_calls": 0, "tool_errors": 0, "duration_ms": 19395}}
  expected=supported -> OK

[2/2] unsupported-5000: Cortensor Hackathon #5 first place prize is $5,000 paid in $COR
  verdict=unsupported confidence=0.50 mode=model
  quote [hackathon-5 @4293:4590] "Award Total prize Liquid $COR upfront $COR in a one-month staking lock 1st place $500 $250 $250 2nd place $300 $150 $150 3rd place $200 $100 $100 4th place $100 $50 $50 5th place $50 $25 $25 Total proposed prize pool: $1,150. For each award"
  quote [hackathon-5 @0:167] "Hackathon #5 - Cortensor Docs Skip to content Docs v2 Public documentation for Cortensor setup, stack references, products, roadmap context, and legal/safety material."
  figures matched=[] mismatched=['$5,000']
  freshness: Newest source date 2026-10-07 is 1582.1h old (window 2160h).
  reviewer agree=True: The verdict is well-grounded. The cited prize table quote is verbatim and directly on point: it states '1st place $500 $250 $250' and totals the pool at $1,150, which neither states nor implies a $5,000 first-place prize. Since the claim's defining figure ($5,000) appears nowhere in any retrieved quote, the 'unsupported' verdict follows correctly, and the table actually pushes toward outright contradiction.
  stats: {"gatherer": {"input_tokens": 25244, "output_tokens": 4065, "cache_read_tokens": 6912, "llm_calls": 7, "tool_calls": 2, "tool_errors": 0, "duration_ms": 31735}, "agent": {"input_tokens": 9483, "output_tokens": 2937, "cache_read_tokens": 1024, "llm_calls": 3, "tool_calls": 0, "tool_errors": 0, "duration_ms": 9635}, "reviewer": {"input_tokens": 8892, "output_tokens": 2147, "cache_read_tokens": 1024, "llm_calls": 3, "tool_calls": 0, "tool_errors": 0, "duration_ms": 16052}}
  expected=unsupported -> OK

========================================================================
Cortensor demo PASSED
```
