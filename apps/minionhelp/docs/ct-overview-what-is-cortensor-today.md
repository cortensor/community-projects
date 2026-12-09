# What Is Cortensor Today

Source: https://docs-v2.cortensor.network/overview/what-is-cortensor-today/
Fetched: 2026-12-04

What Is Cortensor Today
¶
Last updated: 2026-08-08
Cortensor today is best read as a stack, not a single app. Protocol contracts coordinate network state,
cortensord
roles execute and validate work, router APIs expose sessions to applications, and product surfaces package those capabilities for developers, operators, and agent builders.
Protocol
Contracts and sessions
Contracts coordinate identity, node pools, sessions, task queues, payments, privacy, stats, and validation state.
Runtime
Routers and nodes
The packaged `cortensord` binary runs router, miner, oracle, validator, pool, quality, and tool roles.
Products
Gateway, dashboard, agents
Portal, API gateway, dashboard, Corgent, Bardiel, PyClaw, and agent apps package the network for users.
flowchart LR
  Contracts["Contracts<br/>Eliza modules"]
  Runtime["Node runtime<br/>router / miner / oracle / validator"]
  Router["Router APIs<br/>completion / delegate / validate / factcheck"]
  Products["Products<br/>Portal / Dashboard / Corgent / Bardiel"]
  Ecosystem["Ecosystem<br/>agents / apps / operators / partners"]

  Contracts --> Runtime --> Router --> Products --> Ecosystem
  Router --> Ecosystem
Stack Summary
¶
Layer
What it does
Plain-language role
Contracts
Coordinate identity, runtime configuration, node pools, sessions, queues, payments, privacy, stats, validation, and cognitive flows.
Protocol coordination.
Node runtime
Runs router, miner, oracle, validator, pool, quality, and tool roles through the packaged
cortensord
binary.
Decentralized execution.
Router API
Exposes completions, delegate, validate, factcheck, x402, trial, A2A, MCP, privacy, and off-chain result routes.
Developer and agent entrypoint.
Portal
Hosted app and gateway for API keys, usage, billing surface, model aliases, and managed completions.
Hosted developer product.
Dashboard
Operator dashboard for sessions, nodes, stats, heatmaps, model capacity, admin, and private/dedicated session workflows.
Operator visibility.
Corgent
Agentic trust and execution surface built around delegate, validate, and factcheck primitives.
Agent infrastructure surface.
Bardiel
Virtual-built service agent and trust oracle that calls Cortensor through router-backed workflows.
Delegation, validation, factcheck, and arbitration-style workflows.
PyClaw
Local-first agent runtime that can use Cortensor router surfaces.
Agent runtime and client integration path.
Reader Paths
¶
Reader
Start with
Then read
Developer evaluating API access
Getting Started
Web2 API Reference
,
Portal and API Gateway
Router or node operator
Miner Node Setup
Router Node Setup
,
Infra and Ops
Product reader
Products
Portal, Corgent/Bardiel, PyClaw, Dashboard pages
Ecosystem or community reader
Use Cases
Roadmap
,
Long-Term Vision
Protocol engineer
Contracts and Modules
Sessions and Task Queue
,
Private Inference
Boundaries
¶
Live-service claims belong on pages with active deployment details, such as
Portal and API Gateway
,
Router Node
, or
Infra and Ops
.
Bardiel staking and core Cortensor protocol staking are separate topics; start with
Bardiel References
,
Tokenomics
, and
Staking
.
Historical roadmap dates are project history, not current setup instructions; use
Launch Timeline
and
Launch Readiness Matrix
to separate history from launch state.
Corgent, Bardiel, PyClaw, Portal, and Router Node serve different audiences; the
Products
section keeps their status separate.
Readiness Checklist
¶
Item
Why it matters
Environment records
Keep endpoint, chain ID, explorer, contract, router, and session examples tied to the same deployment.
Canonical contract deployments
Required for Web3 setup tables, ABI references, and explorer links.
Portal and gateway production environment
Required for hosted API, billing, and key-management instructions.
Corgent/Bardiel availability
Keeps agent-product claims aligned with what users can access.
Tokenomics and legal approval
Keeps market-sensitive or policy content out of product docs until reviewed.
Related
¶
Abstract and Vision
Architecture at a Glance
Getting Started
Products
Roadmap
