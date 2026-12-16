# Providers

OpenMinion separates agent behavior from model-provider configuration. The
same agent and tool setup can run against hosted APIs, local models, or a
test provider by changing the configured provider.

## Guided setup

Run guided setup and choose the model backend you plan to demo:

```bash
openminion setup --no-chat
openminion doctor --check-turn
```

Run `openminion setup --list-providers` for the exact list in your installed
version. The 0.1.25 release includes these first-screen presets:

| Provider | Setup ID | Recommended model |
| --- | --- | --- |
| OpenAI | `openai` | `gpt-4.1-mini` |
| Anthropic | `anthropic` | `claude-sonnet-5` |
| OpenRouter | `openrouter` | `openai/gpt-4.1-mini` |
| Ollama | `ollama` | `llama3.1` |
| MiniMax | `minimax` | `MiniMax-M3.1-Flash` |

More providers live under **More providers or a custom endpoint**, including
Kimi / Moonshot AI, Z.ai, Z.ai Coding, and DeepSeek. You can also point
`custom-openai-compatible` at any compatible endpoint with an explicit base
URL and model.

## Credentials

Keep provider credentials in environment variables, not in source files.
The default key names are `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`,
`OPENROUTER_API_KEY`, `MINIMAX_API_KEY`, `MOONSHOT_API_KEY`, `ZAI_API_KEY`,
and `DEEPSEEK_API_KEY`. Ollama needs no key; it talks to a local server at
`http://127.0.0.1:11434` and the selected model must exist in Ollama.

## Free and local options

- **Ollama** is the local-first path: no account, no key. Install Ollama,
  pull a model such as `llama3.1`, and use the `ollama` preset. It needs a
  machine with enough RAM for the model you pick.
- **OpenRouter** offers free open-weight models (model IDs ending in `:free`).
  They need an OpenRouter account and `OPENROUTER_API_KEY`, but no payment.
- **Z.ai** offers a free model, `glm-4.7-flash`, with function calling and
  structured output. The `zai` preset's own default is the paid `glm-5.2`,
  so pass the free model explicitly.

## Credential-free wiring check

The echo provider verifies configuration, storage, and the local runtime
without calling a model:

```bash
openminion config init --provider echo --force
openminion run "hello"
```

Echo cannot prove model-selected tool use, so switch to a tool-capable model
before running the complete example.
