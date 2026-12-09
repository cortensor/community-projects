# Choose Your Path

Source: https://www.openminion.com/docs/getting-started/choose-your-path/
Fetched: 2026-12-04

Choose Your Path
¶
OpenMinion serves four overlapping audiences:
people who want to run an agent locally and get useful work done
people who want a graphical local workspace
builders who want to embed an agent in a Python project
developers who want to understand, extend, or contribute to the runtime
Pick the row closest to your immediate goal. You can change paths later.
OpenMinion supports focused local work, but it is not a finished
long-horizon autonomy system. See
Development Status
early if that boundary
affects your evaluation.
Start with this table
¶
If you are...
Best first page
What you will get
A local beginner
Quickstart
One successful local run, then a reusable session
A Desktop user or contributor
Desktop App
Public source, unsigned development downloads, first-launch behavior, and support boundaries
A hackathon or application builder
Python SDK Quickstart
A reproducible tool-using agent, released SDK behavior, troubleshooting path, and share-ready checklist
A local operator or integrator
Using OpenMinion
CLI, HTTP, tools, sessions, and operations context
A contributor or runtime developer
Building OpenMinion
The shortest path into source, architecture, and repo layout
If you are building a Python project
¶
Start with the
Python SDK Quickstart
. It covers
the current public
Agent
shape, decorated functions as tools, explicit
session continuity, typed output, provider errors, per-run control, and typed
submitted-turn streaming through
APIRuntime
. These features ship together
in the
0.1.25
wheel, which
gives another person one reproducible package version to install from a clean
environment. The final checklist covers dependency pinning, provider
disclosure, fresh-environment verification, session IDs, and visible failures.
Continue with
Examples & Recipes
for runnable programs
covering tools, typed output, sessions, progress callbacks, delegation,
runtime lifecycle, provider switching, and provider-specific setup.
If you want the Desktop app
¶
Start with the
Desktop App
guide. It separates the public source
repository, Desktop
0.0.14
, its unsigned development packages, and the managed
OpenMinion runtime so you can choose a download or source workflow without
assuming stable distribution support.
If you are a local beginner
¶
Start here if you want the simplest successful first run and one useful local
workflow before learning the internals.
Read in this order:
Installation
Quickstart
Configuration
Sessions and History
By the end of this path, you should be able to:
install OpenMinion from PyPI
use
openminion setup
or the explicit demo path
run
openminion run
and the interactive
openminion
command
keep work inside a reusable session
If you are a local operator or integrator
¶
Start here if you want more control over the runtime, API, sessions, tools, and
operator-facing diagnostics.
Read in this order:
Using OpenMinion
CLI Commands
HTTP API
Sessions and History
Operations and Troubleshooting
Then choose the integration you actually need:
Identity Profiles
for durable agent identity
Browser Automation
for bounded web work
MCP Servers
for external tools, prompts, and resources
By the end of this path, you should be able to:
understand how the main entry points fit together
tell the difference between direct and daemon-backed turn submission
inspect tools and run them directly
use the HTTP API for local integrations
understand the browser, MCP, and identity boundaries before enabling them
operate sessions and runs confidently
If you are a developer or contributor
¶
Start here if your real goal is to change behavior, add an extension, or review
how a turn moves through source.
Read in this order:
Building OpenMinion
Repository Map
Architecture
Execution Flow
Contributing
Then continue with:
Adding a Tool Module
Adding a Provider
Config Model
By the end of this path, you should be able to:
trace a user turn from an entry point to gateway, brain, tools, and storage
find the right folder before making a code change
understand which parts of the runtime are most stable and which are still moving faster
If you operate and contribute
¶
Some OpenMinion users both operate the runtime and contribute to it.
The practical sequence is:
complete one successful local run
read
Using OpenMinion
learn the session, tool, or API surface you actually use
switch to
Building OpenMinion
and follow that behavior into source
Good first outcomes
¶
By the time you finish the path that matches you, you should be able to do one
of these confidently:
run a local interactive session and reuse the same
session_id
inspect the available tools and understand what the agent can call
start the API and submit a turn programmatically
trace a user turn from CLI or API ingress to gateway, brain, and tool execution
make a docs or code change without guessing where it belongs
