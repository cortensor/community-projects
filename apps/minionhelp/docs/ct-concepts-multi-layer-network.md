# Multi-Layer Network

Source: https://docs-v2.cortensor.network/concepts/multi-layer-network/
Fetched: 2026-12-04

Multi-Layer Network
¶
Last updated: 2026-07-27
Cortensor uses a multi-layer strategy across Ethereum, shared L2 environments, and a dedicated COR-gas appchain direction. The goal is to keep security, application onboarding, orchestration, inexpensive execution, and AI-specific coordination in the layer best suited to each job.
Ethereum L1
Anchor layer
Frames settlement, staking, identity, and security anchoring while high-volume inference activity stays off the base layer.
Shared L2s
Onboarding and launch path
Base and Arbitrum-oriented environments support developer onboarding, shared infrastructure, and Mainnet Lite (Mainnet-0) progression.
Cortensor L3
AI-specific appchain path
Testnet-1A exercises COR-gas appchain behavior, L3 explorer support, and network-specific coordination patterns.
flowchart LR
  L1["Ethereum L1<br/>security / staking anchor"]
  Base["Base L2<br/>developer onboarding"]
  Arbitrum["Arbitrum L2<br/>orchestration"]
  Testnet0["Testnet-0<br/>Arbitrum Sepolia"]
  MainnetLite["Mainnet Lite<br/>(Mainnet-0)<br/>Arbitrum mainnet"]
  Dev["Developer and operator testing"]
  Testnet1["Testnet-1A<br/>COR-gas L3"]
  MainnetFull["Mainnet Full<br/>(Mainnet-1)<br/>COR L3 appchain"]

  L1 --> Base
  L1 --> Arbitrum
  Base --> Dev
  Arbitrum --> Testnet0 --> MainnetLite
  Dev --> Testnet1 --> MainnetFull
  MainnetLite --> MainnetFull
Network Terms
¶
Term
Meaning
Ethereum L1
Security, settlement, staking, and identity anchoring direction.
Base L2
Developer onboarding and application-layer ecosystem direction.
Arbitrum L2
Shared L2 orchestration and Mainnet Lite direction.
Testnet-0
Arbitrum Sepolia path for fast iteration.
Testnet-1A
COR-gas L3 rollup path.
Mainnet Lite (Mainnet-0)
Production-oriented Arbitrum mainnet launch path.
Mainnet Full (Mainnet-1)
Production-oriented COR L3 appchain path.
Network Strategy
¶
The network path is framed as a progressive migration, not a single-chain switch:
Phase
Role in the strategy
L1 anchoring
Keeps security, settlement, staking, and identity concerns separate from high-volume inference execution.
Base developer ecosystem
Gives builders a familiar app and wallet ecosystem for developer onboarding, agents, and user-facing applications.
Shared L2 testing
Fast iteration, easier wallet/RPC access, and lower friction for early node and app testing.
COR-gas L3 testing
Exercises Cortensor-specific gas, sequencing, explorer, and deployment patterns.
Mainnet Lite (Mainnet-0)
Production-oriented path on a shared L2 while the dedicated appchain matures.
Mainnet Full (Mainnet-1)
Production-oriented Cortensor appchain path for lower-level control over AI inference data, economics, and coordination.
This model separates user-facing APIs from deployment mechanics. Web2 developers can use the
Portal/API gateway
or
router endpoints
without needing every chain detail; operators and Web3 developers need the full chain/RPC/contract matrix.
Public Test Environments and Launch Stages
¶
Environment
Network
Layer or role
Useful links
Testnet-0
Arbitrum Sepolia testnet
Arbitrum Sepolia-oriented testnet path.
Dashboard
,
Explorer
,
RPC
Testnet-1A
Cortensor COR-gas L3 testnet
COR-gas L3 testnet path.
Dashboard
,
Explorer
,
RPC
Mainnet Lite (Mainnet-0)
Arbitrum One, chain
42161
Arbitrum mainnet path for production-oriented inference, validation, COR bridging, and operator telemetry.
Dashboard
,
Explorer
,
RPC
Mainnet Full (Mainnet-1)
Cortensor COR L3, chain
4485770
COR L3 appchain path for COR-native payments, high-volume agent workloads, metadata rollup, and appchain-level coordination.
Dashboard
,
Explorer
,
RPC
Use Testnet-0 for shared-L2 testing and Testnet-1A when the workflow needs the Cortensor L3 environment, COR-native payment behavior, L3 explorer links, or the current Testnet-1A router pools. Use Mainnet Lite for the Arbitrum mainnet path and Mainnet Full for the COR L3 appchain path.
Which Environment Should I Use?
¶
Reader
Prefer
Why
Hosted API user
Hosted gateway environment issued through Portal
The gateway hides router pool, session, contract, and chain details behind customer API keys and model aliases.
Direct router integrator
The router URL and environment assigned for the integration
Direct router routes depend on enabled
/api/v1
,
/api/v2
, and
/api/v3
families, auth policy, and session IDs.
Miner or router operator
The deployment named in the operator env file
cortensord
roles must use matching RPC, contract addresses, wallet funding, and registration state.
Web3 developer
Testnet-0 or Testnet-1A based on the target contract deployment
Contract reads and writes are only meaningful when the ABI, address table, RPC, and explorer all belong to the same network.
Dashboard reader
The dashboard for the environment being inspected
Testnet-0, Testnet-1A, Mainnet Lite, and Mainnet Full have different RPCs, explorers, sessions, model capacity, and contract state.
Deployment Matrix
¶
Field
Why it matters
Chain ID
Needed for wallets, SDKs, and scripts.
RPC URL
Needed for nodes, dashboards, and contract clients.
Explorer URL
Needed for transaction verification and user support.
Bridge URL
Needed for onboarding funds or gas.
Contract addresses
Needed for routers, nodes, and
Web3 SDK
examples.
Last verified date
Prevents stale network instructions from being reused.
Operator Impact
¶
Area
What changes by network
Node registration
Contract address, gas token, and chain RPC.
Router session mapping
Session IDs, queue modules, default model pools, and retry policies.
Dashboard views
Network selector, explorer links, admin/write-action targets in the
dashboard
.
Portal/gateway
Managed router pool URLs, model aliases, billing/metering environment.
Documentation examples
Every Web3 example must name the network it targets.
Network Labels
¶
Setup guides pair each network label with chain, RPC, explorer, bridge, contract, and last-updated information. Public examples should name the target environment explicitly instead of mixing Testnet-0, Testnet-1A, Mainnet Lite, and Mainnet Full values in the same command block.
Related
¶
Architecture at a Glance
Contracts and Modules
Router API and Inference Flow
Infra and Ops
2026 Network Launch
