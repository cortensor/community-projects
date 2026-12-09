# Cortensor

Source: https://www.openminion.com/docs/examples/providers/cortensor/
Fetched: 2026-12-04

Cortensor
¶
OpenMinion exposes two separate Cortensor setup routes. Choose the one that
matches the endpoint you operate.
Route
Preset
Recommended model
Adapter
Default endpoint
Hosted Portal
cortensor-portal
oss-20b
openai
https://api.cortensor.app/v1
Direct Router
cortensor-router
gpt-oss-20b
cortensor
http://127.0.0.1:8080/api/v2/completions
Portal
¶
export
CORTENSOR_API_KEY
=
'...'
openminion
setup
\
--provider
cortensor-portal
\
--model
oss-20b
\
--no-chat
Portal uses its OpenAI-compatible API route. The setup preset allows a longer
request timeout because model work may take longer than common hosted chat
requests.
Direct Router
¶
export
CORTENSOR_API_KEY
=
'...'
openminion
setup
\
--provider
cortensor-router
\
--model
gpt-oss-20b
\
--no-chat
The direct Router preset uses the Cortensor runtime adapter and completion
transport. The alias
cortensor
resolves to
cortensor-router
; prefer the
full preset name in shared instructions so the route is unambiguous.
Verify the selected route
¶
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
Portal success does not prove a direct Router, and Router success does not
prove Portal credentials. Record which preset, model, and endpoint were tested.
