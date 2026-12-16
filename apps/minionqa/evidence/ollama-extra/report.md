# MinionQA report — example

- Generated: 2026-12-16 03:03 UTC
- Case file: `cases/example.yaml`
- Result: **1/2 passed**

## Cross-provider consistency matrix

| case | ollama |
|---|---|
| price-then-discount | FAIL (501s) |
| count-words | PASS (367s) |

## Case details

### [FAIL] price-then-discount @ ollama

- Prompt: First use lookup_price to find the price of "widget-pro". Then use apply_discount to apply a 15 percent discount to that price. You must call both tools, in that order.
- Elapsed: 500.7s · session `minionqa-ollama-price-then-discount-d522252c`
- Run metadata: `{"tool_calls_count": "2", "brain_status": "done", "llm_call_counts_by_purpose": "{\"act\": 7, \"decide\": 0, \"entry\": 3, \"follow_up\": 0, \"freshness_classify\": 1, \"judge\": 2, \"plan\": 0, \"reflect\": 1, \"self_compaction\": 0, \"skill_selection\": 0, \"summarize\": 0, \"tool_shortlist\": 0}"}`
- Trajectory: lookup_price(item='widget-pro') = 1299 -> apply_discount(price=15.0, percent=15.0) = 12.75 -> lookup_price(item='widget-pro') = 1299 -> apply_discount(price=1299.0, percent=15.0) = 1104.15
- Answer: 'openminion: The price of "widget-pro" is $12.75. Now we will apply a 15 percent discount to that price.'
- Checks:
  - ✅ `tool_call:lookup_price` — matched lookup_price(item='widget-pro')
  - ✅ `tool_call:apply_discount` — matched apply_discount(price=1299.0, percent=15.0)
  - ✅ `tool_calls.min` — expected at least 2 tool call(s), got 4
  - ❌ `answer.contains:1104.15` — answer does not contain '1104.15': 'openminion: The price of "widget-pro" is $12.75. Now we will apply a 15 percent discount to that price.'

### [PASS] count-words @ ollama

- Prompt: Use the count_words tool to count the words in this text: "the quick brown fox jumps over the lazy dog near the river bank today". You must call the count_words tool.
- Elapsed: 367.2s · session `minionqa-ollama-count-words-98305980`
- Run metadata: `{"tool_calls_count": "1", "brain_status": "done", "llm_call_counts_by_purpose": "{\"act\": 3, \"decide\": 0, \"entry\": 2, \"follow_up\": 0, \"freshness_classify\": 1, \"judge\": 1, \"plan\": 0, \"reflect\": 1, \"self_compaction\": 0, \"skill_selection\": 0, \"summarize\": 0, \"tool_shortlist\": 0}"}`
- Trajectory: count_words(text='the quick brown fox jumps over the lazy dog near the river bank today') = 14
- Answer: 'openminion: The text contains 14 words.'
- Checks:
  - ✅ `tool_call:count_words` — matched count_words(text='the quick brown fox jumps over the lazy dog near the river bank today')
  - ✅ `tool_calls.min` — expected at least 1 tool call(s), got 1
  - ✅ `answer.contains:14` — answer contains '14'
