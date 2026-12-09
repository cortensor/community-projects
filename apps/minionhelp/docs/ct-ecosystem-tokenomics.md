# Tokenomics

Source: https://docs-v2.cortensor.network/ecosystem/tokenomics/
Fetched: 2026-12-04

Tokenomics
¶
Last updated: 2026-07-13
Tokenomics defines the
$COR
economic model: token utility, governance, supply, allocation, incentive reserves, liquidity reserves, and long-term network demand. Staking is covered separately in
Staking
.
Utility and governance
$COR role
$COR is used around network access, incentives, staking-related programs, and governance surfaces where enabled.
Fixed supply
1B tokens
The token supply table keeps Ethereum, Base, and Arbitrum token addresses linked to their explorers.
Participation-weighted
75%
Community distribution and network incentives make up the largest share of allocation.
Staking split
separate page
APR schedules, staking pools, and refill operations live on the dedicated staking page.
Purpose of
$COR
¶
$COR
is positioned as both a utility and governance token for Cortensor.
Function
Meaning
Utility
Used for AI inference services, network activity, staking-related access, and participant rewards.
Governance
Gives token holders a governance surface for protocol and ecosystem decisions.
Incentives
Rewards miners, validators, users, builders, and ecosystem contributors according to active programs.
Reputation and access
Can be tied to node participation, higher-value work, developer quotas, and network capacity.
Token Supply and Addresses
¶
Field
Value
Total supply
1,000,000,000
$COR
Ethereum token
0x8e0EeF788350f40255D86DFE8D91ec0AD3a4547F
Base bridged token
0xe30C0801a516F0C67EbC0c4B45FfA7dCBd72ea9a
Arbitrum bridged token
0x1ca54aec8205e6f11b48bba222e7bb02b4e253c3
Operator Token Context
¶
Main holder liquidity remains centered on Ethereum and Base. The Arbitrum bridged
$COR
token is the operational reference for node operators, Arbitrum-side workflows, and Arbitrum Orbit L3 preparation rather than the primary holder-liquidity venue. Keep each address paired with its active network, bridge, RPC, explorer, and contract matrix before using it in operator runbooks or transaction checks.
Network context
Token reference
Operational use
Ethereum
0x8e0EeF788350f40255D86DFE8D91ec0AD3a4547F
Primary
$COR
holder reference and main L1 liquidity/security context.
Base
0xe30C0801a516F0C67EbC0c4B45FfA7dCBd72ea9a
Base bridged token reference for supported Base-side integrations and active holder-side bridged liquidity.
Arbitrum
0x1ca54aec8205e6f11b48bba222e7bb02b4e253c3
Arbitrum bridged token reference used mainly for node-operator flows, Arbitrum operations, and Arbitrum Orbit L3 preparation.
Allocation
¶
1B
$COR
40%
Community Distribution
35%
Network Incentives
15%
Liquidity Reserve
5%
Strategic Reserve
5%
Contributors
The allocation is weighted toward participation and network activity: community distribution and network incentives together represent 75% of supply. Liquidity, strategic reserve, and contributor allocations support market access, long-term partnerships, and contributor alignment.
Community Distribution
40%
Broad market and community distribution for participation.
Network Incentives
35%
Mining rewards, user rewards, staking rewards, ecosystem incentives, grants, and participation programs.
Liquidity Reserve
15%
Liquidity across DEX/CEX venues, bridge liquidity, Ethereum, Base, Arbitrum, and future integrations.
Strategic Reserve
5%
Partnerships, advisors, strategic opportunities, and long-term growth.
Contributors
5%
Contributor retention and long-term alignment through lockup or vesting structures.
Allocation
Percentage
Purpose
Community Distribution
40%
Broad market/community distribution and participation.
Network Incentives
35%
Mining rewards, user rewards, staking rewards, ecosystem incentives, grants, and participation programs.
Liquidity Reserve
15%
Liquidity across DEX/CEX venues, bridge liquidity, and supported networks such as Ethereum, Base, Arbitrum, and future integrations.
Strategic Reserve
5%
Partnerships, advisors, strategic opportunities, and long-term growth.
Contributors
5%
Contributor retention and long-term alignment through lockup/vesting structures.
Incentive Allocation
¶
The 35% network incentive allocation is organized around staking, mining, task validation, and other ecosystem incentives. First-year staking scenarios may depend on participation levels, with subsequent-year scenarios shaped by ongoing APR support.
Incentive area
Role in the incentive model
Staking rewards
Funded from the network incentive allocation; early APR assumptions are scenario-based and subject to change.
Mining rewards
Reserved for miners and network contributors that provide useful inference work.
Task validation
Incentives can support validation and other quality-control work.
Sustainability
Fees, APR adjustments, incentive redistribution, and community governance are listed as balancing mechanisms.
Staking Reward Scenarios
¶
The incentive pool includes staking-reward planning scenarios. These numbers describe how much of the incentive allocation could be used by staking rewards under different participation levels.
Scenario
First-year staking reward estimate
Later-year 10% APR estimate
Remaining pool direction
50% staked
About 82.5M
$COR
About 20M
$COR
per year
About 267.5M
$COR
remains for mining, validation, grants, users, and ecosystem incentives before later staking support.
80% staked
About 132M
$COR
About 32M
$COR
per year
About 218M
$COR
remains for mining, validation, grants, users, and ecosystem incentives before later staking support.
These are scenario examples, not payout guarantees. Active APR, eligibility, lockups, pool balances, and reward timing belong on the
Staking
page and in current staking product announcements.
Safe Wallets and Reserves
¶
Safe wallets manage reserve and incentive allocations.
Wallet category
Public purpose
Address or link
Network Incentive Safe
Holds incentives for staking, mining, and user participation.
0xe98593ee19ced577af253238409cf63165f2228d
Staking Incentive Safe
Holds staking-related incentives.
0xb82AEcF82c29b637FBEad1d7871d53175FB25Ccc
Liquidity Reserve Safe
Manages liquidity reserve tokens.
0x67116CDBF3B51Dac3d36B7a51d3682b7382C12d4
Strategic Reserve Safe
Holds strategic reserve tokens.
0xad3077455876001c07053960f5344f2b989e0ff9
Contributor Vesting Safe
Holds contributor allocation under vesting/lockup policy.
0x3990d5af18f35df48cbe4ef6d09bafefef60f911
LP lock
Locks LP tokens for liquidity support.
Team Finance LP lock
Utility Demand Model
¶
flowchart LR
  Demand["Apps, users,<br/>developers"]
  Payments["Usage, quotas,<br/>payments"]
  Locking["Locks, burns,<br/>staking"]
  Supply["Miner operators"]
  Capacity["Network capacity"]
  Sustainability["Network sustainability"]

  Demand --> Payments --> Locking
  Supply --> Capacity --> Sustainability
  Locking --> Capacity
  Locking --> Sustainability
Cortensor's demand-and-scarcity model is based on developers staking for usage quotas, miners staking for capacity, and usage-related fees being burned or locked where those mechanics are active. Activation timing follows the active network and product rollout.
Utility-driven demand is the intended economic loop: useful applications create route usage, route usage requires capacity, capacity gives operators a reason to run reliable nodes, and staking or lock mechanics can align higher-value access with long-term participation.
Liquidity Support
¶
Liquidity support helps make
$COR
accessible across market venues while preserving an on-chain trail for major operations. Historical liquidity additions paired
$COR
with ETH for the
$COR/ETH
market and supported early market formation, lower-slippage access, and bridge/liquidity planning.
Liquidity metric
Value
$COR
added across recorded liquidity additions
16,506,781
$COR
ETH paired in recorded additions
52.65 ETH
Total ETH involved in recorded liquidity operations
105.31 ETH, including removed or unpaired liquidity operations.
Deployer wallet
Explorer
0x21A5fF8CFa120cde3F916FBF3847b10Ebe8b030b
Etherscan
0x993F37BF44a204f7e5485BDDD502Cc6BD6DC30E6
Etherscan
Liquidity records should be read together with token-risk disclosures, bridge context, reserve wallets, and active market conditions. Liquidity support does not guarantee price, depth, future listings, or uninterrupted market access.
Important Notes
¶
$COR
is used for ecosystem utility, network incentives, staking-related programs, and participation mechanics.
Tokenomics does not describe Portal billing or x402 route pricing unless a payment path explicitly uses
$COR
.
Staking pool instructions live in
Staking
.
Read token, staking, liquidity, APR, burn, and buyback topics together with the legal and risk disclosures in
Legal & Safety
.
Related
¶
Staking
Ecosystem Economics Overview
Web2 API Reference
Partnerships
Terms of Use
