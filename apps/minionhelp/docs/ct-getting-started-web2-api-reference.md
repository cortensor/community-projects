# Web2 API Reference

Source: https://docs-v2.cortensor.network/getting-started/web2-api-reference/
Fetched: 2026-12-04

Web2 API Reference
¶
Last updated: 2026-07-13
Cortensor supports HTTP integration through two paths: the hosted Portal API Gateway and direct router nodes. Use the hosted gateway when you want customer API keys, model aliases, usage records, and a managed router pool behind the API. Use direct router APIs when you operate a router or have been issued a router endpoint for a specific deployment.
Hosted API
/v1/* gateway routes
Use Portal-issued keys, model aliases, usage records, and a managed router pool.
Direct router
/api/v1/*, /api/v2/*, /api/v3/*
Call a router node or reverse proxy directly with router auth, trial policy, or x402 where enabled.
Agent routes
delegate / validate / factcheck
Use policy-aware routes when a caller needs execution, result checking, or evidence-oriented verdicts.
Private payloads
URNs + keys
Use v2/v3 and payload-key routes when prompts or results need off-chain or encrypted handling.
Hosted Gateway vs Direct Router
¶
flowchart LR
  App["Application"]
  Gateway["Portal API Gateway"]
  Keys["API keys + usage"]
  Pool["Managed router pool"]
  Router["Router endpoint"]
  Sessions["Cortensor sessions"]
  Network["Miners + validators"]

  App --> Gateway --> Keys --> Pool --> Sessions
  App --> Router --> Sessions
  Sessions --> Network
Path
Base URL
Primary route
Auth
Hosted gateway
api.cortensor.app
or the active hosted gateway URL.
POST /v1/chat/completions
,
POST /v1/messages
,
POST /v1/completions
Customer API key issued by Portal. The gateway maps model aliases to a managed router pool and selected router node.
Direct router
Router node URL or router reverse-proxy URL.
/api/v1/*
,
/api/v2/*
,
/api/v3/*
Router bearer key, trial policy, or x402 where enabled. The caller reaches router route families directly.
Hosted Completion
¶
curl
-X
POST
"
$CORTENSOR_GATEWAY_URL
/v1/completions"
\
-H
"Authorization: Bearer
$CORTENSOR_API_KEY
"
\
-H
"Content-Type: application/json"
\
-d
'{
"model": "default",
"prompt": "Explain decentralized AI inference in one paragraph.",
"max_tokens": 160,
"temperature": 0.7,
"top_p": 1,
"stream": false
}'
The hosted gateway accepts a completion request, validates the customer API key, resolves the model alias to a router pool and session, forwards the request to
/api/v3/completions
, and returns a gateway envelope.
{
"request_id"
:
"req_01HX9CORTENSOR"
,
"status"
:
"ok"
,
"model"
:
"default"
,
"router_pool"
:
"default"
,
"data"
:
{},
"error"
:
null
}
Error responses use the same envelope shape with
status: "failed"
and
error.code
,
error.message
, and optional
error.details
.
Hosted Gateway Endpoints
¶
Method
Endpoint
Purpose
GET
/health
Gateway health, configured model aliases, router pool labels, capacity mode, and timeout configuration.
GET
/v1/models
OpenAI-compatible model list built from configured router pool aliases.
POST
/v1/chat/completions
OpenAI-compatible chat completion route; supports SSE streaming.
POST
/v1/messages
Anthropic-compatible messages route; supports SSE streaming.
POST
/v1/completions
Cortensor gateway compatibility envelope for completion requests.
GET
/public/stats/summary
Public aggregate stats for dashboard or public display surfaces.
Portal Management Endpoints
¶
These endpoints are used by the Portal product surface and require the configured Portal management access policy.
Method
Endpoint
Purpose
POST
/portal/api-keys
Create a Portal API key through local or Unkey-backed issuer mode.
GET
/portal/api-keys
List Portal API key metadata for a user.
PATCH
/portal/api-keys/{key_id}
Rename or update Portal API key metadata.
DELETE
/portal/api-keys/{key_id}
Revoke a Portal API key.
POST
/portal/users
Sync Portal user metadata into the gateway storage layer.
GET
/portal/usage-summary
Return paginated usage summary for a Portal user.
GET
/portal/router-capacity
Inspect router session capacity state.
POST
/portal/router-capacity/reset
Clear router capacity tracking for one or more sessions.
Direct Router API
¶
Direct Router Route Families
¶
Family
Method
Routes
Liveness and metadata
GET
/api/v1/ping
,
/api/v1/about
,
/api/v1/info
,
/api/v1/status
Miner visibility
GET
/api/v1/miners
Completions
POST
/api/v1/completions
,
/api/v1/completions/{session_id}
,
/api/v2/completions
,
/api/v2/completions/{session_id}
,
/api/v3/completions
,
/api/v3/completions/{session_id}
Delegate
POST
/api/v1/delegate
,
/api/v2/delegate
,
/api/v3/delegate
Validate
POST
/api/v1/validate
,
/api/v2/validate
,
/api/v3/validate
Factcheck
POST
/api/v1/factcheck
,
/api/v1/fact-check
Trial completions
POST
/api/v1/trial/completions
,
/api/v1/trial/completions/{session_id}
Trial delegate
POST
/api/v1/trial/delegate
,
/api/v2/trial/delegate
Trial validate
POST
/api/v1/trial/validate
,
/api/v2/trial/validate
Trial factcheck
POST
/api/v1/trial/factcheck
,
/api/v1/trial/fact-check
x402 ping
GET
/api/v1/x402/ping
x402 completions
POST
/api/v1/x402/completions
,
/api/v1/x402/completions/{session_id}
x402 delegate
POST
/api/v1/x402/delegate
,
/api/v2/x402/delegate
x402 validate
POST
/api/v1/x402/validate
,
/api/v2/x402/validate
x402 factcheck
POST
/api/v1/x402/factcheck
,
/api/v1/x402/fact-check
A2A discovery
GET
/.well-known/agent.json
,
/api/v1/a2a/agent.json
,
/api/v1/a2a/discovery
Privacy keys
POST
/api/v1/auth/payload_enc_key/session
,
/api/v1/auth/payload_enc_key/task
Off-chain result
POST
/api/v3/offchain/result
Task inspection
GET
/api/v1/tasks/{session_id}
,
/api/v1/tasks/{session_id}/{task_id}
Session inspection
GET
/api/v1/sessions
,
/api/v1/sessions/{session_id}
Session creation
POST
/api/v1/create
Payment helper
POST
/api/v1/payment/create
Direct Router Health
¶
curl
-i
"
$ROUTER_URL
/api/v1/ping"
curl
-i
"
$ROUTER_URL
/api/v1/about"
curl
-i
"
$ROUTER_URL
/api/v1/info"
-H
"Authorization: Bearer
$ROUTER_API_KEY
"
curl
-i
"
$ROUTER_URL
/api/v1/status"
-H
"Authorization: Bearer
$ROUTER_API_KEY
"
curl
-i
"
$ROUTER_URL
/api/v1/miners"
-H
"Authorization: Bearer
$ROUTER_API_KEY
"
ping
and
about
are designed for liveness and discovery.
info
,
status
,
miners
, and work-submission routes require the router bearer key unless a deployment deliberately exposes a separate trial or payment-gated path.
Direct Completion
¶
Use v3 for the current off-chain completion path. Provide
session_id
in the URL or request body unless the router has a configured default.
curl
-X
POST
"
$ROUTER_URL
/api/v3/completions/
$SESSION_ID
"
\
-H
"Authorization: Bearer
$ROUTER_API_KEY
"
\
-H
"Content-Type: application/json"
\
-d
'{
"prompt": "What is Cortensor?",
"max_tokens": 160,
"temperature": 0.7,
"timeout": 180,
"precommit_timeout": 120,
"stream": false
}'
v1 sends the prompt directly through the router. v2 stores the prompt off-chain and submits a URN. v3 stores the prompt with the current v3 off-chain format and disables streaming when encrypted payload handling is active.
Delegate v2
¶
Delegate v2 is the structured delegation route. It requires a session and accepts either
task_request_input
or the newer
objective
plus
input
shape.
curl
-X
POST
"
$ROUTER_URL
/api/v2/delegate"
\
-H
"Authorization: Bearer
$ROUTER_API_KEY
"
\
-H
"Content-Type: application/json"
\
-d
'{
"session_id": 68,
"objective": "Summarize the technical purpose of Cortensor routers.",
"input": {
"kind": "text",
"payload": "Routers accept API requests, resolve sessions, and submit tasks to the network."
},
"policy": {
"tier": "balanced",
"redundancy": 1,
"timeout": 300,
"precommit_timeout": 240
},
"model_policy": {
"max_tokens": 180,
"temperature": 0.4
}
}'
Use
fetch_web: true
or
input.kind: "url"
only when the router is configured for web fetch support.
Delegate v3
¶
Delegate v3 selects a predefined v2 session pool by replica tier. The router currently accepts
replicas
directly or
consensus.replicas
; valid values are
1
,
3
, and
5
.
curl
-X
POST
"
$ROUTER_URL
/api/v3/delegate"
\
-H
"Authorization: Bearer
$ROUTER_API_KEY
"
\
-H
"Content-Type: application/json"
\
-d
'{
"request_id": "delegate-demo-1",
"objective": "Write a short technical summary of decentralized inference.",
"input": {"kind": "text", "payload": "Cortensor routes inference work across miner nodes."},
"consensus": {"replicas": 3},
"policy": {"tier": "balanced"}
}'
If the requested replica tier has no configured router session mapping, the route returns
missing_v3_session_pool
.
Validate v2
¶
Validate v2 checks a claim or candidate output under an explicit policy.
curl
-X
POST
"
$ROUTER_URL
/api/v2/validate"
\
-H
"Authorization: Bearer
$ROUTER_API_KEY
"
\
-H
"Content-Type: application/json"
\
-d
'{
"session_id": 68,
"claim": {
"type": "technical_summary",
"description": "Validate whether the output describes router behavior accurately.",
"output": "Routers coordinate API requests, sessions, and task submission."
},
"policy": {
"tier": "safe",
"redundancy": 3,
"rules": ["accuracy", "clarity", "no unsupported claims"],
"timeout_ms": 180000,
"precommit_timeout_ms": 120000
}
}'
The response includes
verdict
,
confidence
,
reasons
,
advice
,
evidence
, and per-run data when redundancy is greater than one.
Validate v3
¶
Validate v3 runs validate v2 through a predefined session mapping and aggregates the verdict.
curl
-X
POST
"
$ROUTER_URL
/api/v3/validate"
\
-H
"Authorization: Bearer
$ROUTER_API_KEY
"
\
-H
"Content-Type: application/json"
\
-d
'{
"request_id": "validate-demo-1",
"claim": {
"type": "api_result",
"description": "Check whether the result follows the requested policy.",
"output": "Candidate output to validate."
},
"consensus": {"replicas": 3},
"policy": {"tier": "safe"}
}'
Valid verdicts include
VALID
,
INVALID
,
RETRY
, and
NEEDS_SPEC
.
Factcheck
¶
Factcheck verifies claims with standard or realtime evidence modes. Provide a session directly, or configure the router with
FACTCHECK_<MODE>_SESSION_ID
or
FACTCHECK_SESSION_ID
.
curl
-X
POST
"
$ROUTER_URL
/api/v1/factcheck"
\
-H
"Authorization: Bearer
$ROUTER_API_KEY
"
\
-H
"Content-Type: application/json"
\
-d
'{
"session_id": 68,
"mode": "standard",
"claim": {
"type": "network_roles",
"statement": "Cortensor supports router, miner, oracle, and validator roles."
},
"policy": {
"tier": "safe",
"redundancy": 3,
"task_redundancy": 1,
"timeout_ms": 120000,
"precommit_timeout": 90
}
}'
Use
mode: "realtime"
only when realtime evidence support and provider keys are configured on the router.
Trial and x402
¶
Trial routes are intended for limited evaluation and depend on router quota settings. x402 routes return
402 Payment Required
until the request includes a valid payment proof.
Route family
Trial
x402
Completion
/api/v1/trial/completions
,
/api/v1/trial/completions/{session_id}
/api/v1/x402/completions
,
/api/v1/x402/completions/{session_id}
Delegate
/api/v1/trial/delegate
,
/api/v2/trial/delegate
/api/v1/x402/delegate
,
/api/v2/x402/delegate
Validate
/api/v1/trial/validate
,
/api/v2/trial/validate
/api/v1/x402/validate
,
/api/v2/x402/validate
Factcheck
/api/v1/trial/factcheck
,
/api/v1/trial/fact-check
/api/v1/x402/factcheck
,
/api/v1/x402/fact-check
Privacy and Off-Chain Payloads
¶
Off-chain payload routes use URNs instead of placing full prompt or result bytes directly into the contract flow.
urn:blob:v1:s3:akamai:{bucket}:{file_name}
urn:blob:v2:s3:akamai:{bucket}:{file_name}
urn:blob:v3:s3:akamai:{backend_index}:{bucket}:{file_name}
Payload encryption keys are issued through signed requests:
curl
-X
POST
"
$ROUTER_URL
/api/v1/auth/payload_enc_key/session"
\
-H
"Content-Type: application/json"
\
-d
@-
<<JSON
{
"address": "$WALLET_ADDRESS",
"session_id": 68,
"signature": "$PAYLOAD_KEY_SIGNATURE"
}
JSON
For task-level keys, sign the message
sessionId:taskId
and call
/api/v1/auth/payload_enc_key/task
.
Timeouts and Streaming
¶
Decentralized inference can take longer than a single hosted model call. Client integrations set both
timeout
and
precommit_timeout
, keep
timeout
greater than
precommit_timeout
, and treat retries carefully so duplicate paid work is not submitted.
Streaming is supported by some v1 flows, but v2/v3 private or encrypted flows can force
stream: false
.
Error Handling
¶
Error class
Likely cause
Unauthorized
Missing or invalid router bearer key.
Missing session
No session ID in the URL/body and no configured default.
Empty v3 pool
consensus.replicas
requested a v3 pool that the router has not configured.
Timeout
Miner, validator, gateway, or reverse-proxy timeout.
Payment required
x402 route needs a valid payment proof.
Private payload denied
The signing address is not authorized for the session or task scope.
Related
¶
Getting Started
Router API and Inference Flow
Router Node
Portal and API Gateway
Private Inference
