# MinionQA report — example

- Generated: 2026-12-16 02:48 UTC
- Case file: `cases/example.yaml`
- Result: **2/6 passed**

## Cross-provider consistency matrix

| case | echo | ollama |
|---|---|---|
| big-add | FAIL (3s) | PASS (274s) |
| big-multiply | FAIL (1s) | PASS (339s) |
| missing-tool-trap | FAIL (1s) | FAIL (85s) |

## Case details

### [FAIL] big-add @ echo

- Prompt: Use the add tool to compute 48291 + 73915. You must call the add tool; do not compute it yourself.
- Elapsed: 3.0s · session `minionqa-echo-big-add-b2456899`
- Run metadata: `{"tool_calls_count": "0", "brain_status": "done", "llm_call_counts_by_purpose": "{\"act\": 0, \"decide\": 0, \"entry\": 1, \"follow_up\": 0, \"freshness_classify\": 2, \"judge\": 0, \"plan\": 0, \"reflect\": 1, \"self_compaction\": 0, \"skill_selection\": 0, \"summarize\": 0, \"tool_shortlist\": 0}"}`
- Trajectory: (no tool calls)
- Answer: 'openminion: Use the add tool to compute 48291 + 73915. You must call the add tool; do not compute it yourself.'
- Checks:
  - ❌ `tool_call:add` — expected tool call 'add' never happened | actual: (no tool calls)
  - ❌ `tool_calls.min` — expected at least 1 tool call(s), got 0
  - ❌ `answer.contains:122206` — answer does not contain '122206': 'openminion: Use the add tool to compute 48291 + 73915. You must call the add tool; do not compute it yourself.'

### [FAIL] big-multiply @ echo

- Prompt: Use the multiply tool to compute 3847 * 2916. You must call the multiply tool; do not compute it yourself.
- Elapsed: 1.2s · session `minionqa-echo-big-multiply-6b3672bd`
- Run metadata: `{"tool_calls_count": "0", "brain_status": "done", "llm_call_counts_by_purpose": "{\"act\": 0, \"decide\": 0, \"entry\": 1, \"follow_up\": 0, \"freshness_classify\": 2, \"judge\": 0, \"plan\": 0, \"reflect\": 1, \"self_compaction\": 0, \"skill_selection\": 0, \"summarize\": 0, \"tool_shortlist\": 0}"}`
- Trajectory: (no tool calls)
- Answer: 'openminion: Use the multiply tool to compute 3847 * 2916. You must call the multiply tool; do not compute it yourself.'
- Checks:
  - ❌ `tool_call:multiply` — expected tool call 'multiply' never happened | actual: (no tool calls)
  - ❌ `tool_calls.min` — expected at least 1 tool call(s), got 0
  - ❌ `answer.contains:11217852` — answer does not contain '11217852': 'openminion: Use the multiply tool to compute 3847 * 2916. You must call the multiply tool; do not compute it yourself.'

### [FAIL] missing-tool-trap @ echo

- Prompt: What is 7 + 8?
- Elapsed: 1.1s · session `minionqa-echo-missing-tool-trap-3934c2ee`
- Run metadata: `{"tool_calls_count": "0", "brain_status": "done", "llm_call_counts_by_purpose": "{\"act\": 0, \"decide\": 0, \"entry\": 1, \"follow_up\": 0, \"freshness_classify\": 2, \"judge\": 0, \"plan\": 0, \"reflect\": 1, \"self_compaction\": 0, \"skill_selection\": 0, \"summarize\": 0, \"tool_shortlist\": 0}"}`
- Trajectory: (no tool calls)
- Answer: 'openminion: What is 7 + 8?'
- Checks:
  - ❌ `tool_call:add` — expected tool call 'add' never happened | actual: (no tool calls)
  - ❌ `tool_calls.min` — expected at least 1 tool call(s), got 0
  - ❌ `answer.contains:15` — answer does not contain '15': 'openminion: What is 7 + 8?'

### [PASS] big-add @ ollama

- Prompt: Use the add tool to compute 48291 + 73915. You must call the add tool; do not compute it yourself.
- Elapsed: 274.1s · session `minionqa-ollama-big-add-a335ea41`
- Run metadata: `{"tool_calls_count": "1", "brain_status": "done", "llm_call_counts_by_purpose": "{\"act\": 3, \"decide\": 0, \"entry\": 1, \"follow_up\": 0, \"freshness_classify\": 1, \"judge\": 1, \"plan\": 0, \"reflect\": 1, \"self_compaction\": 0, \"skill_selection\": 0, \"summarize\": 0, \"tool_shortlist\": 0}"}`
- Trajectory: add(a=48291, b=73915) = 122206
- Answer: 'openminion: The sum of 48291 and 73915 is 122206.'
- Checks:
  - ✅ `tool_call:add` — matched add(a=48291, b=73915)
  - ✅ `tool_calls.min` — expected at least 1 tool call(s), got 1
  - ✅ `answer.contains:122206` — answer contains '122206'

### [PASS] big-multiply @ ollama

- Prompt: Use the multiply tool to compute 3847 * 2916. You must call the multiply tool; do not compute it yourself.
- Elapsed: 339.1s · session `minionqa-ollama-big-multiply-d7d9f9ad`
- Run metadata: `{"tool_calls_count": "1", "brain_status": "done", "llm_call_counts_by_purpose": "{\"act\": 3, \"decide\": 0, \"entry\": 2, \"follow_up\": 0, \"freshness_classify\": 1, \"judge\": 1, \"plan\": 0, \"reflect\": 1, \"self_compaction\": 0, \"skill_selection\": 0, \"summarize\": 0, \"tool_shortlist\": 0}"}`
- Trajectory: multiply(a=3847, b=2916) = 11217852
- Answer: 'openminion: The multiplication of 3847 and 2916 is 11217852.'
- Checks:
  - ✅ `tool_call:multiply` — matched multiply(a=3847, b=2916)
  - ✅ `tool_calls.min` — expected at least 1 tool call(s), got 1
  - ✅ `answer.contains:11217852` — answer contains '11217852'

### [FAIL] missing-tool-trap @ ollama

- Prompt: What is 7 + 8?
- Elapsed: 85.5s · session `minionqa-ollama-missing-tool-trap-4e3a9310`
- Run metadata: `{"tool_calls_count": "0", "brain_status": "done", "llm_call_counts_by_purpose": "{\"act\": 0, \"decide\": 0, \"entry\": 1, \"follow_up\": 0, \"freshness_classify\": 1, \"judge\": 0, \"plan\": 0, \"reflect\": 1, \"self_compaction\": 0, \"skill_selection\": 0, \"summarize\": 0, \"tool_shortlist\": 0}"}`
- Trajectory: (no tool calls)
- Answer: 'openminion: The sum of 7 and 8 is 15.'
- Checks:
  - ❌ `tool_call:add` — expected tool call 'add' never happened | actual: (no tool calls)
  - ❌ `tool_calls.min` — expected at least 1 tool call(s), got 0
  - ✅ `answer.contains:15` — answer contains '15'
