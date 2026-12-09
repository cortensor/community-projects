# Tool Catalog

Source: https://www.openminion.com/docs/reference/tool-catalog/
Fetched: 2026-12-04

Tool Catalog
¶
This page lists the current canonical model-facing tool IDs in OpenMinion. These are the stable names the model reasons about, even when the runtime swaps concrete backends underneath.
The list below was verified on
2026-12-03
against OpenMinion
0.1.25
.
The release defines
166
canonical tool IDs:
105 are default-visible
and
61 are profile-gated
.
Profile-gated does not mean unfinished. It means the family is activated only
for a workflow that needs it, instead of being placed in every model context.
For the exact inventory in your current environment, use:
openminion
tools
list
openminion
tools
list
--verbose
openminion
tools
exposure
status
openminion
tools
schema
<tool-id>
File tools
¶
Tool ID
Purpose
file.copy
Copy a workspace-contained file or directory with explicit overwrite behavior
file.edit
Apply structured exact-anchor edits to a file
file.find
Find files by name pattern
file.list_dir
List directory contents
file.mkdir
Create a workspace-contained directory
file.read
Read file contents
file.read_range
Read a line-numbered inclusive range from a file
file.search
Search file contents by query or regex, with root-relative globs and explicit truncation state
file.trash
Move a file or directory to the native recoverable trash facility; never substitute permanent deletion
file.write
Write file contents
Code-navigation tools
¶
Tool ID
Purpose
code.grep
Search workspace text with
rg
and structured output
code.patch
Apply a unified-diff patch to a file
code.repo_index
Generate a structured repository index with files, Python symbols, and imports
code.repo_map
Generate a compact repo map and symbol summary
code.symbol_find
Find symbol definitions and line ranges
Tool registry and authoring tools
¶
Tool ID
Purpose
tool.author
Draft an authored tool definition through the runtime tool-authoring service
tool.get
Read stored detail for an authored tool by name
tool.inspect
Inspect an authored tool draft before registration
tool.list
List available model-facing tools, with optional filters
tool.register
Register an authored tool draft into the runtime
Execution tools
¶
Tool ID
Purpose
exec.clear
Clear process buffer
exec.kill
Kill process
exec.list
List processes
exec.paste
Paste to process
exec.poll
Poll process status
exec.run
Run shell command
exec.send_keys
Send keys to process
exec.submit
Submit new process
Web, browser, and environment tools
¶
Tool ID
Purpose
browser
Provider-neutral browser automation
ip.local
Get local interface IP addresses
ip.public
Get the current public IP address
location
Location operations, including IP-based lookup
host.metrics
Read bounded host CPU, memory, disk, load, and process metrics
host.inventory_report
Build a structured host inventory report for the active runtime context
time
Time operations for current time, timezone conversion, and named-place time
weather
Get current weather conditions
web.fetch
Fetch web content
web.search
Search the web
Blockchain tools
¶
The blockchain lifecycle is deliberately split into inspection, preparation,
and submission. Preparing a transaction does not send it, and sending still
depends on the configured provider, signer, policy, and approval context.
Tool ID
Purpose
blockchain.resolve_contract
Verify one researched public RPC, chain identity, deployed contract lineage, and Sourcify ABI for the current session
blockchain.inspect
Inspect bounded chain, account, contract, or transaction state
blockchain.debug
Run bounded contract-call, event, trace, or transaction diagnostics without preparing a write
blockchain.prepare_transaction
Build a transaction request for review without broadcasting it
blockchain.send_transaction
Submit an approved prepared transaction and return lifecycle evidence
Contract resolution proves that the submitted network, endpoint, deployment,
lineage, and ABI are internally consistent. It does not establish that a
deployment is official, choose an endpoint for the model, or make public-mainnet
writes generally production-ready. See
Blockchain Tools
.
Commerce tools
¶
Defined, but not available for production use
OpenMinion
0.1.25
defines these IDs and their tested lifecycle, but the
commerce family is configuration-disabled and no production merchant
provider is registered. They do not appear in a normal runtime catalog.
The commerce IDs are part of the default-visible classification used to count
the complete source catalog. Runtime registration is a separate condition:
until a supported provider is selected and configured, none of these tools is
callable.
Tool ID
Purpose
commerce.inspect
Inspect one product, prepared checkout, local order, shipment, or order-action surface
commerce.prepare_order
Build or refresh a reversible checkout without placing the order
commerce.place_order
Place one reviewed prepared order after a separate one-time approval
commerce.prepare_order_action
Inspect terms for a cancellation, return, or refund without submitting it
commerce.apply_order_action
Submit one reviewed order action after exact approval
Operations tools
¶
The base operations family is exposure-profile gated. These tools observe
declared targets and bounded jobs; they are not unrestricted remote-shell
aliases.
Tool ID
Purpose
ops.target.list
List configured operations targets
ops.target.inspect
Inspect one target and its declared capabilities
ops.host.snapshot
Capture a bounded host-state snapshot
ops.service.inspect
Inspect declared service status and metadata
ops.logs.query
Query bounded logs for a declared target
ops.network.inspect
Inspect bounded network state
ops.process.inspect
Inspect bounded process state on a declared target
ops.network.port_owner
Identify the bounded process owner for a declared network port
ops.command.observe
Run an allowlisted observational command
ops.file.read
Read a bounded file from a declared operations target
ops.command.plan
Build a policy-checked command plan without executing it
ops.command.run
Execute an approved command plan with invocation evidence
ops.job.inspect
Inspect one operations job
ops.job.cancel
Cancel one cancellable operations job
Specialized operations tools
¶
The specialized operations families are also profile-gated. They expose narrow
inspection and planning surfaces for declared cloud, observability, Kubernetes,
infrastructure-as-code, GitOps, and configuration-management targets.
Tool ID
Purpose
cloud.ssm.inventory
Inspect declared AWS Systems Manager inventory
cloud.ssm.command_status
Inspect a declared AWS Systems Manager command status
observability.prometheus.rules
List declared Prometheus rules
observability.prometheus.alerts
Inspect declared Prometheus alerts
observability.prometheus.query
Run an allowlisted Prometheus query
observability.otel.trace
Look up declared OpenTelemetry trace details
k8s.workload.get
Inspect one declared Kubernetes workload
k8s.workload.list
List declared Kubernetes workloads
k8s.events.list
List bounded Kubernetes events
k8s.logs.get
Read bounded Kubernetes logs
k8s.rollout.status
Inspect Kubernetes rollout status
iac.validate
Validate declared infrastructure-as-code input
iac.plan.create
Create a bounded infrastructure-as-code plan
iac.plan.show
Show a bounded infrastructure-as-code plan
iac.provider.facts
Inspect declared provider facts
gitops.app.status
Inspect declared GitOps application status
gitops.app.diff
Inspect declared GitOps application drift
gitops.source.revision
Inspect declared GitOps source revision
gitops.drift.inspect
Inspect declared GitOps drift details
config.ansible.check
Run an allowlisted Ansible check
config.ansible.facts
Inspect declared Ansible facts
config.salt.test
Run an allowlisted Salt test
config.salt.job_status
Inspect declared Salt job status
Security tools
¶
The security family is profile-gated. Host scanners, offline archive scanners,
independent review, and derived reporting use separate profiles. Each tool
returns structured evidence rather than granting an unrestricted shell or
remote-cloud surface.
Tool ID
Purpose
security.scan_code
Scan declared source code with an available static-analysis provider
security.scan_dependencies
Scan declared dependency manifests or lockfiles for known issues
security.scan_artifact
Run bounded local misconfiguration checks against a declared path
security.scan_secrets
Scan declared paths for exposed credentials or secret material
security.publish_report
Publish one revision-bound, redacted candidate audit report from canonical scan evidence
security.review_report
Independently review one published report revision and return attributable findings without changing the target
security.scan_snapshot
Scan an approved source tar inside the configured offline worker
security.scan_image
Scan one approved Docker-save image archive inside the configured offline worker
security.evaluate_aws_snapshot
Evaluate the supported AWS controls from supplied offline snapshot facts without querying AWS
security.export_sarif
Export canonical source-scan evidence as SARIF 2.1.0
security.compare_scans
Compare exact finding IDs from compatible complete scans without inferring resolution
Google Workspace tools
¶
Tool ID
Purpose
gws.auth.export
Export GWS credentials
gws.auth.login
Login to GWS
gws.auth.setup
Setup GWS auth
gws.call
Call Google Workspace API
gws.schema
Get GWS API schema
GitHub tools
¶
Tool ID
Purpose
github.list_prs
List pull requests for a GitHub repository
github.fetch_pr
Fetch pull-request metadata
github.fetch_diff
Fetch pull-request diff text
github.fetch_comments
Fetch pull-request issue and review comments
github.fetch_checks
Fetch CI/check-run status for a head SHA
github.list_workflow_runs
Inspect workflow runs for an allowlisted repository and workflow
github.commit_files
Commit allowlisted files to a GitHub branch
github.open_pr
Open a GitHub pull request from an allowlisted branch
github.update_pr
Update approved pull-request metadata with expected-state checks
github.merge_pr
Merge an approved pull request after preflight and head-state verification
github.dispatch_workflow
Dispatch an explicitly allowlisted workflow, ref, target, and input set
github.create_release
Create a release for an existing exact tag after target verification
github.post_pr_review
Post a bounded GitHub PR review comment
github.post_pr_comment
Post a bounded GitHub PR thread comment
The inspection tools are read-only. Mutating IDs are registered as
WRITE_SAFE
and remain bounded by provider registration, credentials, runtime
policy, expected-state checks, and repository-specific allowlists. Merge,
workflow, and release tools are profile-gated in addition to those controls.
Live write validation remains credential-gated; these are not unrestricted
repository mutation tools.
Memory tools
¶
Tool ID
Purpose
memory.forget
Soft-delete a memory record by explicit record ID
memory.search
Search explicit memory records by typed query and scope
memory.write
Store an explicit structured memory record
Graph tools
¶
These tools compose the configured SophiaGraph document source and PragmaGraph
repository source. Returned nodes retain source and record attribution.
Tool ID
Purpose
graph.query
Search configured graph sources with typed filters and bounded results
graph.neighborhood
Traverse an attributable bounded neighborhood around one exact node
graph.refresh
Refresh an explicitly configured graph source and return its new source revision
Git tools
¶
Tool ID
Purpose
git.add
Stage files in the current repository
git.blame
Show line-level author history
git.branch
Inspect or switch branch context
git.checkout
Check out a branch, commit, or path target
git.commit
Create a commit from staged changes
git.diff
Show working-tree or commit diffs
git.fetch
Fetch explicitly approved refs from the configured remote
git.log
Show commit history
git.push
Push an approved local ref to an allowed remote ref
git.reflog
Inspect recent HEAD and branch movements
git.reset
Reset repository state within the tool policy boundary
git.show
Show commit, tag, or object contents
git.stash
Save or restore working-tree state
git.status
Show repository status
git.tag
Create or inspect an explicitly named tag within repository policy
Plan tools
¶
Tool ID
Purpose
plan.add
Add one or more items to the current session plan
plan.clear
Clear the current session plan
plan.complete
Mark plan items completed
plan.list
Show the current session plan
plan.set
Replace the current session plan with a new ordered list
plan.update
Update plan item titles or statuses
Skill and retrieval tools
¶
Tool ID
Purpose
skill.get
Get one stored skill by ID and optional version hash
skill.ingest
Ingest a skill definition and store it for reuse
skill.ingest_url
Fetch a remote Markdown skill URL, safety-scan it, and store it
skill.inspect
Inspect skill Markdown for safety and risk issues before ingestion
skill.list
List stored skills with optional filters
skill.remove
Remove a stored skill
Task, delegation, and runtime-control tools
¶
Tool ID
Purpose
agent.get
Inspect one registered agent definition
agent.list
List registered agents, with optional status filtering
task.cancel
Cancel a previously scheduled task
task.consolidate_memory
Create a recurring memory-consolidation task backed by cron
task.delete_history
Delete retained attempt history for one scheduled task within lifecycle policy
task.delegate
Delegate an instruction to a configured sub-agent through the runtime A2A seam
task.list
List scheduled tasks visible to the current agent scope
task.pause
Pause a scheduled or running task where the lifecycle owner allows it
task.resume
Resume a paused task or its linked scheduled work
task.run_now
Request an immediate run through the task scheduler
task.schedule
Schedule an agent instruction for later execution
task.scheduler_pause
Pause scheduler dispatch without deleting scheduled tasks
task.scheduler_resume
Resume scheduler dispatch
task.scheduler_status
Inspect scheduler status and continuity facts
task.show
Inspect one scheduled task in detail
task.update
Update supported fields on an existing scheduled task
task.watch
Create a proactive monitoring watch backed by cron
todo.write
Replace the current session todo checklist with an explicit structured list
Runtime backing modules
¶
The model-facing catalog above is not the same thing as the
tools/
directory layout. The runtime also includes concrete modules and provider-specific backends such as:
browser_playwright
browser_pinchtab
github
fetch_scrapling
search_brave
search_tavily
weather_openmeteo
Some of these are directly model-facing. Others sit behind shared families such as
web.search
,
web.fetch
, or
browser
.
A note on availability
¶
Not every tool is always callable, even if it exists in the runtime.
Availability may depend on:
local dependencies
provider credentials
action policy
runtime grants
environment readiness
active exposure profiles
That is why the best practical tool catalog is always the live one from:
openminion
tools
list
--verbose
openminion
tools
exposure
status
openminion
status
tools
Related pages
¶
Tool System
Adding a Tool Module
Commerce Order Care
