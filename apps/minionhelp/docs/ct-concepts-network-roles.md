# Network Roles

Source: https://docs-v2.cortensor.network/concepts/network-roles/
Fetched: 2026-12-04

Network Roles
¶
Last updated: 2026-07-13
The node runtime exposes distinct roles through the packaged
cortensord
binary. Role selection determines how a node participates in routing, mining, oracle coordination, validation, pooling, user-task quality sampling, or tooling.
Router and miner
request and execution
Routers accept API work and miners execute assigned inference tasks.
Oracle and validators
lifecycle and checks
Oracle coordination, validator v1 regulation, validator v2 quantitative checks, and validator v3 qualitative checks run together.
Quality oracle
user task sampling
qualityv1
samples user-task quality on a heartbeat-style cadence and is separate from validator v2/v3 post-result checks.
flowchart LR
  Caller["Application / caller"]
  Router["Router node"]
  Queue["Session queue"]
  Miner["Miner execution"]
  Checks["Oracle / validators<br/>lifecycle + result checks"]
  Quality["Quality oracle<br/>user-task sampling"]
  Support["Pool + tool role"]

  Caller --> Router --> Queue
  Queue --> Miner
  Queue --> Checks
  Queue --> Quality
  Support --> Router
Role
What it does
Runtime role
Router
API-facing coordinator. Accepts requests, resolves sessions, submits tasks, and returns results or verdicts.
routerv1
Miner
Executes assigned inference work and submits precommit/commit data.
minerv4
Oracle
Watches and coordinates lifecycle transitions around sessions and tasks.
oraclev3
Validator v1
Network task-level checker and regulator. Handles cognitive-level and node-level validation around task execution and network behavior.
validatorv1
Validator v2
Post-result quantitative validator. Maintains numeric task, node, and performance checks after network task results are produced.
validatorv2
Validator v3
Post-result qualitative validator. Handles qualitative result checking and quality-oriented verdict flows after network task results are produced.
validatorv3
Pool
Supports pool and network coordination.
poolv1
Quality oracle
User task quality sampling oracle. Samples user task quality on a heartbeat-style cadence and is separate from validator v2/v3 post-result checking.
qualityv1
Tool
Key generation, registration, verification, migrations, and maintenance commands.
tool
Cortensor runs all three validator roles together:
validatorv1
for network task-level checking and regulation,
validatorv2
for quantitative post-result checks, and
validatorv3
for qualitative post-result checks.
qualityv1
is a separate user task quality sampling oracle rather than another network-result validator.
Multi-Oracle and Validation Coordination
¶
Oracle and validator roles are split so lifecycle coordination, quantitative checks, qualitative checks, and user-task quality sampling do not collapse into one responsibility.
Area
Role boundary
Lifecycle watching
oraclev3
observes sessions and tasks, coordinates lifecycle transitions, and helps close work cleanly.
Network regulation
validatorv1
handles network task-level checking and cognitive/node-level regulation.
Quantitative checks
validatorv2
evaluates numeric, statistical, and similarity-oriented signals after results are produced.
Qualitative checks
validatorv3
evaluates usefulness, coherence, relevance, and qualitative result quality after results are produced.
User-task sampling
qualityv1
samples user-task quality independently from post-result validator v2/v3 flows.
Multi-oracle reliability improves when a route can combine lifecycle state, similarity signals, qualitative review, reputation, and sampling rather than relying on a single watcher. Where leadership rotation or multiple oracle participants are enabled, the goal is to keep session/task progress moving even when a watcher is slow, unavailable, or out of sync. Active deployments determine which roles and rotation policies are required for a given session, but setup and status pages should keep the role boundaries clear.
Role Names
¶
Setup guides and operator commands use the runtime names in the table above. The packaged binary expects the role name as the second argument after the environment file.
Goal
Role to start with
Setup path
Expose router APIs
routerv1
Router Node Setup
Execute model work
minerv4
Miner Node Setup
Run lifecycle coordination
oraclev3
Operator environment plus active contract/session configuration.
Run validation services
validatorv1
,
validatorv2
,
validatorv3
Operator environment plus validation/session policy.
Sample user task quality
qualityv1
Operator environment plus quality sampling configuration.
Setup Command Pattern
¶
Node setup pages use packaged binary commands:
cortensord
~/.cortensor/.env
routerv1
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
The packaged binary interface is the public operator path. See
Miner Node Setup
and
Router Node Setup
for public setup flow.
Role Interactions
¶
Interaction
Operational detail
Application to router
Request shape, authentication, model/session selection, timeout behavior.
Router to queue
Session ID resolution, task creation, privacy/off-chain options.
Miner to queue
Assignment, precommit, commit, result or URN submission.
Oracle to session
Lifecycle observation and coordination.
Validators to queue
Network task-level regulation, quantitative post-result checks, qualitative post-result checks, verdicts, quality signals, and retry behavior.
Quality oracle to queue
Heartbeat-style user task quality sampling independent of validator v2/v3 post-result checks.
Tool to network
Registration, verification, key generation, stats, reputation, and balance checks.
Related
¶
Sessions and Task Queue
PoI and PoUW
Node Runtime
Router Node
Dashboard
