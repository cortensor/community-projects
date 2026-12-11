# Ollama provider check fails when a thinking model thinks for more than 128 tokens

> Before filing: reproduce once with an official thinking model (for example `qwen3`); so far only
> the third-party model below was used.

**Environment:** openminion 0.1.25 (PyPI), Python 3.12, Linux, Ollama local, model
`hf.co/HauhauCS/Qwen3.5-9B-Uncensored-HauhauCS-Aggressive:Q4_K_M` (capabilities: completion,
tools, thinking).

## Summary

`openminion setup --provider ollama --model <thinking model> --check-provider` reports
`provider.connection_smoke: ollama response did not include text or tool calls` although the
model works. The connection check sends `max_output_tokens=128` (`cli/commands/doctor.py`,
`_run_provider_connection_check`), which the Ollama adapter maps to `options.num_predict`
(`modules/llm/providers/ollama/adapter.py:280`) without `think: false`. A thinking model spends
all 128 tokens in `message.thinking` and returns empty `content` with `done_reason: "length"`.

## Reproduce

```bash
openminion setup --no-chat --provider ollama --model <thinking-model> --check-provider
```

Same request made directly against Ollama:

| request | `content` | `done_reason` |
|---|---|---|
| `num_predict: 128` | `''` (445 chars of thinking) | `length` |
| `num_predict: 1024` | `ok` | `stop` |
| `num_predict: 128, think: false` | `ok` | `stop` |

The remediation text also prints a literal `{model}` placeholder (`modules/llm/providers/ollama/adapter.py:333-334`: the second string line is not an f-string):
`ensure the model is pulled: 'ollama pull {model}'`.

## Fix idea

For the connection check, send `think: false` to Ollama (or raise the budget when the model
reports the `thinking` capability), treat `done_reason: "length"` with non-empty `thinking` as
"reachable, answer truncated" rather than a failure, and format `{model}` in the remediation.

Related: #898 (default timeout too small for local CPU models).
