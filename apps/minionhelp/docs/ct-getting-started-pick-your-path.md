# Pick Your Path

Source: https://docs-v2.cortensor.network/getting-started/pick-your-path/
Fetched: 2026-12-04

Pick Your Path
¶
Last updated: 2026-07-13
Choose the path that matches how you want to use Cortensor. Each path has a different trust boundary and different setup work.
Use the hosted API
fastest app path
Start here if you want a Portal-issued key, model aliases, and managed router pools.
Run a router
direct API surface
Choose this when you operate route policy, sessions, public endpoints, and access controls.
Run a miner
network compute
Use this path to contribute model execution through `cortensord` and registered node roles.
Build agents
Corgent / Bardiel / PyClaw
Use router primitives for delegate, validate, factcheck, MCP, A2A, and agent workflows.
Decision Table
¶
If you want to...
Use this path
You mainly need
Add Cortensor to an app with a managed API key
Portal API customer
Gateway URL, API key, model alias, and timeout/retry handling.
Expose your own Cortensor API surface
Self-hosted router operator
Router env, session IDs, public hostname, auth policy, and reverse proxy.
Contribute compute to the network
Miner or node operator
cortensord
, node key, gas, registration, verification, and model runtime.
Build agent, Corgent, Bardiel, or PyClaw flows
Agent or product builder
Endpoint, auth, primitive choice, and validation policy.
Integrate with contracts directly
Web3 developer
RPC, chain ID, ABI set, address table, and signer policy.
Portal API Customer
¶
Use this path when you want hosted inference without running a router.
flowchart LR
  App["Your app"] --> Gateway["Cortensor API Gateway"]
  Keys["API key check"]
  Model["Model alias mapping"]
  Usage["Usage / billing records"]

  Gateway --> Keys --> Model --> RouterPool["Managed router pool"]
  Gateway --> Usage
  RouterPool --> Network["Cortensor network"]
You need:
Portal account or issued API key.
gateway base URL, commonly exposed as
CORTENSOR_GATEWAY_URL
.
model alias, such as a public alias mapped by the gateway.
request timeout appropriate for decentralized inference.
response handling for gateway envelopes and streaming where enabled.
Start with
Web2 API Reference
, then use
Portal and API Gateway
when you need product and gateway boundaries.
Self-Hosted Router Operator
¶
Use this path if you operate a router and expose API surfaces directly.
Start command:
cortensord
~/.cortensor/.env
routerv1
You need:
public REST hostname or reverse-proxy hostname.
router REST bind IP and port.
miner-facing WebSocket host and port.
node wallet registered for the router role.
default sessions for completion/delegate/validate/factcheck where enabled.
auth policy for bearer keys, trial routes, x402, MCP, and A2A.
off-chain storage and privacy policy if v2/v3 private payload flows are enabled.
smoke tests for health, one completion route, and every route family you expose.
Start with
Router Node Setup
, then use
Router API and Inference Flow
to confirm how hosted gateway, managed router pools, and direct router endpoints differ.
Miner or Node Operator
¶
Use this path if you contribute compute or run network roles.
Common role starts:
cortensord
~/.cortensor/.env
minerv4
cortensord
~/.cortensor/.env
oraclev3
cortensord
~/.cortensor/.env
validatorv1
cortensord
~/.cortensor/.env
validatorv2
cortensord
~/.cortensor/.env
validatorv3
You need:
role-specific node wallet.
funded gas on the target network.
registration approval where the deployment requires it.
model/runtime capability for miner nodes.
monitoring for logs, restarts, and task activity.
active deployment values for RPC, chain ID, contract addresses, and role authorization.
Start with
Miner Node Setup
, then use
Node Runtime
for the role map.
Agent or Product Builder
¶
Use this path if you are building around Corgent, Bardiel, PyClaw, or another agent product.
You need:
router endpoint or hosted gateway endpoint.
API key or route-specific auth mode.
target primitive: completion, delegate, validate, factcheck, MCP, or A2A.
quality/validation policy for the agent workflow.
timeout/retry behavior that avoids accidentally submitting duplicate paid work.
Start with
Products
, then use
Corgent API Surface
,
Bardiel References
, and
Web2 API Reference
.
Web3 Developer
¶
Use this path if you interact with protocol contracts directly.
You need:
RPC URL and chain ID.
contract address table.
ABIs for the modules you call.
signer for write operations.
session and queue lifecycle knowledge.
read-before-write checks for chain ID, ABI compatibility, gas estimate, and transaction receipt.
Start with
Web3 SDK Reference
,
Contracts and Modules
, and
Sessions and Task Queue
.
Related
¶
Getting Started
Web2 API Reference
Router Node Setup
Miner Node Setup
Products
