# Operations and Troubleshooting

Source: https://www.openminion.com/docs/guides/operations-and-troubleshooting/
Fetched: 2026-12-04

Operations and Troubleshooting
¶
Start with the smallest diagnostic that can separate config, runtime, provider,
tool, and session failures. Avoid changing several layers at once.
Five-command triage
¶
openminion
config
show
openminion
doctor
openminion
daemon
status
openminion
tools
list
--verbose
openminion
sessions
list
Command
What it establishes
config show
Which config and defaults the process resolved
doctor
Whether config, storage, provider, plugin, and security checks pass
daemon status
Whether the background runtime is reachable
tools list --verbose
Which tools are registered, exposed, and ready
sessions list
Whether durable continuity is being written where expected
Add
openminion doctor --check-turn
only when you want a real turn smoke test.
Daemon lifecycle
¶
Use the daemon for a warm background runtime:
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
Restart it after changing credentials, runtime environment variables, or
daemon-owned config.
Storage maintenance
¶
Use the storage commands to verify migrations and create or restore a selected
SQLite database backup:
openminion
storage
verify
--sqlite
.openminion/state/openminion.db
openminion
storage
backup
\
--sqlite
.openminion/state/openminion.db
\
--output
./openminion-runtime.db.backup
openminion
storage
restore
\
--sqlite
.openminion/state/openminion.db
\
--snapshot
./openminion-runtime.db.backup
\
--yes
Stop all writers before upgrade or restore. The backup command covers one
SQLite database, not the entire runtime home. For PostgreSQL, use
pg_dump
and
pg_restore
. See
Runtime Database Upgrades
for
the coordinated procedure and rollback boundary.
Agent operator commands
¶
openminion
agent
ls
openminion
agent
status
--agent-id
default
openminion
agent
spawn
--agent-id
default
openminion
agent
stop
--agent-id
default
openminion
agent
restart
--agent-id
default
openminion
agent
logs
openminion
agent
attach
--agent-id
default
openminion
agent
inspect
--agent-id
default
--json
Use these for registered-agent lifecycle and inspection. Use bare
openminion
or
openminion run
for normal user turns.
Diagnose by symptom
¶
The CLI does not start
¶
Confirm Python 3.11 or newer.
Run
openminion version
and
openminion --help
in the same environment.
Confirm the executable and package were installed into the active virtual
   environment.
Provider authentication fails
¶
Check, in order:
agents.<id>.provider
the matching
providers.<name>
block
the environment variable named by
api_key_env
whether the daemon inherited that environment
openminion doctor
A tool is missing or blocked
¶
openminion
tools
list
--verbose
openminion
tools
schema
<tool-id>
openminion
status
tools
These separate registration, exposure, policy, dependency, and credential
failures. Some tools also require a browser install or sidecar.
Skill commands are unavailable
¶
Check that:
the skill package is importable in the runtime environment
OPENMINION_DISABLE_SKILL
is not set
the CLI and daemon use the same Python environment
Session continuity feels wrong
¶
openminion
sessions
list
openminion
status
runs
--session-id
<session>
Then confirm whether you intended normal
--session
reuse,
--resume
, or
--reset-session
. Inspect context decisions with:
openminion
status
context-trace
--session
<session>
Use explicit continuation only when you want a bounded handoff into an empty
session:
openminion
sessions
continue
<session>
\
--agent
default
\
--dry-run
\
--json
Inspect a specific run
¶
openminion
status
runs
--session-id
<session>
openminion
status
run-events
\
--session-id
<session>
\
--run-id
<run-id>
openminion
status
context-trace
\
--session
<session>
\
--turn
<turn-id>
openminion
status
tokens
\
--session-id
<session>
\
--run-id
<run-id>
Interpret them separately:
run events show lifecycle and tool activity
context traces show inclusion, omission, and truncation decisions
token status shows persisted provider-usage facts
transcript export shows user and assistant content
See
Sessions and History
for the full continuity and
export workflow.
Sidecars
¶
Some optional capabilities rely on a helper process:
openminion
sidecar
list
openminion
sidecar
status
openminion
sidecar
start
<name>
openminion
sidecar
approve
<name>
openminion
sidecar
stop
<name>
If a sidecar will not start, confirm consent, local dependencies, and any
required autostart setting before changing the main runtime.
Status surfaces for deeper checks
¶
openminion
status
tools
openminion
status
identity
openminion
status
owner
openminion
status
action-policy
openminion
status
notes
--agent-id
default
Reach for these when the runtime is healthy but behavior, ownership, or policy
still differs from what you expected.
Read next
¶
Messaging Channels
Checkpoints and Replay
SSH Server Workflows
Sessions and History
Runtime Database Upgrades
Configuration
CLI Commands
Environment Variables
