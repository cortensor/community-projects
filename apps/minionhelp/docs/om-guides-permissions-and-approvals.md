# Permissions & Approvals

Source: https://www.openminion.com/docs/guides/permissions-and-approvals/
Fetched: 2026-12-04

Permissions & Approvals
¶
OpenMinion 0.1.25 keeps tool authority explicit. A Focus session has one
permission posture, while workspace rules, tool policy, configured blocks,
sandbox availability, and exact approvals continue to enforce their own
boundaries.
Approval decisions and operator kill interventions are recorded as durable,
typed audit events. The runtime also stops a turn rather than presenting an
unverified result when its closure judge cannot confirm completion. These
records improve inspection; they do not broaden tool authority.
Open the posture menu in Focus:
/permissions
Choose a posture
¶
Focus label
Behavior
Read only
Exposes registered read-only operations.
exec.run
remains blocked.
Ask
Requests approval before a non-read effect. This is the normal interactive posture.
Workspace auto
Skips the ordinary prompt only for
file.write
and
file.edit
inside allowed workspace roots.
Full access
Skips ordinary prompts after explicit confirmation, while non-bypassable policy boundaries remain active.
Workspace auto is intentionally narrow. It does not authorize shell commands,
network writes, repository publication, financial actions, commerce,
blockchain submission, remote operations, or project start.
Full access is not an unrestricted host mode. It does not bypass:
configured
block
or
ask
rules and explicit deny grants
selected workspace and path boundaries
host-execution enablement and sandbox availability
exact one-time financial, commerce, blockchain, or operations authorization
the separate confirmation required by
project.start
These controls are application policy. They are not an operating-system
sandbox. If no supported sandbox is configured, OpenMinion rejects sandboxed
execution before asking for approval.
--allow-unsandboxed-exec
is a separate,
explicit host-execution opt-in and uses the OpenMinion process's OS permissions.
Configure the default action policy
¶
The top-level
action_policy
is the default for every agent that does not
provide its own policy. For example, this configuration keeps the normal
policy-driven default for all agents:
{
"action_policy"
:
{
"mode"
:
"auto"
,
"default_action"
:
"require_confirm"
,
"allow_read_only_without_prompt"
:
true
}
}
An agent can replace that default with
agents.<id>.action_policy
. This trusted
local profile disables ordinary action-policy prompts for that agent:
{
"default_agent"
:
"local-coder"
,
"agents"
:
{
"local-coder"
:
{
"provider"
:
"openai"
,
"action_policy"
:
{
"mode"
:
"bypass"
}
}
}
}
action_policy.mode = "bypass"
is not a persistent Full access switch. Full
access also sets the session's tool permission mode. OpenMinion does not
currently support
permission_mode
inside
agents.<id>
; use
/permissions
and select
Full access
for an interactive session, then return to that same
session when you want to reuse the posture.
For API-driven work,
permission_mode
is a request/session input rather than
an agent-profile field. A trusted caller can combine a profile whose
action_policy.mode
is
bypass
with a turn payload such as:
{
"agent_id"
:
"local-coder"
,
"session_id"
:
"trusted-local-work"
,
"permission_mode"
:
"bypass"
,
"message"
:
"Run the requested local workflow."
}
Neither form bypasses configured
block
or
ask
rules, workspace boundaries,
host-execution requirements, exact financial or operations authorization, or
unavailable tools.
Inspect and revoke grants
¶
The selected posture and exact-session grants persist with the OpenMinion
session. List active grants:
/permissions grants
Revoke one grant by its displayed ID:
/permissions revoke <grant-id>
Grant duration can be one use, a bounded time, the current session, or
persistent where the action class allows it. Exact financial and operations
authorization remains one-use; a broad session or persistent grant cannot
replace it. At equal specificity, an explicit deny wins.
A practical progression
¶
Start in
Read only
when inspecting an unfamiliar workspace.
Move to
Ask
when the task needs deliberate edits or external effects.
Use
Workspace auto
for a reviewed editing workflow confined to the
   selected roots.
Use
Full access
only when you understand the active tools, roots,
   provider, and execution boundary.
Review grants when the task changes, and revoke authority that is no longer
   needed.
Use
openminion tools list --verbose
to inspect the live tool set. A posture
cannot expose a tool that is absent because its plugin, dependency, credential,
profile, or policy requirement is not satisfied.
Related pages
¶
Quickstart
Production
Tool System
Tool Catalog
Development Status
