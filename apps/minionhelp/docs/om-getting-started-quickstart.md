# Quickstart

Source: https://www.openminion.com/docs/getting-started/quickstart/
Fetched: 2026-12-04

Quickstart
¶
This is the shortest path to a working local OpenMinion runtime. Start with a
small request, verify the runtime and tools, then move to a real provider or an
integration surface.
The outcome
¶
By the end, you should have:
one successful one-shot turn
one reusable interactive session
a clear next step for local use, Python, or HTTP
1. Verify the CLI
¶
Follow
Installation
if OpenMinion is not installed yet.
Then verify the executable you are about to use:
openminion
version
openminion
--help
2. Complete first-run setup
¶
openminion
When config is missing, the bare command opens setup and then continues into
the interactive CLI. Choose a provider and model, supply that provider's
credential, and confirm the preview. For built-in providers, OpenMinion selects
the API adapter automatically.
Use
openminion setup --no-chat
only when you want to configure and validate
without opening the interactive CLI afterward. OpenMinion does not silently
substitute a model backend.
For a zero-secret runtime check instead:
openminion
--demo
Demo mode verifies local wiring. It does not measure model quality.
3. Run one bounded request
¶
With a provider configured:
openminion
run
"Summarize the files in this directory."
A good first prompt has a concrete input, a bounded task, and an output you can
quickly verify. Save long, multi-stage work for after this path succeeds.
To include visual context, attach up to four PNG, JPEG, or WebP files:
openminion
run
"Describe the visible error and suggest the next check."
\
--image
./screenshot.png
OpenMinion routes image input only to a model configuration that declares the
required capability. A local file attachment is input to the configured model;
it is not an offline image-analysis guarantee.
4. Open a reusable session
¶
openminion
--session
working-session
Return to the same name when you want continuity. Bare
openminion
owns the
single supported interactive terminal experience.
See
Sessions and History
before using
resume, reset, continuation, or export operations.
Inside Focus,
/permissions
opens Read only, Ask, Workspace auto, and Full
access. Start with the narrowest posture that can complete the task. Workspace
auto skips ordinary prompts only for
file.write
and
file.edit
inside the
allowed roots; Full access does not bypass configured blocks, explicit denies,
workspace paths, host-execution enablement, or exact financial and operations
authorization. See
Permissions & Approvals
.
5. Check tool readiness
¶
openminion
tools
list
openminion
tools
exposure
status
When you need more detail:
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
The canonical catalog is larger than the tools visible to every turn. Exposure
profiles keep specialized or higher-risk families opt-in. See
Tool System
.
OpenMinion 0.1.25 preserves bytes outside an edited span, rejects invalid UTF-8
before modifying a file, reports truncated search results explicitly, and uses
workspace-contained
file.mkdir
and
file.copy
for explicit directory and
copy operations. It uses the native recoverable trash facility for
file.trash
. Native file and
directory recovery is verified on macOS; Windows and Linux recovery remain
platform-qualification gaps. A backend without recoverable trash support must
reject the operation instead of deleting content.
6. Try a practical local task
¶
Use a real provider for these checks:
openminion
run
"List the files here and identify the likely entrypoints."
openminion
run
"Read the README and summarize the setup steps."
openminion
--session
working-session
You are checking that the runtime can see the intended workspace, expose the
right tools, and preserve continuity. If one of those assumptions fails, use
Operations and Troubleshooting
before increasing task complexity.
Optional integration checks
¶
Start the HTTP API
¶
openminion
api
run
In another terminal:
curl
-X
POST
http://127.0.0.1:18789/v1/turn
\
-H
"Content-Type: application/json"
\
-d
'{
"message": "hello from curl",
"session_id": "api-demo",
"channel": "console",
"user": "api-user"
}'
Continue with
HTTP API
for streaming, tool routes,
session inspection, and error envelopes.
Build with the Python SDK
¶
The CLI and Python API use the same runtime model. Continue with the
Python SDK Quickstart
for the released
0.1.25
boundaries around
Agent
, decorated tools, sessions, typed output,
ProviderError
, submitted turns, handoffs, and subagents.
Inspect config directly
¶
Most users should keep using
setup
. For scripted bring-up or a deterministic
echo config:
openminion
config
init
--provider
echo
--force
openminion
config
show
Provider selection lives at
agents.<id>.provider
; provider-specific model and
credential settings live under
providers.<name>
. See
Configuration
rather than copying a partial config from
this quickstart.
Choose your next page
¶
Your goal
Continue with
Use OpenMinion locally
Using OpenMinion
Configure a model provider
Configuration
and
Providers
Understand sessions and continuity
Sessions and History
Choose permissions and inspect grants
Permissions & Approvals
Build a hackathon project in Python
Python SDK Quickstart
Integrate over HTTP
HTTP API
Contribute to the runtime
Building OpenMinion
