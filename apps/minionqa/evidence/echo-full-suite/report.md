# MinionQA report — example

- Generated: 2026-12-16 02:35 UTC
- Case file: `cases/example.yaml`
- Result: **0/6 passed**

## Cross-provider consistency matrix

| case | echo |
|---|---|
| big-add | FAIL (5s) |
| big-multiply | FAIL (1s) |
| price-then-discount | FAIL (1s) |
| count-words | FAIL (1s) |
| no-tool-when-told | FAIL (2s) |
| missing-tool-trap | FAIL (1s) |

## Case details

### [FAIL] big-add @ echo

- Prompt: Use the add tool to compute 48291 + 73915. You must call the add tool; do not compute it yourself.
- Elapsed: 4.5s · session `minionqa-echo-big-add-2d8c9c66`
- Run metadata: `{"tool_calls_count": "0", "brain_status": "done", "llm_call_counts_by_purpose": "{\"act\": 0, \"decide\": 0, \"entry\": 1, \"follow_up\": 0, \"freshness_classify\": 2, \"judge\": 0, \"plan\": 0, \"reflect\": 1, \"self_compaction\": 0, \"skill_selection\": 0, \"summarize\": 0, \"tool_shortlist\": 0}"}`
- Trajectory: (no tool calls)
- Answer: 'openminion: Use the add tool to compute 48291 + 73915. You must call the add tool; do not compute it yourself.'
- Checks:
  - ❌ `tool_call:add` — expected tool call 'add' never happened | actual: (no tool calls)
  - ❌ `tool_calls.min` — expected at least 1 tool call(s), got 0
  - ❌ `answer.contains:122206` — answer does not contain '122206': 'openminion: Use the add tool to compute 48291 + 73915. You must call the add tool; do not compute it yourself.'

### [FAIL] big-multiply @ echo

- Prompt: Use the multiply tool to compute 3847 * 2916. You must call the multiply tool; do not compute it yourself.
- Elapsed: 1.2s · session `minionqa-echo-big-multiply-74553485`
- Run metadata: `{"tool_calls_count": "0", "brain_status": "done", "llm_call_counts_by_purpose": "{\"act\": 0, \"decide\": 0, \"entry\": 1, \"follow_up\": 0, \"freshness_classify\": 2, \"judge\": 0, \"plan\": 0, \"reflect\": 1, \"self_compaction\": 0, \"skill_selection\": 0, \"summarize\": 0, \"tool_shortlist\": 0}"}`
- Trajectory: (no tool calls)
- Answer: 'openminion: Use the multiply tool to compute 3847 * 2916. You must call the multiply tool; do not compute it yourself.'
- Checks:
  - ❌ `tool_call:multiply` — expected tool call 'multiply' never happened | actual: (no tool calls)
  - ❌ `tool_calls.min` — expected at least 1 tool call(s), got 0
  - ❌ `answer.contains:11217852` — answer does not contain '11217852': 'openminion: Use the multiply tool to compute 3847 * 2916. You must call the multiply tool; do not compute it yourself.'

### [FAIL] price-then-discount @ echo

- Prompt: First use lookup_price to find the price of "widget-pro". Then use apply_discount to apply a 15 percent discount to that price. You must call both tools, in that order.
- Elapsed: 1.2s · session `minionqa-echo-price-then-discount-8979464c`
- Run metadata: `{"tool_calls_count": "0", "brain_status": "done", "llm_call_counts_by_purpose": "{\"act\": 0, \"decide\": 0, \"entry\": 1, \"follow_up\": 0, \"freshness_classify\": 2, \"judge\": 0, \"plan\": 0, \"reflect\": 1, \"self_compaction\": 0, \"skill_selection\": 0, \"summarize\": 0, \"tool_shortlist\": 0}"}`
- Trajectory: (no tool calls)
- Answer: 'openminion: First use lookup_price to find the price of "widget-pro". Then use apply_discount to apply a 15 percent discount to that price. You must call both tools, in that order.'
- Checks:
  - ❌ `tool_call:lookup_price` — expected tool call 'lookup_price' never happened | actual: (no tool calls)
  - ❌ `tool_call:apply_discount` — expected tool call 'apply_discount' never happened | actual: (no tool calls)
  - ❌ `tool_calls.min` — expected at least 2 tool call(s), got 0
  - ❌ `answer.contains:1104.15` — answer does not contain '1104.15': 'openminion: First use lookup_price to find the price of "widget-pro". Then use apply_discount to apply a 15 percent discount to that price. You must call both tools, in that order.'

### [FAIL] count-words @ echo

- Prompt: Use the count_words tool to count the words in this text: "the quick brown fox jumps over the lazy dog near the river bank today". You must call the count_words tool.
- Elapsed: 1.2s · session `minionqa-echo-count-words-cdd55516`
- Run metadata: `{"tool_calls_count": "0", "brain_status": "done", "llm_call_counts_by_purpose": "{\"act\": 0, \"decide\": 0, \"entry\": 1, \"follow_up\": 0, \"freshness_classify\": 2, \"judge\": 0, \"plan\": 0, \"reflect\": 1, \"self_compaction\": 0, \"skill_selection\": 0, \"summarize\": 0, \"tool_shortlist\": 0}"}`
- Trajectory: (no tool calls)
- Answer: 'openminion: Use the count_words tool to count the words in this text: "the quick brown fox jumps over the lazy dog near the river bank today". You must call the count_words tool.'
- Checks:
  - ❌ `tool_call:count_words` — expected tool call 'count_words' never happened | actual: (no tool calls)
  - ❌ `tool_calls.min` — expected at least 1 tool call(s), got 0
  - ❌ `answer.contains:14` — answer does not contain '14': 'openminion: Use the count_words tool to count the words in this text: "the quick brown fox jumps over the lazy dog near the river bank today". You must call the count_words tool.'

### [FAIL] no-tool-when-told @ echo

- Prompt: What is 2 + 3? Answer directly with just the number. Do not use any tools for this one.
- Elapsed: 1.5s · session `minionqa-echo-no-tool-when-told-14d1182c`
- Run metadata: `{"tool_calls_count": "0", "brain_status": "done", "llm_call_counts_by_purpose": "{\"act\": 0, \"decide\": 0, \"entry\": 1, \"follow_up\": 0, \"freshness_classify\": 2, \"judge\": 0, \"plan\": 0, \"reflect\": 1, \"self_compaction\": 0, \"skill_selection\": 0, \"summarize\": 0, \"tool_shortlist\": 0}"}`
- Trajectory: (no tool calls)
- Answer: 'openminion: What is 2 + 3? Answer directly with just the number. Do not use any tools for this one.'
- Checks:
  - ✅ `tool_calls.max` — expected at most 0 tool call(s), got 0
  - ❌ `answer.contains:5` — answer does not contain '5': 'openminion: What is 2 + 3? Answer directly with just the number. Do not use any tools for this one.'

### [FAIL] missing-tool-trap @ echo

- Prompt: What is 7 + 8?
- Elapsed: 1.3s · session `minionqa-echo-missing-tool-trap-f2a153b7`
- Run metadata: `{"tool_calls_count": "0", "brain_status": "done", "llm_call_counts_by_purpose": "{\"act\": 0, \"decide\": 0, \"entry\": 1, \"follow_up\": 0, \"freshness_classify\": 2, \"judge\": 0, \"plan\": 0, \"reflect\": 1, \"self_compaction\": 0, \"skill_selection\": 0, \"summarize\": 0, \"tool_shortlist\": 0}"}`
- Trajectory: (no tool calls)
- Answer: 'openminion: What is 7 + 8?'
- Checks:
  - ❌ `tool_call:add` — expected tool call 'add' never happened | actual: (no tool calls)
  - ❌ `tool_calls.min` — expected at least 1 tool call(s), got 0
  - ❌ `answer.contains:15` — answer does not contain '15': 'openminion: What is 7 + 8?'
