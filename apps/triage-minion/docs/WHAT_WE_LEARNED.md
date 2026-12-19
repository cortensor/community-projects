# What We Learned

Written for the OpenMinion and Cortensor teams as product feedback, not as a bug dump.
Ordered by how much a change would have helped this project.

## 1. Make the action policy testable without a provider

This was the blocker. We declared six tools with real scopes, but with no API key there
was no way to watch the policy or the approval gate decide anything: the echo provider
never emits a tool call, and calling the decorated function from our own code skips the
policy entirely.

What would have helped:

- `agent.run(..., dry_run=True)` — build the tool plan, run each call through the action
  policy and the `approval_callback`, return the decisions without executing.
- or `openminion tools classify --scope dangerous --profile openminion` printing the
  decision a fresh config would reach.
- or `openminion tools run --dry-run <name> --args '{...}'` for in-process tools.

A hackathon where the main axis is the action policy is currently gradeable only by
people with a provider key. A dry-run removes that.

## 2. Fail closed when a forced tool is not called

`forced_tools=["send_it"]` on echo returned `run_state: completed` with
`stats.tool_calls: 0` and no warning. In a harness that asserts "the dangerous tool was
offered and gated", this reads as a pass.

Suggested behaviour: when a forced tool is skipped, either raise
(`ForcedToolSkipped`) or attach `result.warnings = ["forced tool send_it not called"]`.
Strict mode as a config flag (`tool_selection.enforce_required_tool_call` already exists)
would be the natural place.

## 3. Say what `llm_calls` counts

One echo turn reported `llm_calls: 4`. Either the counter includes internal planning
calls, or the provider is being retried silently. Either way the number is not what a
reader assumes. Adding `turns`, `provider_calls` and `retries` separately would keep cost
dashboards honest.

## 4. Put the approval default on the constructor

`Agent.__init__` takes `tools`, `forced_tools`, `session_id` — everything that shapes a
run except the approval callback, which lives on `run()`. Our first smoke test ran a
`dangerous=True` tool with no callback at all and nothing objected (the tool was skipped
only because echo never calls tools; with a real model it would have reached the
approval path with `None`).

A constructor argument with `deny` as the default would make every call site fail closed,
and `Agent(approval_callback=...)` would then be the single place to audit.

## 5. Name the fix in the missing-config error

`ConfigManagerError: config file not found: …/.openminion/agents.json` is correct and
unhelpful. Appending "run `openminion config init --provider echo` to create one" costs
one line and saves a first-run detour.

## 6. A first-party "inbox triage" pattern would fit this runtime well

The pieces we needed already exist (tools with scopes, session continuity, approval
gates). What was missing was a reference that shows them together on a workflow with a
real irreversible step. A 100-line "triage with an approval gate" example under
`examples/` — read-only tools, one dangerous tool, one `approval_callback`, one report —
would give hackathon entrants the shape of a passing submission and give users the shape
of a safe one.

## 7. Smaller notes

- `ToolDecl` is rich but the decorated function exposes no `name`/`min_scope` attributes
  directly (`list_tickets.tool_decl.min_scope`, not `list_tickets.min_scope`). A thin
  property delegation would make tools readable in a UI without reaching into `tool_decl`.
- Session ids are used verbatim in `thread_id` (`probe-read:dd9c…`); they are readable,
  which is good, and worth keeping stable as a documented contract.
- The bundled provider list, including a local `cortensor` endpoint with
  `privacy_level: high`, is a strong default for Korean enterprise users who cannot send
  documents to a US API. Documenting the local endpoint setup (`127.0.0.1:8080`) next to
  the provider list would make Portal onboarding a two-step job.
