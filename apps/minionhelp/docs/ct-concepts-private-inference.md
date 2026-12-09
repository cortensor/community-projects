# Private Inference

Source: https://docs-v2.cortensor.network/concepts/private-inference/
Fetched: 2026-12-04

Private Inference
¶
Last updated: 2026-07-26
Private and encrypted inference combines session privacy policy, encryption, miner allowlists, and off-chain payload storage. The roadmap starts with dedicated sessions and evolves toward contract-backed ACLs, ephemeral/private pooled sessions, SDK-native Web3 flows, and eventually TEE-backed confidential execution.
Policy chooses access
PrivacySettingData
Session privacy state and allowed-miner lists determine who can receive private work.
Keys protect payloads
session / task scope
Encryption metadata includes explicit scope and key version so rotation and task-specific access are possible.
URNs move large data
off-chain blobs
Prompts and results can be stored as encrypted blobs while contracts and queues carry references and hashes.
TEE is the later path
confidential execution
Dedicated and ACL-backed privacy come first; TEE-backed confidential execution is a later network capability.
flowchart LR
  Caller["Application / caller"]
  Router["Router"]
  Policy["Session policy<br/>allowed miners + keys"]
  Storage["Encrypted storage<br/>URN references"]
  Queue["Session queue"]
  MinerA["Allowed miner"]
  MinerB["Unlisted miner"]
  Result["Encrypted result or URN"]

  Caller --> Router
  Router --> Policy --> Queue
  Router --> Storage --> Queue
  Queue --> MinerA --> Result
  Queue -. "blocked by policy" .-> MinerB
How It Works
¶
Area
Behavior
Privacy policy
PrivacySettingData
supports session privacy and allowed-miner state.
Encrypted sessions
Router config and privacy helpers include session-level encryption checks.
Off-chain payloads
URN-based storage is used for large or private inputs/results.
Miner access
Contract-backed allowlists are preferred over environment-only allowlists when active.
Privacy Boundary
¶
Private inference reduces unnecessary exposure of prompts, results, and payload content, but it is not the same thing as complete anonymity.
Boundary
Meaning
Payload privacy
Prompts and results can move as encrypted off-chain blobs instead of plaintext contract data.
Routing metadata
Session ID, task ID, route family, timing, wallet/API identity, and URN metadata can still exist in logs, queues, contracts, or storage systems.
Miner access
Allowed miners can process private work; unlisted miners are blocked by policy where the deployment enforces the allowlist.
Storage risk
Off-chain storage still needs provider, bucket, retention, deletion, and encryption policy.
Blockchain risk
On-chain references, hashes, transactions, and wallet activity can remain public and durable.
User responsibility
Sensitive data should be submitted only when the route, session, storage, and legal context are appropriate for that data.
Roadmap Versions
¶
Version
Meaning
V0
Dedicated private sessions with router-managed allowlists and deterministic key derivation.
V0.5
Contract-backed ACL for dedicated private sessions, moving allowlist state on-chain.
V1
Ephemeral/private pooled session support with assignment-aware keys.
V2
Unified key/policy engine across session types.
V3
SDK-native Web3 private inference with wallet authentication and policy.
V4
TEE-backed private inference using confidential execution environments such as enclave-style key services or TDX-style confidential VMs.
URN Format
¶
urn:blob:{version}:{storage_type}:{provider}:{bucket}:{file_name}
Key and Payload Model
¶
Component
Public explanation
Auth scope
A caller proves control of an address and signs a session or task scope.
Key derivation
Router derives session/task encryption keys from a high-entropy seed and explicit scope.
Key version
Encrypted payload metadata includes a key version so rotation is possible.
Off-chain payload
Encrypted prompts and results are stored as blobs and referenced by URN/hash.
Router visibility
Router routes by metadata such as session ID, task ID, and key version, not plaintext.
Three-Party Encryption Direction
¶
Three-party encryption is the privacy pattern that separates the user, miner, and oracle/router responsibilities. The user controls the sensitive input, the miner receives only the material needed to execute an assigned task, and the oracle/router layer coordinates session policy, assignment, result references, and verification without turning every network participant into a plaintext observer.
Party
Privacy responsibility
User or application
Chooses what to submit, signs the request or session scope, and keeps sensitive context out of public channels where possible.
Router or oracle layer
Enforces session policy, key scope, allowlists, task assignment, URN references, and validation lifecycle.
Miner
Processes assigned private work only when selected by policy and returns encrypted output, hash, or off-chain result reference.
This model complements the version roadmap: dedicated/private sessions and contract-backed ACLs come first, dynamic ephemeral assignment follows, and TEE-backed execution is the later confidential-compute path.
Secure Container Link
¶
Private inference and model-container security are related but separate layers. Private inference controls who can receive and read sensitive work. Model-container security provides runtime evidence for the selected gateway-protected worker path.
Today, Cortensor's secure-container path uses gateway verification and runtime credential rotation. The future confidential-compute direction is to release private task keys only when the selected worker presents acceptable image, model, gateway, and TEE attestation evidence.
See
Model Container Security
for the current gateway verification path and the future secure-container roadmap.
API Notes
¶
Use plural
/api/v2/completions
and
/api/v3/completions
for v2/v3 completion routes.
For encrypted workflows, prefer routes where both input and result can remain off-chain.
Streaming may be disabled when encrypted payloads are involved.
Key issuance, rotation, and storage behavior depends on the deployed environment.
Deployment Details
¶
Detail
Why it matters
Privacy contract
Operators need the active contract address, ABI name, network, and deployment date before using setup examples.
Storage provider
Confirm provider, bucket policy, encryption behavior, retention, and deletion process.
Key issuance
Confirm API surface, authentication, key versioning, rotation, recovery, and audit behavior.
Private sessions
Confirm session IDs, owners, allowed miners, public/private status, and whether ACL enforcement is contract-backed.
Related
¶
Sessions and Task Queue
Model Container Security
Router API and Inference Flow
Web2 API Reference
Contracts and Modules
Privacy Policy
