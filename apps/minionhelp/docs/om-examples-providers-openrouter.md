# OpenRouter

Source: https://www.openminion.com/docs/examples/providers/openrouter/
Fetched: 2026-12-04

OpenRouter
¶
The OpenRouter preset recommends
openai/gpt-4.1-mini
and uses OpenRouter's
OpenAI-compatible endpoint.
export
OPENROUTER_API_KEY
=
'...'
openminion
setup
\
--provider
openrouter
\
--model
openai/gpt-4.1-mini
\
--no-chat
openminion
config
show
openminion
doctor
--check-turn
python
examples/sdk/provider_switching.py
--agent
default
OpenRouter model IDs include the upstream provider prefix. Availability,
routing, pricing, and supported capabilities belong to OpenRouter and the
selected upstream model; they are not guaranteed by successful local setup.
