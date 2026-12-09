# CLI Commands

Source: https://www.openminion.com/docs/reference/cli-commands/
Fetched: 2026-12-04

CLI Commands
¶
This reference follows the development CLI. Released packages may differ; check
openminion --version
and the installed command help. Advanced or fast-moving
commands include additional maturity context where it is useful.
This page is a practical reference to the
openminion
CLI surface. For exact flags on a given command, use
openminion <command> --help
.
Most people start with:
openminion
for the canonical interactive CLI with the default terminal renderer
openminion setup
openminion run
openminion api run
openminion tools list
openminion doctor
The CLI is broader than that because OpenMinion is both an end-user runtime and an operator/developer toolkit.
The former
focus
,
chat
,
tui
, and
dashboard
command names are retired.
Use bare
openminion
,
openminion run
,
openminion status readiness
, or the typed APIs
instead. The alternate Textual renderer and its
--rich
selector are also
retired.
Always select a subcommand, such as
status readiness
or
service status
,
when using the
status
and
service
groups. A bare group is not a readiness
check.
Command map
¶
Use this map before scanning the full reference.
Job
Command groups
Start and configure
setup
,
config
,
identity
,
version
Run work
bare
openminion
,
run
,
agent
,
autonomy
,
room
,
channel
,
message
,
acp
Operate the runtime
daemon
,
service
,
sidecar
,
gateway
,
api
,
status
,
doctor
,
verify
,
tasks
,
schedule
,
cron
Inspect data and continuity
sessions
,
export
,
data
,
storage
,
memory
,
skill
,
project-learning
,
replay
,
checkpoint
,
rewind
,
branch
Manage tools and extensions
tools
,
toolctl
,
plugins
,
mcp
,
browser
,
graph
,
scaffold
Use specialist helpers
debug
,
time
For exact options and locally available subcommands, run
openminion <command> --help
.
Global flags
¶
Top-level usage looks like:
openminion
[
--home-root
PATH
]
[
--data-root
PATH
]
[
--generated-root
PATH
]
[
--config
PATH
]
[
--profile
ID
]
[
--session
ID
]
[
--dir
PATH
]
[
--add-dir
PATH
]
[
--demo
]
[
<command>
...
]
Flag
Purpose
--home-root
Sets the OpenMinion home root
--data-root
Sets the centralized data root
--generated-root
Overrides the generated runtime-artifacts root
--config
Uses an explicit config path instead of the default
.openminion/agents.json
--no-interactive
Disables inline first-run setup and fails with remediation instead
--allow-unsandboxed-exec
Explicitly enables legacy host execution for this process; avoid unless the workflow requires it
--profile
,
--agent
Selects the configured agent profile for the interactive session
--session
Names or resumes a session; use
run --session
for a one-shot run, where it takes precedence over the root flag
--dir
Sets the interactive workspace and the default tool root for one-shot
run
; put this root option before the subcommand
--add-dir
Adds another existing directory to this process's read/write scope
--demo
Uses the explicit built-in demo profile without provider credentials
--no-context
Skips project instruction discovery for this session
--no-update-check
Skips the startup update check
--animation-provider
Selects an activity-animation provider; the built-in provider is the default
--animation
Selects a preset or
provider:preset
shorthand
--theme
Selects the interactive color theme
--color {auto,always,never}
Overrides terminal color policy
Several non-deprecated runtime surfaces now share:
Flag
Purpose
--verbosity {quiet,normal,verbose}
Controls post-execution output detail
--progress {full,minimal,off}
Controls in-flight progress chrome
The matching env vars are
OPENMINION_VERBOSITY
and
OPENMINION_PROGRESS
. Piped stdin/stdout defaults progress chrome to off so captured output stays clean.
Core runtime commands
¶
Bare
openminion
¶
Running the CLI without a subcommand opens the canonical interactive CLI:
openminion
python
-m
openminion
Interactive startup creates a fresh session by default. Add
--session <id>
when resuming or naming a session is intentional.
Interactive slash commands
¶
Once the interactive CLI is open, slash commands provide session-local control
without leaving the conversation. Run
/help
for the commands supported by the
active renderer; the table below is a practical map, not an exhaustive list.
Job
Useful commands
Start or resume work
/init
,
/new
,
/sessions
,
/resume
,
/clear
Inspect the active runtime
/status
,
/cost
,
/context
,
/tools
,
/mcp
,
/browser
Choose how work runs
/agents
,
/model
,
/effort
,
/permissions
,
/readonly
Collaborate in a room
/room
,
/participants
,
/routing
,
/handoff
,
/message
,
/start
Run bounded project work
/project
with
start
,
status
,
show
,
pause
,
resume
, or
cancel
Inspect durable state
/memory
,
/tasks
,
/skills
,
/learning
Review or recover work
/diff
,
/undo
,
/compact
,
/export
Control presentation
/theme
,
/animation
,
/statusline
,
/quiet
,
/normal
,
/verbose
,
/details
Compose and queue prompts
/queue
,
/editor
,
/copy
Get help or leave
/help
,
/exit
Use
/help
as the runtime source of truth for the active release. Custom
project or user commands may also appear without replacing built-in names.
Custom commands are discovered from
.openminion/commands/
in the active
workspace and from the user data-root command directory. Non-terminal clients
can discover and render the same session-scoped commands through the HTTP API.
Goal-run controls
¶
Use
/goal
to inspect and control a goal run associated with the active
session.
Command
Purpose
/goal
or
/goal list
List active goals for this session
/goal all
List active goals across the workspace
/goal show <id>
Show one session-bound goal and its completion contract
/goal run <id>
Start a bounded run for that goal
/goal status
Show the active run state
/goal inspect
Show run state, step-ledger summary, and goal context
/goal evidence
Show recorded per-step evidence references
/goal pause
/
/goal resume
Pause or resume the active run
/goal verify <id>
Evaluate the goal's verification contract
/goal stop
Stop the active run
/goal abort <id>
Abort a session-bound goal
This is an operator control surface, not a promise of unattended autonomy. See
Development Status
for the current maturity boundary.
For the room task lifecycle, see
Multi-agent
. For
approval-gated project launch and verification, see
Long-running Projects
.
setup
¶
Interactive first-run setup and validation.
openminion
setup
openminion
setup
--no-chat
Use this as the recommended onboarding path for a real local install. Add
--agent <id>
when you want setup to target a specific configured profile.
run
¶
Run one turn through the daemon-backed or in-process runtime path.
openminion
run
"summarize this repo"
--session
docs
openminion
--dir
/path/to/project
run
"summarize this repo"
An explicit
--dir
must name an existing directory. Without it, the configured
tool root remains the fallback. Selecting a directory does not grant additional
tool permissions or isolate the process from other programs running as the same
OS user.
Common flags:
--agent
--session
--resume
--reset-session
--purpose
--file
--image
(repeat up to four times for PNG, JPEG, or WebP input)
--stream
--json
Retired interactive command names
¶
focus
,
chat
,
tui
, and
dashboard
are no longer accepted. Use bare
openminion
as the canonical interactive entrypoint; scripts should not depend
on the retired names.
Use:
bare
openminion
for the canonical terminal experience
openminion run
for one-shot work
openminion status
and bounded resource commands for inspection
the Python or HTTP API for programmatic integrations
gateway run
¶
Exercise the gateway runtime directly.
openminion
gateway
run
--once
--message
"hello"
This is mainly useful for lower-level debugging and integration testing.
agent
¶
Run a direct agent turn or use agent operator subcommands.
openminion
agent
--message
"hello"
--target
local-user
openminion
agent
ls
openminion
agent
inspect
--agent-id
openminion
--json
Available subcommands:
ls
status
spawn
stop
restart
logs
attach
inspect
agent-check
¶
Run a functional smoke-check turn and return status metadata.
openminion
agent-check
--message
"health check"
acp
¶
Run the optional local Agent Client Protocol adapter over stdio:
python
-m
pip
install
"openminion[acp]"
openminion
acp
ACP is an interoperability entrypoint. It does not replace the normal CLI,
HTTP API, or OpenMinion runtime policy.
Collaboration and workspace helpers
¶
autonomy
¶
Start and operate bounded autonomy runs and project-task workers.
openminion
autonomy
start
--help
openminion
autonomy
list
openminion
autonomy
show
--help
openminion
autonomy
project
--help
Available subcommands:
start
list
show
resume
cancel
project
room
¶
Room-management helpers for shared-session workflows.
openminion
room
create
openminion
room
invite
--help
Available subcommands:
create
invite
channel
¶
Set up and inspect supported messaging channels.
openminion
channel
telegram
--help
openminion
channel
slack
--help
openminion
channel
pairings
--help
Telegram provides
setup
,
doctor
,
identify
,
pair
,
run
,
status
, and
commands-sync
. Slack provides
setup
,
doctor
,
identify
,
pair
,
run
,
and
status
. Both adapters use the shared control-plane pairing owner.
Send an outbound message through a configured channel with:
openminion
message
send
\
--channel
telegram
\
--target
<channel-target>
\
--message
"Hello"
Use
Messaging Channels
for credential,
pairing, foreground-listener, daemon, and troubleshooting guidance.
API and daemon
¶
api run
¶
Start the HTTP API server.
openminion
api
run
--host
127
.0.0.1
--port
18789
daemon
¶
Manage the background daemon.
openminion
daemon
start
openminion
daemon
status
openminion
daemon
logs
openminion
daemon
stop
Available subcommands:
start
stop
status
logs
Config and data
¶
config
¶
Current config subcommands:
openminion
config
init
--provider
echo
--force
openminion
config
show
openminion
config
diff
./candidate.json
openminion
config
export
openminion
config
import
Available subcommands:
init
show
diff
export
import
Notes:
setup
is the recommended first-run path
config init
writes the current JSON config shape, usually at
.openminion/agents.json
config init --provider echo
is useful for manual bring-up, tests, or scripted workflows
config show
prints the resolved config as JSON
config diff PATH
previews the merge result without writing, redacts
  credential values and URL passwords, and exits
0
when identical or
1
when different; add
--replace
to preview force-replace behavior
config export --out PATH
writes a portable, secret-safe config that retains
  credential environment-variable names but omits credential values and
  authentication headers
config import PATH
merges matching fields by default;
--force
replaces
  the target config
data
¶
Data-root operations.
openminion
data
migrate
--dry-run
Sessions and transcripts
¶
sessions
¶
List, inspect, close, expire, delete, continue, or show an ordered session
timeline.
openminion
sessions
list
openminion
sessions
timeline
demo
--limit
200
--json
openminion
sessions
delete
--help
openminion
sessions
continue
demo
--agent
default
--dry-run
--json
Available subcommands:
list
show
close
set-status
expire
delete
continue
timeline
Useful flags for
sessions list
:
--agent
--status
--channel
--limit
--json
sessions continue
builds a bounded continuation packet from an explicit
source session and
applies it to an empty target session:
openminion
sessions
continue
demo
--agent
default
--dry-run
--json
openminion
sessions
continue
demo
--agent
default
--target-session
demo-next
--json
Use
--expires-in-seconds
to shorten the packet lifetime. The current v1
contract requires the target agent to match the source agent and caps packet
lifetime at seven days.
export
¶
Export transcripts.
openminion
export
transcript
--session-id
demo
--format
md
Available subcommand:
transcript
Checkpoints and replay
¶
Inspect task checkpoints and deterministically replay recorded events:
openminion
checkpoint
<task-id>
--task-db
/path/to/tasks.db
--json
openminion
replay
checkpoints
<task-id>
--task-db
/path/to/tasks.db
--json
openminion
replay
replay
<task-id>
\
--checkpoint-id
<checkpoint-id>
\
--task-db
/path/to/tasks.db
\
--json
openminion
replay
compare
<task-id>
\
--checkpoint-id
<checkpoint-id>
\
--expected-checkpoint-id
<expected-id>
\
--task-db
/path/to/tasks.db
\
--json
Create an additive recovery task without modifying source history:
openminion
rewind
<task-id>
\
--checkpoint-id
<checkpoint-id>
\
--branch-task-id
<new-task-id>
\
--task-db
/path/to/tasks.db
\
--json
openminion
branch
<task-id>
\
--checkpoint-id
<checkpoint-id>
\
--branch-task-id
<new-task-id>
\
--branch-mode
from_checkpoint
\
--task-db
/path/to/tasks.db
\
--json
The grouped
replay
command provides
checkpoints
,
replay
,
compare
,
rewind
, and
branch
. The direct
checkpoint
,
rewind
, and
branch
commands are convenience aliases. Replay does not invoke providers or tools.
See
Checkpoints and Replay
.
Tools and skills
¶
tools
¶
Inspect and invoke tools.
openminion
tools
list
openminion
tools
list
--verbose
openminion
tools
schema
file.read
openminion
tools
run
time
--json
'{}'
Available subcommands:
list
schema
run
exposure
Manage opt-in tool families with:
openminion
tools
exposure
status
openminion
tools
exposure
activate
--help
openminion
tools
exposure
deactivate
--help
Use the profile IDs shown by
status
; activation may require task, target,
approval, or time-to-live context depending on the profile's risk contract.
skill
¶
Skill ingestion and inspection commands.
openminion
skill
ingest
--file
./SKILL.md
openminion
skill
list
openminion
skill
show
<skill-id>
openminion
skill
refresh
<skill-id>
openminion
skill
re-ingest-all
openminion
skill
remove
<skill-id>
Available subcommands:
ingest
admit
rollback
list
refresh
re-ingest-all
show
remove
validate
test
debug
Model-authored saves land as pending versions and still require explicit
operator admission. See
Skills and Retrieval
.
browser
¶
Inspect and operate the configured browser family:
openminion
browser
status
--json
openminion
browser
tabs
--json
openminion
browser
navigate
https://example.com
--provider
playwright
--json
openminion
browser
stop
--json
Available subcommands:
status
tabs
navigate
stop
See
Browser Automation
for dependency,
provider, multimodal, and approval boundaries.
plugins
¶
Preview and manage digest-pinned local plugins:
openminion
plugins
list
openminion
plugins
preview
./my-plugin
openminion
plugins
install
./my-plugin
--expected-digest
<sha256>
openminion
plugins
health
<plugin-id>
openminion
plugins
rollback
<plugin-id>
openminion
plugins
uninstall
<plugin-id>
Available subcommands:
list
preview
install
health
rollback
uninstall
See
Local Plugins
for the offline trust and
rollback workflow.
mcp
¶
Import, validate, test, authorize, and inspect MCP servers, or publish the
OpenMinion tool surface over stdio:
openminion
mcp
import
--from
./mcp.json
openminion
mcp
import
--from
./mcp.json
--write
openminion
mcp
list
openminion
mcp
validate
openminion
mcp
test
<server-name>
openminion
mcp
browse
<server-name>
openminion
mcp
serve
Released
0.1.0
subcommands are:
import
list
validate
test
login
browse
prompt
resource
registry-search
serve
The current release also provides explicit server
add
,
get
,
remove
,
enable
,
disable
,
trust
, and
untrust
controls. See
MCP Servers
for configuration and safety boundaries.
identity
¶
Inspect and manage structured agent identity profiles:
openminion
identity
list
openminion
identity
show
<agent-id>
openminion
identity
validate
--agent-id
<agent-id>
--strict
openminion
identity
diff
<agent-id>
Released
0.1.0
subcommands are
list
,
show
,
upsert
,
import
,
export
,
diff
,
delete
,
render
,
validate
,
inspect
,
apply
,
warm-cache
, and
clear-cache
.
See
Identity Profiles
.
Project instruction learning
¶
project-learning
¶
Stage, review, approve, apply, reject, and roll back evidence-backed proposals
for project instruction files.
openminion
project-learning
stage-opportunity
--help
openminion
project-learning
stage-proposal
--help
openminion
project-learning
list
openminion
project-learning
inspect
<candidate-id>
openminion
project-learning
approve
<candidate-id>
\
--actor-id
<operator-id>
\
--session-id
<session-id>
\
--yes
openminion
project-learning
apply
<approval-id>
openminion
project-learning
reject
<candidate-id>
openminion
project-learning
rollback
<candidate-id>
Available subcommands:
stage-opportunity
stage-proposal
author-handoff
list
inspect
approve
apply
reject
rollback
This command group remains experimental. The model or operator authors proposal
text; the runtime
does not infer instruction content. Applying a proposal requires a separate
trusted approval, and target snapshots guard against stale writes.
See
Project Instructions
for the complete
operator workflow and safety boundaries.
Time helpers
¶
time
¶
Trusted time helpers backed by the runtime tool path.
openminion
time
now
openminion
time
in-zone
--tz
America/Los_Angeles
openminion
time
convert
--iso
2026
-03-23T12:00:00Z
--tz
America/New_York
openminion
time
next-cron
--cron
"0 9 * * 1-5"
--tz
America/Los_Angeles
Cron and scheduled work
¶
schedule
¶
Use the typed task-oriented scheduling surface for normal operator workflows:
openminion
schedule
create
--instruction
"daily summary"
\
--cron
"0 9 * * 1-5"
--tz
America/Los_Angeles
openminion
schedule
status
openminion
schedule
show
<task-id>
openminion
schedule
pause
<task-id>
openminion
schedule
resume
<task-id>
Available subcommands are
create
,
status
,
pause
,
resume
,
show
, and
run
.
tasks
¶
Inspect and control durable tasks:
openminion
tasks
list
openminion
tasks
show
<task-id>
--runs-limit
20
openminion
tasks
run-now
<task-id>
openminion
tasks
update
<task-id>
--instruction
"new instruction"
\
--every-ms
3600000
--expected-updated-at
<schedule-revision>
openminion
tasks
pause
<task-id>
openminion
tasks
resume
<task-id>
openminion
tasks
cancel
<task-id>
openminion
tasks
delete-history
<task-id>
--confirm
openminion
tasks
scheduler
status
allow
and
deny
resolve a pending task action through the existing policy
owner. They are not blanket permission grants.
cron
¶
Manage scheduled jobs.
openminion
cron
create
--instruction
"daily summary"
--cron
"0 9 * * *"
--tz
America/Los_Angeles
openminion
cron
status
openminion
cron
run
--job-id
<job-id>
Verified subcommands:
create
pause
resume
status
show
run
Diagnostics and status
¶
doctor
¶
Diagnostics and runtime readiness checks.
openminion
doctor
openminion
doctor
--check-turn
status
¶
Inspect run and subsystem status.
openminion
status
runs
--session-id
demo
openminion
status
run-events
--session-id
demo
--run-id
<run-id>
openminion
status
context-trace
--session
demo
openminion
status
context-trace
--session
demo
--turn
<turn-id>
--json
openminion
status
tokens
--session-id
demo
openminion
status
tokens
--session-id
demo
--run-id
<run-id>
--json
openminion
status
tools
openminion
status
onboarding
openminion
status
capabilities
openminion
status
runtime
openminion
status
identity
openminion
status
extensions
openminion
status
action-policy
Verified subcommands:
runs
run-events
context-trace
tokens
notes
identity
onboarding
tools
capabilities
runtime
self
owner
extensions
action-policy
note-activate
status tokens
reads persisted token-usage facts from the configured session
store. Human-readable output groups the available usage totals;
--json
emits the versioned
openminion.token_usage.v1
envelope for downstream tools.
Use
--event-limit
to bound the event read. Provider-reported totals and totals
derived from available input/output counts remain separate in the payload, and
coverage does not label derived totals as provider-reported data. Other missing
provider fields remain missing, and the export does not include raw prompt text.
status context-trace
reads persisted context decision traces for a session. Use
--turn
to select one turn,
--limit
to bound the result, and
--json
for the
structured decision records. These records explain inclusion, omission, and
truncation decisions without reconstructing raw prompt text.
verify
¶
Run validation and smoke-check entrypoints.
openminion
verify
Use
openminion verify --help
to see the locally available verification subcommands.
Other command groups
¶
These lower-frequency groups remain part of the released CLI:
Group
Purpose
Start here
service
List, inspect, start, stop, restart, or read logs for managed local services
openminion service list
sidecar
Inspect and operate sidecar-backed integrations
openminion sidecar --help
toolctl
List, inspect, promote, rescope, or remove authored tools
openminion toolctl list
memory
Manage SophiaGraph-backed v1 memory blocks
openminion memory blocks --help
graph
Inspect, view, query, refresh, or explore graph neighborhoods
openminion graph status
storage
Inspect storage, apply or verify migrations, and back up or restore a selected database
openminion storage --help
debug
Run module-specific diagnostics
openminion debug --help
scaffold
Create supported package assets
openminion scaffold --help
version
Print detailed version information
openminion version
Many users will never need every command group on this page. Start with bare
openminion
,
setup
,
run
,
api run
,
tools list
, and
doctor
.
Branch into status, cron, autonomy, identity, MCP, or daemon
commands only when your workflow needs them.
Related pages
¶
Quickstart
for the shortest successful local workflow
Configuration
for provider and agent setup
Project Instructions
for the operator-controlled instruction proposal workflow
Long-running Projects
for verified project cycles
Messaging Channels
for Telegram and Slack setup
Checkpoints and Replay
for deterministic task recovery evidence
Repository Delivery
for bounded GitHub effects
HTTP API
for service integration
Operations & Troubleshooting
for operator workflows
Runtime Database Upgrades
for coordinated backup, migration, and rollback
