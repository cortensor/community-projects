#!/bin/sh
# Serve a local open-weight model with an OpenAI-compatible API on Apple silicon.
# Thinking is disabled and the default completion budget raised: with mlx-lm's 512-token
# default, Qwen3 reasoning used up the budget and tool-call JSON was cut off mid-string.
MODEL="${1:-mlx-community/Qwen3-14B-4bit}"
exec mlx_lm.server --model "$MODEL" --port 8765 --max-tokens 2048 \
  --chat-template-args '{"enable_thinking":false}'
