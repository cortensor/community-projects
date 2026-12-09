# Use Cases

Source: https://docs-v2.cortensor.network/ecosystem/use-cases/
Fetched: 2026-12-04

Use Cases
¶
Last updated: 2026-07-13
Cortensor supports AI workloads that need scalable execution, flexible model access, and stronger trust signals than a single unverified model call. The same network can serve Web2 applications through hosted or direct APIs, and agent/Web3 systems through validation, delegation, factcheck, x402, MCP, A2A, Corgent, and Bardiel.
Application inference
Web2 / hosted API
Chatbots, copilots, content generation, classification, extraction, and document analysis can use Cortensor through the Portal API Gateway or direct router completions.
Verification workflows
validate / factcheck
Applications and agents can check claims, outputs, tool results, or proposed actions before treating them as trusted.
Private and large payloads
off-chain URNs
Private inference and larger inputs can use encrypted payload references, allowed-miner policy, and off-chain result handling where configured.
Agent services
Corgent / Bardiel / x402
Agent-facing products can package delegation, validation, arbitration, payment, and discovery into reusable service surfaces.
Use-Case Map
¶
flowchart LR
  Apps["Web2 apps"]
  Agents["Agents / protocols"]
  Portal["Portal / API gateway"]
  Corgent["Corgent / Bardiel"]
  Router["Router node"]
  Network["Cortensor sessions"]
  Trust["Validation<br/>PoI / PoUW / factcheck"]
  Result["Result / verdict"]

  Apps --> Portal --> Router
  Agents --> Corgent --> Router
  Router --> Network --> Trust --> Result
Web2 and Traditional Applications
¶
Use case
What Cortensor provides
Best surface
Chatbots and assistants
Real-time or queued assistant flows for customer support, ticket triage, internal knowledge helpers, community bots, developer helpers, and operator copilots.
Portal API Gateway
for hosted API keys, or direct
POST /api/v1/completions
,
POST /api/v2/completions
, and
POST /api/v3/completions
on router deployments.
Content generation
Summarization, templated writing, emails, articles, reports, documentation helpers, game/dialogue text, and workflow text generation.
Hosted gateway for product teams; direct router completions for operator-controlled deployments.
NLP and document analysis
Classification, sentiment analysis, entity extraction, document/contract analysis, log parsing, clustering, incident summaries, and review workflows.
Router completions plus model/session selection from the
Model Catalog
.
Enterprise copilots
Private knowledge assistants, SRE/ops support, workflow automation, review-and-approve loops, and internal agent helpers.
Hosted gateway when account/key management matters; self-hosted router when the operator needs direct network and privacy control.
Prediction and analytics
Forecasting, anomaly detection, risk analysis, recommendation, product analytics, finance workflows, marketing analysis, and supply-chain style planning.
Custom router/session workflows with explicit model, timeout, and validation policy.
Synthetic data
Dataset generation, privacy-preserving variants, edge-case simulation, training data expansion, and data augmentation.
Custom workflows today; marketplace and fine-tuning directions belong to the long-term roadmap.
These use cases do not all require the same latency profile. A chat surface may need fast streaming when the route supports it, while document analysis, synthetic data, batch classification, or validation can often use longer timeouts and stronger redundancy.
Web3, Agents, and Onchain Workflows
¶
Use case
What Cortensor provides
Best surface
Agent delegation
Agents can send bounded work to Cortensor under policy, model, timeout, and redundancy settings.
Corgent
,
Bardiel
, or router
POST /api/v1/delegate
,
POST /api/v2/delegate
, and
POST /api/v3/delegate
.
Agent validation
Agents can check a claim, result, tool output, proposed action, or handoff before proceeding.
Corgent, Bardiel, or router
POST /api/v1/validate
,
POST /api/v2/validate
, and
POST /api/v3/validate
.
Factcheck
Applications can validate factual claims with standard or realtime evidence where configured.
Router
POST /api/v1/factcheck
and product wrappers.
Arbitration-style workflows
Disputed outputs can escalate to stronger validation, replay, evidence handling, and policy-specific verdicts.
Corgent and Bardiel product policies where enabled.
ERC-8004-style services
Router, Corgent, and Bardiel capabilities can be exposed as discoverable validator, oracle, or service-agent surfaces.
Agent cards, A2A discovery, MCP transport, x402, and registry integrations where deployed.
x402 pay-per-call
Agents and apps can pay for specific route calls without a conventional account flow.
x402 completions, delegate, validate, and factcheck route families where configured.
Governance and DAO checks
Governance agents can summarize proposals, validate cited claims, check voting context, and identify unsupported assertions before action.
Validate/factcheck routes, Corgent policy wrappers, and Bardiel-style trust-oracle flows.
Security and compliance agents
Security workflows can review alerts, contracts, policies, or incident summaries and request validation before escalation.
Validate, factcheck, private inference, and audit-oriented agent workflows.
Service Families
¶
Service family
Examples
Inference
Completion, chat, summarization, classification, extraction, and assistant workflows.
Validation
Output comparison, embedding-distance checks, usefulness scoring, result verdicts, and evidence bundles.
Private inference
Encrypted payloads, off-chain blobs, allowed-miner policy, and dedicated/private session paths.
Agent execution
Delegate, validate, factcheck, MCP, A2A, x402, Corgent, Bardiel, and arbitration-style escalation.
Model ecosystem
Quantized CPU-friendly models, GPU-oriented models, model capacity, and future marketplace/fine-tuning direction.
Developer ecosystem
Apps, bots, SDKs, dashboards, templates, hackathons, monitoring tools, and community integrations.
Availability Matrix
¶
Use case
Best current surface
Status
Hosted completions
Portal API gateway to managed router pools.
Available when the hosted product environment is enabled.
Self-hosted completions
routerv1
REST API.
Available to operators with a configured router and sessions.
Private completions
v2/v3 completions, off-chain payloads, privacy ACL.
Available where privacy and storage configuration are enabled.
Agent validation
POST /api/v2/validate
and
POST /api/v3/validate
.
Available where validation sessions and policy are configured.
Redundant consensus
Delegate/validate v3 replica fanout.
Available through configured session pools.
Fact checking
POST /api/v1/factcheck
.
Available where factcheck sessions and evidence mode are configured.
Synthetic data
Router/session jobs and agent workflows.
Roadmap or custom workflow before product packaging.
AI marketplace
Model/service marketplace direction.
Long-term vision.
Choosing a Path
¶
Reader goal
Best next page
Build a normal API integration
Web2 API Reference
Run your own router
Router Node Setup
Understand validation and trust
PoI and PoUW
and
Corgent API Surface
Evaluate hosted access
Portal and API Gateway
Explore Bardiel and Corgent
Corgent and Bardiel
Plan future ecosystem work
Long-Term Vision
From use case to route
¶
Use case shape
Route or surface to evaluate first
Validation option
Simple hosted chat or completion
Hosted gateway
POST /v1/chat/completions
,
POST /v1/completions
, or
POST /v1/messages
.
Add validate/factcheck only when the output affects a user decision.
Operator-controlled completion
Direct router
POST /api/v1/completions
,
POST /api/v2/completions
, or
POST /api/v3/completions
.
Use v2/v3 and off-chain payloads when prompt/result size or privacy requires it.
Agent tool call
Corgent, Bardiel, or direct
POST /api/v1/delegate
,
POST /api/v2/delegate
, or
POST /api/v3/delegate
.
Use replica fanout or a stronger policy tier for high-impact actions.
Claim or result check
POST /api/v1/factcheck
,
POST /api/v1/validate
,
POST /api/v2/validate
, or
POST /api/v3/validate
.
Return verdict, confidence, reasons, and retry guidance instead of only raw text.
Private or large payload
v2/v3 completion routes with URNs and storage policy.
Pair with allowed-miner policy and explicit retention/deletion handling.
Related
¶
Products
Model Catalog
Hackathon Project Ideas
Corgent API Surface
Router API and Inference Flow
