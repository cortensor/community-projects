# Issue draft

**Title:** llm: Gemma 4 `<thought>` blocks reach `AgentRunResult.text` on the Gemini OpenAI-compatible endpoint

## Summary

Gemma 4 (`gemma-4-31b-it`) served by Google AI Studio's OpenAI-compatible endpoint returns its reasoning inline in `message.content`:

```json
{"content": "<thought>The user wants me to say \"ok\".\nRespond with \"ok\".</thought>ok",
 "extra_content": {"google": {"thought": true}}}
```

`_sanitize_visible_assistant_text()` strips inline reasoning with `_VISIBLE_THINK_BLOCK_RE`, which only matches `<think>…</think>`. The `<thought>` block is therefore kept, and the whole reasoning text becomes `AgentRunResult.text`.

## Environment

- `openminion==0.1.26` from PyPI. I rechecked on `dev` at `8744a8a0`: `message_payloads.py:37` still matches only `think`.
- Provider preset `gemini`, model `gemma-4-31b-it`, base URL `https://generativelanguage.googleapis.com/v1beta/openai`
- macOS 15, Python 3.11

## Steps to reproduce

```python
from openminion import Agent

with Agent(config_path="<gemini preset, model gemma-4-31b-it>") as agent:
    print(agent.run("Think it through, then reply with exactly RSN-42.").text)
```

## Expected

`RSN-42`, with the reasoning kept out of the visible text. This is already how `<think>` blocks from MiniMax are handled (`test_openai_official_minimax_hides_think_blocks_from_visible_output`).

## Actual

`openminion: <thought>The user wants me to reply with a specific token…</thought>RSN-42`

Gauntlet saw the leak in 8 of 36 probes on Gemma 4, including `execution.basic_turn`, `models.exact_instruction`, `sessions.continuity` and `delegation.subagent`. Our `models.reasoning_hidden` probe isolates it.

## Impact

Every Gemma 4 user on the Gemini preset gets the model's private reasoning in the answer. That breaks exact-output callers, and it shows the user text the model never meant as the reply. Gemma 4 is a Cortensor bonus track, so more builders will run into this.

## Proposed fix (bounded)

Extend `_VISIBLE_THINK_BLOCK_RE` to match `<think>` or `<thought>`, with a closing tag that must match the opening one. Read the block body through a named group, so `_extract_inline_think_blocks()` still records the reasoning as a thinking block. Add one provider test with the recorded Gemma response shape.

I have this ready on a branch from `dev`:
- 2 files changed
- the new test fails without the change
- `tests/llm` passes: 745 passed, plus 1 failure that is already present on clean `dev` (`test_pbpgh_05_bounded_extension_proof`)

I can open the PR against `dev` if this scope works for you. Honoring `extra_content.google.thought` would be a wider change, so I've left it out.

Found with Gauntlet (Cortensor Hackathon #5): https://github.com/codeswithroh/openminion-gauntlet

---

# PR draft

**Title:** fix(llm): hide Gemma 4 `<thought>` blocks from visible output

Fixes #<issue>.

Gemma 4 on Google AI Studio's OpenAI-compatible endpoint returns its reasoning inline as `<thought>…</thought>`. `_VISIBLE_THINK_BLOCK_RE` only matched `<think>`, so the reasoning reached `AgentRunResult.text`.

- `src/openminion/modules/llm/providers/message_payloads.py`: the pattern now matches `think` or `thought`, and the closing tag must match the opening one. The body is read through a named group, so it is still kept as a thinking block.
- `tests/llm/test_providers_http.py`: `test_gemini_openai_compat_hides_gemma_thought_blocks_from_visible_output`, using the recorded Gemma response shape.

Validation:
- The new test fails without the change: `'<thought>…</thought>ok' != 'ok'`.
- `pytest tests/llm` gives 745 passed and 1 failure, `test_pbpgh_05_bounded_extension_proof`. That test also fails on clean `dev`.
