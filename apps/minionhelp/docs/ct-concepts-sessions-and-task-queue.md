# Sessions and Task Queue

Source: https://docs-v2.cortensor.network/concepts/sessions-and-task-queue/
Fetched: 2026-12-04

Sessions and Task Queue
¶
Last updated: 2026-07-13
Sessions group work, payment, routing policy, privacy policy, and model/session constraints. The task queue tracks the lifecycle of individual jobs assigned to miners. Router v2/v3 routes extend the task lifecycle with off-chain payloads and validation-oriented flows.
Select
Router or product selects a session based on route, model, mode, privacy, and payment policy.
Create
The request becomes a task with queue state, assignment policy, and optional off-chain payload references.
Execute
Miners accept work, run the configured runtime, and commit output or URN data.
Validate
Oracle and validator roles compare lifecycle state, results, policy, and quality expectations.
Close
The caller receives a result, consensus output, reference, verdict, or retry path.
sequenceDiagram
  participant Caller as App or agent
  participant Router as Router
  participant Queue as Session queue
  participant Miner as Miner
  participant Validator as Oracle / validator

  Caller->>Router: request with route, model, policy
  Router->>Queue: select session and create task
  Queue->>Miner: assign work
  Miner-->>Queue: acknowledge and precommit hash
  Miner-->>Queue: commit result or URN
  Validator->>Queue: check lifecycle and result
  Queue-->>Router: close task with state
  Router-->>Caller: result, URN, or verdict
Task Lifecycle
¶
A client, product, or router selects a session.
A task is created in the session queue.
Miners are assigned or acknowledge the task.
Miners precommit a hash or result reference.
Miners commit the result or off-chain URN.
Oracle/validator flows validate and close the task.
Router or product returns the result, consensus output, or verdict.
Session Responsibilities
¶
Responsibility
Public meaning
Access and payment
A session defines who can use the route, how work is paid for, and which payment/rate-limit rules apply.
Model and capacity
A session is associated with model choice, mode, and node capacity.
Queue ownership
Tasks enter a queue where miner assignment, precommit, commit, and validation are tracked.
Privacy policy
Private sessions can restrict miners and use encrypted/off-chain payloads.
Result retrieval
Results may return inline, by reference, or as a validation verdict depending on route and policy.
On-chain vs off-chain
¶
Data
Typical location
Notes
Session metadata
Contract state
Fields vary by deployment and module version.
Task state
Session queue contracts
Includes status, miner assignment, and result references.
Prompt payload
Plain string or off-chain URN
v2/v3 completion routes can store prompts off-chain.
Result payload
Plain result or off-chain URN
Private/encrypted flows avoid plaintext result storage.
Large/encrypted blobs
Off-chain storage
On-chain records store references and hashes, not full payloads.
Route relationship
¶
/api/v3/completions
stores prompt payloads off-chain before submitting to the queue.
/api/v3/delegate
fans out work across predefined session pools.
/api/v3/validate
aggregates validation verdicts across predefined session pools.
/api/v3/offchain/result
lets assigned miners write signed off-chain results.
See the
Web2 API Reference
for the full route matrix.
Precommit and Commit
¶
A miner can acknowledge work, commit to a result hash or reference, then reveal or submit the final result. This helps the network separate assignment, execution, and result validation instead of treating inference as a single opaque HTTP call.
Stage
Why it exists
Assignment
Gives the miner a concrete task and policy.
Acknowledgement
Shows the miner has seen and accepted the task.
Precommit
Commits to an output or output reference before final reveal.
Commit
Publishes the result, encrypted blob, or off-chain URN.
Validation
Lets oracle/validator logic compare output, policy, and quality expectations.
Related
¶
Network Roles
Private Inference
Router API and Inference Flow
Contracts and Modules
Router Node
