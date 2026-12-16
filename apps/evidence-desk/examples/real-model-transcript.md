# Real-model demo transcript (round 2: tool-calling gatherer)

Captured 12 Dec 2026 (WIB). Provider: DeepSeek V4.1 Flash via an
OpenAI-compatible gateway, reached through a local forwarding proxy
(hence the 127.0.0.1 base URL); the API key stayed in the credential
vault and never entered this repo, files, or logs. Command:

    EVIDENCE_DESK_BASE_URL=<gateway>/v1 EVIDENCE_DESK_MODEL=deepseek-v4.1-flash \
    EVIDENCE_DESK_API_KEY=<env only> python demo/run_demo.py --pace-seconds 45

What changed vs the round-1 run: the verdict workflow is now two turns.
A gatherer agent whose prompt contains no source text must call the
read-only `extract_quotes` / `check_figures` tools to see evidence —
both claims below show `gatherer tool_calls: 2` (round 1 recorded
`tool_calls: 0` because the grounding bundle was injected into the
prompt). A separate typed-output verdict turn then synthesises the
verdict; combining tool calls and `output_type` in one turn made the
model reply in markdown / wrong-shape JSON in our round-2 attempts, so
the turns are split (see BUILDING_BLOCKS_TESTED finding 3 notes).
Confidence shows 0.50: the model omitted `confidence` in its verdict
JSON and the schema default applied, rather than discarding the verdict.
The packet step hit a provider error mid-write and left a truncated
packet; the workflow now detects that and rewrites the approved packet
directly (note in claim 1). Pacing is for the free-tier rate limit
(10 provider requests/minute; each OpenMinion turn is several calls).

```text
EvidenceDesk demo — provider: openai-compatible endpoint http://127.0.0.1:8791/v1 model deepseek-v4.1-flash
========================================================================

[1/3] supported: Northwind Rail revenue rose 12% to $4.2 million in the third quarter
  verdict=supported confidence=0.50 mode=model
  quote [northwind-release.md @238:307] "Northwind Rail revenue rose 12% to $4.2 million in the third quarter."
  figures matched=['12%', '$4.2 million'] mismatched=[]
  freshness: Newest source date 2026-12-11 is 27.0h old (window 36h).
  duplicate: risk=low similarity=0.0
  reviewer agree=True: The cited quote matches the claim verbatim ('Northwind Rail revenue rose 12% to $4.2 million in the third quarter'), so as presented it directly supports the 'supported' verdict — same figure (12%), same amount ($4.2 million), same period (third quarter), same subject (Northwind Rail).
  note: Model packet-write failed (ProviderError); writing directly after human approval.
  stats: {"gatherer": {"input_tokens": 16309, "output_tokens": 2651, "cache_read_tokens": 2048, "llm_calls": 5, "tool_calls": 2, "tool_errors": 0, "duration_ms": 20819}, "agent": {"input_tokens": 6559, "output_tokens": 2015, "cache_read_tokens": 1664, "llm_calls": 3, "tool_calls": 0, "tool_errors": 0, "duration_ms": 14460}, "reviewer": {"input_tokens": 5446, "output_tokens": 1815, "cache_read_tokens": 1024, "llm_calls": 3, "tool_calls": 0, "tool_errors": 0, "duration_ms": 12749}}
  expected=supported -> OK

[2/3] unsupported-figure: Northwind Rail revenue rose 18% to $5.1 million in the third quarter
  verdict=unsupported confidence=0.50 mode=model
  quote [northwind-release.md @238:307] "Northwind Rail revenue rose 12% to $4.2 million in the third quarter."
  figures matched=[] mismatched=['18%', '$5.1 million']
  freshness: Newest source date 2026-12-11 is 27.0h old (window 36h).
  duplicate: risk=medium similarity=0.556
  reviewer agree=True: The cited quote directly contradicts the claim's figures: the source states revenue rose 12% to $4.2 million, while the claim asserts an 18% rise to $5.1 million. A source that reports different numbers cannot support the claim, so the 'unsupported' verdict is correct.
  stats: {"gatherer": {"input_tokens": 16327, "output_tokens": 2570, "cache_read_tokens": 3328, "llm_calls": 5, "tool_calls": 2, "tool_errors": 0, "duration_ms": 19907}, "agent": {"input_tokens": 6664, "output_tokens": 2154, "cache_read_tokens": 1024, "llm_calls": 3, "tool_calls": 0, "tool_errors": 0, "duration_ms": 10058}, "reviewer": {"input_tokens": 5449, "output_tokens": 959, "cache_read_tokens": 768, "llm_calls": 3, "tool_calls": 0, "tool_errors": 0, "duration_ms": 16189}}
  expected=unsupported -> OK

[3/3] duplicate: In Q3, Northwind Rail revenue rose 12% to $4.2 million
  verdict=duplicate confidence=0.95 mode=duplicate-memory
  quote [northwind-release.md @238:307] "Northwind Rail revenue rose 12% to $4.2 million in the third quarter."
  figures matched=['12%', '$4.2 million'] mismatched=[]
  freshness: Newest source date 2026-12-11 is 27.0h old (window 36h).
  duplicate: risk=high similarity=0.875
  reviewer agree=True: Deterministic reviewer: all cited quotes verified at their offsets and verdict/figure logic is consistent.
  note: Duplicate detected from cross-session memory; no model call made.
  expected=duplicate -> OK

========================================================================
Packet written: True (/home/hatch/workspace/cortensor-evidence-desk/.evidence-desk-demo/packet-supported.md)
# EvidenceDesk submission packet
Demo PASSED
```
