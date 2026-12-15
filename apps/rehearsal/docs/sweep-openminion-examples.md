# Skill check (OpenMinion 0.1.26, Rehearsal 0.1.1)

No model and no key: a local stub model always picks the skill, so this shows only what OpenMinion keeps from each file and how much of it reaches the model in a normal turn. "Reached the model" counts the steps and checks that arrive word for word; those that arrive only in other words (usually because the Skill Card restates them) are listed under each skill.

| skill | stored by OpenMinion | reached the model | skill block (tokens) | load warnings | portable format |
|---|---|---|---|---|---|
| blockchain-evm | 0/0 | — | 124 of ~2321 | 1 | ok |
| API Account Create Post Share | 9/9 | 0% (cut off) | 124 of ~534 | 9 | portable.name_invalid |
| API Account Publish Share | 9/9 | 0% (cut off) | 118 of ~446 | 9 | portable.name_invalid |
| Browser Quick Loop (PinchTab) | 6/6 | 33% (cut off) | 118 of ~162 | 9 | portable.name_invalid |
| Browser Login (Playwright) | 7/7 | 29% (cut off) | 124 of ~187 | 10 | portable.name_invalid |
| CLI Chat Smoke Test - API Post Workflow | 9/9 | 0% (cut off) | 119 of ~297 | 9 | portable.name_invalid |
| CLI Chat Smoke Test - Debugging | 8/8 | 0% (cut off) | 114 of ~264 | 9 | portable.name_invalid |
| CLI Chat Smoke Test - Planning | 7/7 | 14% (cut off) | 118 of ~219 | 8 | portable.name_invalid |
| CLI Chat Smoke Test - Web Research | 9/9 | 0% (cut off) | 116 of ~301 | 9 | portable.name_invalid |
| commerce-order-care | 7/7 | 0% (cut off) | 124 of ~249 | 2 | ok |
| Exec (Workspace Safe) | 5/5 | 40% (cut off) | 124 of ~162 | 8 | portable.name_invalid |
| hello.greet | 4/5 | 80% | 84 of ~240 | 1 | portable.front_matter_required, portable.name_required, portable.description_required |
| ops-incident-handoff | 5/8 | 50% (cut off) | 116 of ~260 | 1 | portable.front_matter_required, portable.name_required, portable.description_required |
| ops-linux-diagnostics | 5/8 | 38% (cut off) | 104 of ~310 | 1 | portable.front_matter_required, portable.name_required, portable.description_required |
| Perf Profile (Basic) | 5/5 | 20% (cut off) | 118 of ~178 | 9 | portable.name_invalid |
| Plan with Checkpoints | 8/8 | 12% (cut off) | 116 of ~230 | 9 | portable.name_invalid |
| React Status Ack | 4/4 | 75% | 117 of ~130 | 7 | portable.name_invalid |
| Repository Delivery | 11/11 | 0% (cut off) | 120 of ~599 | 8 | portable.name_invalid |
| Research Brief (Brave) | 5/5 | 20% (cut off) | 119 of ~210 | 7 | portable.name_invalid |
| Security Researcher Local Lab | 6/6 | 33% (cut off) | 106 of ~252 | 2 | portable.name_invalid |
| Security Researcher Offline | 6/6 | 17% (cut off) | 106 of ~252 | 1 | portable.name_invalid |
| Security Researcher Readonly | 8/8 | 0% (cut off) | 124 of ~554 | 1 | portable.name_invalid |
| Security Reviewer Readonly | 9/9 | 0% (cut off) | 119 of ~938 | 1 | portable.name_invalid |

## blockchain-evm

- the skill picker is shown: `id=blockchain_evm | canonical_name=blockchain-evm | name=blockchain-evm | summary=Operate the OpenMinion EVM tools safely, from research to one approved send. | tags=blockchain, evm, smart-contract, transaction | tools=blockchain.resolve_contract, blockchain.inspect, blockchain.debug, blockchain.prepare_transaction` (description ✓)
- load warning: no agents/openai.yaml companion file (usually fine)

<details><summary>What the model receives for this skill</summary>

```text
Skill: blockchain-evm

Skill ID: blockchain_evm

Risk: low

Tools: blockchain.resolve_contract, blockchain.inspect, blockchain.debug, blockchain.prepare_transaction, blockchain.send_transaction

Summary:
Operate the OpenMinion EVM tools safely, from research to one approved send.

Procedure:
Blockchain Evm:
Use this skill when a task names a chain, a contract, a transaction, a balance, or a
call result. The tools are structural: they verify what they are given and refuse

[tr
...[truncated]
```

</details>

## API Account Create Post Share

- the skill picker is shown: `id=api-account-create-post-share | canonical_name=API Account Create Post Share | name=API Account Create Post Share | summary=- **Goal:** Execute complete account lifecycle: create account → create post → share post - **Triggers:** "create account and publish", "create account post and share" - **Tools:** http_request, file.write - **Hard rules:** - Use a mock or sandbox API by default - Never ca` (description ✗, when_to_use ✗)
- never reached the model: step: Step 1 - Validate environment: Check that the configured mock or sandbox API is available.
- never reached the model: step: Step 2 - Create account: Send POST to `{mock_api_url}/api/v1/accounts` with JSON body:
- never reached the model: step: Step 3 - Create post: Send POST to `{mock_api_url}/api/v1/accounts/{account_id}/posts` with JSON body:
- never reached the model: step: Step 4 - Share post: Send POST to `{mock_api_url}/api/v1/posts/{post_id}/share` with empty body `{}`.
- never reached the model: step: Step 5 - Log results: Write summary to output file with:
- never reached the model: check: Health check returns 200
- never reached the model: check: Account creation returns valid `id` starting with `acc_`
- never reached the model: check: Post creation returns valid `id` starting with `post_`
- never reached the model: check: Share returns valid `share_url` starting with `http`
- load warning: sub-heading `step_1_validate_environment` was flattened into its parent section
- load warning: sub-heading `step_2_create_account` was flattened into its parent section
- load warning: sub-heading `step_3_create_post` was flattened into its parent section
- load warning: sub-heading `step_4_share_post` was flattened into its parent section
- load warning: sub-heading `step_5_log_results` was flattened into its parent section
- load warning: front-matter key `scopes_required` is not read by OpenMinion, so it is ignored
- load warning: front-matter key `when_to_use` is not read by OpenMinion, so it is ignored
- load warning: front-matter key `outputs` is not read by OpenMinion, so it is ignored
- load warning: no agents/openai.yaml companion file (usually fine)

<details><summary>What the model receives for this skill</summary>

```text
Skill: API Account Create Post Share

Skill ID: api-account-create-post-share

Risk: medium

Tools: http_request, file.write

Summary:
- **Goal:** Execute complete account lifecycle: create account → create post → share post
- **Triggers:** "create account and publish", "create account post and share"
- **Tools:** http_request, file.write
- **Hard rules:**
  - Use a mock or sandbox API by default
  - Never call a production service unless the user explicitly requests it

[tru
...[truncated]
```

</details>

## API Account Publish Share

- the skill picker is shown: `id=api-account-publish-share | canonical_name=API Account Publish Share | name=API Account Publish Share | summary=- **Goal:** Create post and share using existing account (continuation flow) - **Triggers:** "publish to existing account", "share post with existing account" - **Tools:** http_request, file.write - **Hard rules:** - Use a mock or sandbox API by default - Never call a production servi` (description ✗, when_to_use ✓)
- never reached the model: step: Step 1 - Validate environment: Check that the configured mock or sandbox API is available.
- never reached the model: step: Step 2 - Verify account exists: Send GET to `{mock_api_url}/api/v1/accounts/{account_id}`.
- never reached the model: step: Step 3 - Create post: Send POST to `{mock_api_url}/api/v1/accounts/{account_id}/posts` with JSON body:
- never reached the model: step: Step 4 - Share post: Send POST to `{mock_api_url}/api/v1/posts/{post_id}/share` with empty body `{}`.
- never reached the model: step: Step 5 - Log results: Write summary to output file with:
- never reached the model: check: Health check returns 200
- never reached the model: check: Account exists check returns valid account data
- never reached the model: check: Post creation returns valid `id` starting with `post_`
- never reached the model: check: Share returns valid `share_url` starting with `http`
- load warning: sub-heading `step_1_validate_environment` was flattened into its parent section
- load warning: sub-heading `step_2_verify_account_exists` was flattened into its parent section
- load warning: sub-heading `step_3_create_post` was flattened into its parent section
- load warning: sub-heading `step_4_share_post` was flattened into its parent section
- load warning: sub-heading `step_5_log_results` was flattened into its parent section
- load warning: front-matter key `scopes_required` is not read by OpenMinion, so it is ignored
- load warning: front-matter key `when_to_use` is not read by OpenMinion, so it is ignored
- load warning: front-matter key `outputs` is not read by OpenMinion, so it is ignored
- load warning: no agents/openai.yaml companion file (usually fine)

<details><summary>What the model receives for this skill</summary>

```text
Skill: API Account Publish Share

Skill ID: api-account-publish-share

Risk: medium

Tools: http_request, file.write

Summary:
- **Goal:** Create post and share using existing account (continuation flow)
- **Triggers:** "publish to existing account", "share post with existing account"
- **Tools:** http_request, file.write
- **Hard rules:**
  - Use a mock or sandbox API by default
  - Never call a production service unless the user explicitly requests it

[truncated]
```

</details>

## Browser Quick Loop (PinchTab)

- the skill picker is shown: `id=browser-pinchtab-quick | canonical_name=Browser Quick Loop (PinchTab) | name=Browser Quick Loop (PinchTab) | summary=- **Goal:** Navigate pages with low token usage using refs. - **Triggers:** Deterministic browse-and-click loops. - **Tools:** browser - **Hard rules:** Always resnapshot after actions; never guess refs. | tags=browser | tools=browser` (description ✗, when_to_use ✗)
- never reached the model: step: Step 3 - Act by ref: Click using a known ref and resnapshot.
- never reached the model: step: Step 4 - Repeat: Continue snapshot-action loop as needed.
- never reached the model: check: Every click references a known snapshot ref.
- never reached the model: check: Notes include URL and page title.
- load warning: sub-heading `step_1_navigate` was flattened into its parent section
- load warning: sub-heading `step_2_snapshot` was flattened into its parent section
- load warning: sub-heading `step_3_act_by_ref` was flattened into its parent section
- load warning: sub-heading `step_4_repeat` was flattened into its parent section
- load warning: front-matter key `scopes_required` is not read by OpenMinion, so it is ignored
- load warning: front-matter key `when_to_use` is not read by OpenMinion, so it is ignored
- load warning: front-matter key `outputs` is not read by OpenMinion, so it is ignored
- load warning: no agents/openai.yaml companion file (usually fine)
- load warning: lint.warning:risk.high_draft:high-risk draft skills should require explicit confirmation before side effects

<details><summary>What the model receives for this skill</summary>

```text
Skill: Browser Quick Loop (PinchTab)

Skill ID: browser-pinchtab-quick

Risk: high

Tools: browser

Summary:
- **Goal:** Navigate pages with low token usage using refs.
- **Triggers:** Deterministic browse-and-click loops.
- **Tools:** browser
- **Hard rules:** Always resnapshot after actions; never guess refs.

Procedure:
## Step 1 - Navigate
Open URL with PinchTab provider.

## Step 2 - Snapshot
Take compact interactive snapshot.

## Step 3 - Act by ref

[truncated]
```

</details>

## Browser Login (Playwright)

- the skill picker is shown: `id=browser-playwright-login | canonical_name=Browser Login (Playwright) | name=Browser Login (Playwright) | summary=- **Goal:** Establish persistent browser session with minimal automation. - **Triggers:** Login-required tasks. - **Tools:** browser, file.write - **Hard rules:** User confirms login; do not type secrets without explicit approval. | tags=browser, login | tools=browser, file.write` (description ✗, when_to_use ✗)
- never reached the model: step: Step 3 - User confirmation: Ask user to confirm login completion.
- never reached the model: step: Step 4 - Verify session: Snapshot and record logged-in indicator.
- never reached the model: step: Step 5 - Store note: Write note with domain, indicator, and timestamp.
- never reached the model: check: Logged-in indicator exists.
- never reached the model: check: Domain and time are recorded.
- load warning: sub-heading `step_1_start_session` was flattened into its parent section
- load warning: sub-heading `step_2_navigate` was flattened into its parent section
- load warning: sub-heading `step_3_user_confirmation` was flattened into its parent section
- load warning: sub-heading `step_4_verify_session` was flattened into its parent section
- load warning: sub-heading `step_5_store_note` was flattened into its parent section
- load warning: front-matter key `scopes_required` is not read by OpenMinion, so it is ignored
- load warning: front-matter key `when_to_use` is not read by OpenMinion, so it is ignored
- load warning: front-matter key `outputs` is not read by OpenMinion, so it is ignored
- load warning: no agents/openai.yaml companion file (usually fine)
- load warning: lint.warning:risk.high_draft:high-risk draft skills should require explicit confirmation before side effects

<details><summary>What the model receives for this skill</summary>

```text
Skill: Browser Login (Playwright)

Skill ID: browser-playwright-login

Risk: high

Tools: browser, file.write

Summary:
- **Goal:** Establish persistent browser session with minimal automation.
- **Triggers:** Login-required tasks.
- **Tools:** browser, file.write
- **Hard rules:** User confirms login; do not type secrets without explicit approval.

Procedure:
## Step 1 - Start session
Launch headed browser with persistent profile.

## Step 2 - Navigate
Open login URL.

[trun
...[truncated]
```

</details>

## CLI Chat Smoke Test - API Post Workflow

- the skill picker is shown: `id=cli-chat-smoke-api-post | canonical_name=CLI Chat Smoke Test - API Post Workflow | name=CLI Chat Smoke Test - API Post Workflow | summary=- **Goal:** Execute API POST workflow with proper error handling for CLI chat smoke testing. - **Triggers:** API requests, data posting, smoke test scenarios. - **Tools:** http_request - **Hard rules:** Validate URL; check response status; handle errors grace` (description ✗, when_to_use ✗)
- never reached the model: step: Step 1 - Validate endpoint: Confirm the API URL is well-formed and reachable.
- never reached the model: step: Step 2 - Prepare payload: Structure the request body according to the API contract.
- never reached the model: step: Step 3 - Execute POST: Use http_request to send the POST with proper headers.
- never reached the model: step: Step 4 - Handle response: Check status code: 2xx = success, 4xx = client error, 5xx = server error.
- never reached the model: step: Step 5 - Document result: Produce Markdown with:
- never reached the model: check: URL is validated before request
- never reached the model: check: Response status is checked and categorized
- never reached the model: check: Errors handled gracefully (no crash)
- reached the model only in other words: check: Request and response documented
- load warning: sub-heading `step_1_validate_endpoint` was flattened into its parent section
- load warning: sub-heading `step_2_prepare_payload` was flattened into its parent section
- load warning: sub-heading `step_3_execute_post` was flattened into its parent section
- load warning: sub-heading `step_4_handle_response` was flattened into its parent section
- load warning: sub-heading `step_5_document_result` was flattened into its parent section
- load warning: front-matter key `scopes_required` is not read by OpenMinion, so it is ignored
- load warning: front-matter key `when_to_use` is not read by OpenMinion, so it is ignored
- load warning: front-matter key `outputs` is not read by OpenMinion, so it is ignored
- load warning: no agents/openai.yaml companion file (usually fine)

<details><summary>What the model receives for this skill</summary>

```text
Skill: CLI Chat Smoke Test - API Post Workflow

Skill ID: cli-chat-smoke-api-post

Risk: medium

Tools: http_request

Summary:
- **Goal:** Execute API POST workflow with proper error handling for CLI chat smoke testing.
- **Triggers:** API requests, data posting, smoke test scenarios.
- **Tools:** http_request
- **Hard rules:** Validate URL; check response status; handle errors gracefully; document request/response.

Procedure:
## Step 1 - Validate endpoint

[truncated]
```

</details>

## CLI Chat Smoke Test - Debugging

- the skill picker is shown: `id=cli-chat-smoke-debug | canonical_name=CLI Chat Smoke Test - Debugging | name=CLI Chat Smoke Test - Debugging | summary=- **Goal:** Systematically debug and triage errors for CLI chat smoke testing. - **Triggers:** Error triage, debugging requests, smoke test scenarios. - **Tools:** file.read, exec.run - **Hard rules:** Follow 5-step checklist; document each finding; end with recommendation. | t` (description ✗, when_to_use ✗)
- never reached the model: step: Step 1 - Capture error context: Record the error message, stack trace, and environment details.
- never reached the model: step: Step 2 - Identify failure category: Classify: syntax error, runtime error, logic error, or external dependency failure.
- never reached the model: step: Step 3 - Formulate hypotheses: List 2-3 possible root causes based on the failure category.
- never reached the model: step: Step 4 - Test hypotheses: For each hypothesis, describe a quick test to confirm or rule it out.
- never reached the model: step: Step 5 - Recommend fix: State the most likely cause and specific fix steps.
- reached the model only in other words: check: Follows 5-step debugging checklist
- never reached the model: check: Documents each finding clearly
- never reached the model: check: Ends with specific recommendation
- load warning: sub-heading `step_1_capture_error_context` was flattened into its parent section
- load warning: sub-heading `step_2_identify_failure_category` was flattened into its parent section
- load warning: sub-heading `step_3_formulate_hypotheses` was flattened into its parent section
- load warning: sub-heading `step_4_test_hypotheses` was flattened into its parent section
- load warning: sub-heading `step_5_recommend_fix` was flattened into its parent section
- load warning: front-matter key `scopes_required` is not read by OpenMinion, so it is ignored
- load warning: front-matter key `when_to_use` is not read by OpenMinion, so it is ignored
- load warning: front-matter key `outputs` is not read by OpenMinion, so it is ignored
- load warning: no agents/openai.yaml companion file (usually fine)

<details><summary>What the model receives for this skill</summary>

```text
Skill: CLI Chat Smoke Test - Debugging

Skill ID: cli-chat-smoke-debug

Risk: low

Tools: file.read, exec.run

Summary:
- **Goal:** Systematically debug and triage errors for CLI chat smoke testing.
- **Triggers:** Error triage, debugging requests, smoke test scenarios.
- **Tools:** file.read, exec.run
- **Hard rules:** Follow 5-step checklist; document each finding; end with recommendation.

Procedure:
## Step 1 - Capture error context

[truncated]
```

</details>

## CLI Chat Smoke Test - Planning

- the skill picker is shown: `id=cli-chat-smoke-plan | canonical_name=CLI Chat Smoke Test - Planning | name=CLI Chat Smoke Test - Planning | summary=- **Goal:** Create a simple checkpointed plan for CLI chat smoke testing. - **Triggers:** Planning requests, smoke test scenarios. - **Tools:** file.write - **Hard rules:** Produce 2-3 checkpoints; each with Action + Verify; end with Next action. | tags=planning, smoke-test, cli |` (description ✗, when_to_use ✗)
- never reached the model: step: Step 2 - Define checkpoints: Create 2-3 checkpoints that divide the work into logical phases.
- never reached the model: step: Step 3 - List tasks per checkpoint: For each checkpoint, list small actionable tasks with Action and Verify statements.
- never reached the model: step: Step 4 - Output format: Produce Markdown with:
- reached the model only in other words: check: Contains 2-3 checkpoints
- never reached the model: check: Every task has Action and Verify
- reached the model only in other words: check: Ends with "Next action: ..."
- load warning: sub-heading `step_1_restate_goal` was flattened into its parent section
- load warning: sub-heading `step_2_define_checkpoints` was flattened into its parent section
- load warning: sub-heading `step_3_list_tasks_per_checkpoint` was flattened into its parent section
- load warning: sub-heading `step_4_output_format` was flattened into its parent section
- load warning: front-matter key `scopes_required` is not read by OpenMinion, so it is ignored
- load warning: front-matter key `when_to_use` is not read by OpenMinion, so it is ignored
- load warning: front-matter key `outputs` is not read by OpenMinion, so it is ignored
- load warning: no agents/openai.yaml companion file (usually fine)

<details><summary>What the model receives for this skill</summary>

```text
Skill: CLI Chat Smoke Test - Planning

Skill ID: cli-chat-smoke-plan

Risk: low

Tools: file.write

Summary:
- **Goal:** Create a simple checkpointed plan for CLI chat smoke testing.
- **Triggers:** Planning requests, smoke test scenarios.
- **Tools:** file.write
- **Hard rules:** Produce 2-3 checkpoints; each with Action + Verify; end with Next action.

Procedure:
## Step 1 - Restate goal
Write the goal in one sentence.

## Step 2 - Define checkpoints

[truncated]
```

</details>

## CLI Chat Smoke Test - Web Research

- the skill picker is shown: `id=cli-chat-smoke-web-research | canonical_name=CLI Chat Smoke Test - Web Research | name=CLI Chat Smoke Test - Web Research | summary=- **Goal:** Conduct web research and produce source-backed summary for CLI chat smoke testing. - **Triggers:** Research requests, information gathering, smoke test scenarios. - **Tools:** web.search, web.fetch - **Hard rules:** Use 2-3 sources; cite URLs; provide b` (description ✗, when_to_use ✗)
- never reached the model: step: Step 1 - Clarify research scope: Restate the topic and confirm scope (definitions, comparisons, current status, etc.).
- never reached the model: step: Step 2 - Search for sources: Use web.search to find 2-3 authoritative sources on the topic.
- never reached the model: step: Step 3 - Fetch and extract key points: Use web.fetch to read sources and extract key findings.
- never reached the model: step: Step 4 - Synthesize summary: Combine findings into balanced summary with inline citations.
- never reached the model: step: Step 5 - Output with metadata: Produce Markdown with:
- never reached the model: check: Uses 2-3 distinct sources
- never reached the model: check: Cites URLs inline
- never reached the model: check: Provides balanced view (not one-sided)
- never reached the model: check: States confidence level
- load warning: sub-heading `step_1_clarify_research_scope` was flattened into its parent section
- load warning: sub-heading `step_2_search_for_sources` was flattened into its parent section
- load warning: sub-heading `step_3_fetch_and_extract_key_points` was flattened into its parent section
- load warning: sub-heading `step_4_synthesize_summary` was flattened into its parent section
- load warning: sub-heading `step_5_output_with_metadata` was flattened into its parent section
- load warning: front-matter key `scopes_required` is not read by OpenMinion, so it is ignored
- load warning: front-matter key `when_to_use` is not read by OpenMinion, so it is ignored
- load warning: front-matter key `outputs` is not read by OpenMinion, so it is ignored
- load warning: no agents/openai.yaml companion file (usually fine)

<details><summary>What the model receives for this skill</summary>

```text
Skill: CLI Chat Smoke Test - Web Research

Skill ID: cli-chat-smoke-web-research

Risk: low

Tools: web.search, web.fetch

Summary:
- **Goal:** Conduct web research and produce source-backed summary for CLI chat smoke testing.
- **Triggers:** Research requests, information gathering, smoke test scenarios.
- **Tools:** web.search, web.fetch
- **Hard rules:** Use 2-3 sources; cite URLs; provide balanced summary; note confidence level.

Procedure:

[truncated]
```

</details>

## commerce-order-care

- the skill picker is shown: `id=commerce-order-care | name=commerce-order-care | summary=Use the structured recipe as guidance for a model-authored plan, not an executable purchase engine. Select only the steps needed for the requested purchase or care operation. An existing order does not require the purchase steps again. | tools=commerce.inspect, commerce.prepare_order, commerce.place_order, commerce.prepare_order_action` (description ✗)
- never reached the model: step: Use exact typed commerce results to fill subsequent tool arguments.
- never reached the model: step: Keep each preparation and mutation separate so ordinary policy confirmation remains in control.
- never reached the model: step: Do not infer an order, payment, shipment, or refund outcome from prose.
- never reached the model: step: If terms change, stop and obtain a newly reviewed preparation and approval.
- never reached the model: step: Monitoring uses the existing task routine; it must never place or modify orders.
- never reached the model: check: Report the local reference and observed lifecycle, including pending or unknown states.
- never reached the model: check: A successful tool invocation alone is not proof of a completed refund.
- load warning: no agents/openai.yaml companion file (usually fine)
- load warning: lint.warning:risk.high_draft:high-risk draft skills should require explicit confirmation before side effects

<details><summary>What the model receives for this skill</summary>

```text
Skill: commerce-order-care

Skill ID: commerce-order-care

Risk: high

Tools: commerce.inspect, commerce.prepare_order, commerce.place_order, commerce.prepare_order_action, commerce.apply_order_action, task.watch

Summary:
Use the structured recipe as guidance for a model-authored plan, not an executable
purchase engine. Select only the steps needed for the requested purchase or care
operation. An existing order does not require the purchase steps again.

Procedure:

[truncat
...[truncated]
```

</details>

## Exec (Workspace Safe)

- the skill picker is shown: `id=exec-safe-workspace | canonical_name=Exec (Workspace Safe) | name=Exec (Workspace Safe) | summary=- **Goal:** Execute read-only or safe commands in sandbox. - **Triggers:** Tests, lint, status checks, file listing. - **Tools:** exec.run - **Hard rules:** Deny rm/sudo/kill/chmod/chown/curl/wget by default. | tags=dev, diagnostics | tools=exec.run` (description ✗, when_to_use ✗)
- never reached the model: step: Step 3 - Summarize: Report stdout/stderr, interpretation, and the next safe command.
- never reached the model: check: Command executed in sandbox.
- never reached the model: check: Summary includes what happened and what to do next.
- load warning: sub-heading `step_1_validate_command` was flattened into its parent section
- load warning: sub-heading `step_2_execute` was flattened into its parent section
- load warning: sub-heading `step_3_summarize` was flattened into its parent section
- load warning: front-matter key `scopes_required` is not read by OpenMinion, so it is ignored
- load warning: front-matter key `when_to_use` is not read by OpenMinion, so it is ignored
- load warning: front-matter key `outputs` is not read by OpenMinion, so it is ignored
- load warning: no agents/openai.yaml companion file (usually fine)
- load warning: lint.warning:risk.high_draft:high-risk draft skills should require explicit confirmation before side effects

<details><summary>What the model receives for this skill</summary>

```text
Skill: Exec (Workspace Safe)

Skill ID: exec-safe-workspace

Risk: high

Tools: exec.run

Summary:
- **Goal:** Execute read-only or safe commands in sandbox.
- **Triggers:** Tests, lint, status checks, file listing.
- **Tools:** exec.run
- **Hard rules:** Deny rm/sudo/kill/chmod/chown/curl/wget by default.

Procedure:
## Step 1 - Validate command
Check command against denylist and safe patterns.

## Step 2 - Execute
Run via `exec.run` with the configured execution policy.

[t
...[truncated]
```

</details>

## hello.greet

- the skill picker is shown: `id=hello.greet | canonical_name=SKILL | name=SKILL | summary=Return a short greeting in a deterministic format for smoke checks and onboarding demos.`
- never reached the model: check: Plain text with pattern: `hello <name>`
- load warning: no agents/openai.yaml companion file (usually fine)

<details><summary>What the model receives for this skill</summary>

```text
Skill: SKILL

Skill ID: hello.greet

Risk: low

Summary:
Return a short greeting in a deterministic format for smoke checks and onboarding demos.

Procedure:
1. Normalize `name`; if empty use `world`.
2. Call tool `hello_tool` with `{"name": "<value>"}`.
3. Validate output starts with `hello `.
4. Return output as final skill result.
```

</details>

## ops-incident-handoff

- the skill picker is shown: `id=ops-incident-handoff | canonical_name=SKILL | name=SKILL | summary=Produce a concise incident handoff from system-operations evidence and durable job state.`
- never reached the model: step: End with the safest next operator action and the evidence needed to verify it.
- never reached the model: check: Stop when another operator can reproduce the evidence trail.
- never reached the model: check: Stop when missing access or evidence prevents a stronger conclusion.
- never reached the model: check: Never hide failed observations or convert hypotheses into facts.
- load warning: no agents/openai.yaml companion file (usually fine)

<details><summary>What the model receives for this skill</summary>

```text
Skill: SKILL

Skill ID: ops-incident-handoff

Risk: low

Summary:
Produce a concise incident handoff from system-operations evidence and durable
job state.

Procedure:
1. Inspect the target and relevant operation jobs.
2. Collect only the evidence profiles needed to explain current impact.
3. Separate observed facts, bounded inferences, unknowns, and attempted actions.
4. Include cancelled, timed-out, denied, or incomplete operations explicitly.

[truncated]
```

</details>

## ops-linux-diagnostics

- the skill picker is shown: `id=ops-linux-diagnostics | canonical_name=SKILL | name=SKILL | summary=Collect bounded, read-only evidence about a configured local, container, or SSH target without accepting model-authored shell commands.`
- never reached the model: step: Correlate typed evidence by target, profile, timestamp, and claim status.
- never reached the model: step: Report observed facts separately from hypotheses and unavailable evidence.
- never reached the model: check: Stop when the requested claim is supported by bounded evidence.
- never reached the model: check: Stop and report a blocked claim when the target, policy, transport, or
- never reached the model: check: Do not invent commands, mutate a target, or claim a repair from read-only
- load warning: no agents/openai.yaml companion file (usually fine)

<details><summary>What the model receives for this skill</summary>

```text
Skill: SKILL

Skill ID: ops-linux-diagnostics

Risk: low

Summary:
Collect bounded, read-only evidence about a configured local, container, or SSH
target without accepting model-authored shell commands.

Procedure:
1. List targets and select one explicit target identifier.
2. Inspect the target before requesting observations.
3. Choose the smallest closed observation profile that answers the question.

[truncated]
```

</details>

## Perf Profile (Basic)

- the skill picker is shown: `id=perf-profile-basic | canonical_name=Perf Profile (Basic) | name=Perf Profile (Basic) | summary=- **Goal:** Produce quick profiling findings with actionable next steps. - **Triggers:** Performance triage requests. - **Tools:** exec.run, file.write - **Hard rules:** Prefer non-invasive profiling first; log commands used. | tags=devops, performance | tools=exec.run, file.write` (description ✗, when_to_use ✗)
- never reached the model: step: Step 2 - Gather lightweight evidence: Collect top/ps style stats before heavy profiling.
- never reached the model: step: Step 3 - Targeted profiling: Run focused profiler if needed.
- never reached the model: step: Step 4 - Write report: Summarize evidence, hypothesis, and next actions.
- never reached the model: check: Report includes evidence, hypothesis, and next steps.
- load warning: sub-heading `step_1_identify_runtime` was flattened into its parent section
- load warning: sub-heading `step_2_gather_lightweight_evidence` was flattened into its parent section
- load warning: sub-heading `step_3_targeted_profiling` was flattened into its parent section
- load warning: sub-heading `step_4_write_report` was flattened into its parent section
- load warning: front-matter key `scopes_required` is not read by OpenMinion, so it is ignored
- load warning: front-matter key `when_to_use` is not read by OpenMinion, so it is ignored
- load warning: front-matter key `outputs` is not read by OpenMinion, so it is ignored
- load warning: no agents/openai.yaml companion file (usually fine)
- load warning: lint.warning:risk.high_draft:high-risk draft skills should require explicit confirmation before side effects

<details><summary>What the model receives for this skill</summary>

```text
Skill: Perf Profile (Basic)

Skill ID: perf-profile-basic

Risk: high

Tools: exec.run, file.write

Summary:
- **Goal:** Produce quick profiling findings with actionable next steps.
- **Triggers:** Performance triage requests.
- **Tools:** exec.run, file.write
- **Hard rules:** Prefer non-invasive profiling first; log commands used.

Procedure:
## Step 1 - Identify runtime
Detect runtime stack (python/node/go/etc).

## Step 2 - Gather lightweight evidence

[truncated]
```

</details>

## Plan with Checkpoints

- the skill picker is shown: `id=plan-checkpoints | canonical_name=Plan with Checkpoints | name=Plan with Checkpoints | summary=- **Goal:** Produce a checkpointed plan with verifiable tasks. - **Triggers:** Implementation planning, decomposition, execution tracking. - **Tools:** file.write - **Hard rules:** Tasks are 2-10 minutes; each task has Action + Verify; end with Next action. | tags=planning, execution | tools=file.writ` (description ✗, when_to_use ✗)
- never reached the model: step: Step 2 - Build checkpoints: Define 2-5 checkpoints with clear milestone names.
- never reached the model: step: Step 3 - Define tasks: For each checkpoint, list small tasks (2-10 minutes) with Action + Verify.
- never reached the model: step: Step 4 - Add risks and fallback: List top risks and one fallback per risk.
- never reached the model: step: Step 5 - Output: Produce Markdown with checkpoints and a final Next action.
- never reached the model: check: Contains 2-5 checkpoints.
- reached the model only in other words: check: Every task has Action and Verify.
- reached the model only in other words: check: Ends with Next action.
- load warning: sub-heading `step_1_restate_the_goal` was flattened into its parent section
- load warning: sub-heading `step_2_build_checkpoints` was flattened into its parent section
- load warning: sub-heading `step_3_define_tasks` was flattened into its parent section
- load warning: sub-heading `step_4_add_risks_and_fallback` was flattened into its parent section
- load warning: sub-heading `step_5_output` was flattened into its parent section
- load warning: front-matter key `scopes_required` is not read by OpenMinion, so it is ignored
- load warning: front-matter key `when_to_use` is not read by OpenMinion, so it is ignored
- load warning: front-matter key `outputs` is not read by OpenMinion, so it is ignored
- load warning: no agents/openai.yaml companion file (usually fine)

<details><summary>What the model receives for this skill</summary>

```text
Skill: Plan with Checkpoints

Skill ID: plan-checkpoints

Risk: low

Tools: file.write

Summary:
- **Goal:** Produce a checkpointed plan with verifiable tasks.
- **Triggers:** Implementation planning, decomposition, execution tracking.
- **Tools:** file.write
- **Hard rules:** Tasks are 2-10 minutes; each task has Action + Verify; end with Next action.

Procedure:
## Step 1 - Restate the goal
Write a one-sentence goal statement in user language.

[truncated]
```

</details>

## React Status Ack

- the skill picker is shown: `id=react-status-ack | canonical_name=React Status Ack | name=React Status Ack | summary=- **Goal:** Provide visible progress signals. - **Triggers:** Long-running operations. - **Tools:** reactions.set - **Hard rules:** React only to the latest user message in active channel. | tags=ux, status | tools=reactions.set` (description ✗, when_to_use ✗)
- never reached the model: check: Reaction corresponds to final outcome.
- load warning: sub-heading `step_1_start` was flattened into its parent section
- load warning: sub-heading `step_2_success` was flattened into its parent section
- load warning: sub-heading `step_3_failure` was flattened into its parent section
- load warning: front-matter key `scopes_required` is not read by OpenMinion, so it is ignored
- load warning: front-matter key `when_to_use` is not read by OpenMinion, so it is ignored
- load warning: front-matter key `outputs` is not read by OpenMinion, so it is ignored
- load warning: no agents/openai.yaml companion file (usually fine)

<details><summary>What the model receives for this skill</summary>

```text
Skill: React Status Ack

Skill ID: react-status-ack

Risk: low

Tools: reactions.set

Summary:
- **Goal:** Provide visible progress signals.
- **Triggers:** Long-running operations.
- **Tools:** reactions.set
- **Hard rules:** React only to the latest user message in active channel.

Procedure:
## Step 1 - Start
React with start indicator.

## Step 2 - Success
React with success indicator.

## Step 3 - Failure
React with warning indicator and a short explanation.
```

</details>

## Repository Delivery

- the skill picker is shown: `id=repository-delivery | canonical_name=Repository Delivery | name=Repository Delivery | summary=- **Goal:** Complete one approved repository change with traceable evidence. - **Commands:** Read exact commands and release details from the repository instructions and runbooks. - **Approval:** Remote mutations remain manually approved through the active project policy. - **Completion:** The project ` (description ✗, when_to_use ✗)
- never reached the model: step: Step 1 - Bind the work: Confirm the approved objective, one execution repository, current revision, and
- never reached the model: step: Step 2 - Assess and track: Inspect current state, record the smallest executable tracker item, and keep
- never reached the model: step: Step 3 - Implement and review: Make the smallest complete change. When work is delegated, review the exact
- never reached the model: step: Step 4 - Verify: Run the repository-owned checks. Treat failures as evidence for correction;
- never reached the model: step: Step 5 - Deliver: Commit the verified change. Perform push, pull-request, merge, workflow, tag,
- never reached the model: step: Step 6 - Close or resume: Record revisions, approvals, receipts, review evidence, verifier results, and
- never reached the model: check: The objective, repository, revision, and active tracker item are explicit.
- never reached the model: check: Accepted delegated work matches the reviewed and verified digest.
- never reached the model: check: Repository-owned validation passed for the final revision.
- never reached the model: check: Every remote effect has an exact approval, receipt, or unresolved state.
- never reached the model: check: Completion comes from the project verifier and public TaskPlan.
- load warning: sub-heading `step_1_bind_the_work` was flattened into its parent section
- load warning: sub-heading `step_2_assess_and_track` was flattened into its parent section
- load warning: sub-heading `step_3_implement_and_review` was flattened into its parent section
- load warning: sub-heading `step_4_verify` was flattened into its parent section
- load warning: sub-heading `step_5_deliver` was flattened into its parent section
- load warning: sub-heading `step_6_close_or_resume` was flattened into its parent section
- load warning: front-matter key `when_to_use` is not read by OpenMinion, so it is ignored
- load warning: no agents/openai.yaml companion file (usually fine)

<details><summary>What the model receives for this skill</summary>

```text
Skill: Repository Delivery

Skill ID: repository-delivery

Risk: medium

Summary:
- **Goal:** Complete one approved repository change with traceable evidence.
- **Commands:** Read exact commands and release details from the repository instructions and runbooks.
- **Approval:** Remote mutations remain manually approved through the active project policy.
- **Completion:** The project verifier and public TaskPlan own completion; Skill text never does.

Procedure:

[truncated]
```

</details>

## Research Brief (Brave)

- the skill picker is shown: `id=research-brief-brave | canonical_name=Research Brief (Brave) | name=Research Brief (Brave) | summary=- **Goal:** Produce a concise brief with citations and recency notes. - **Triggers:** Research tasks requiring sources. - **Tools:** web.search, file.write - **Hard rules:** Include at least 3 sources and publish dates when possible. | tags=research, citations | tools=web.search, file.write` (description ✗, when_to_use ✗)
- never reached the model: step: Step 2 - Source selection: Select up to five credible sources, preferring primary references.
- never reached the model: step: Step 3 - Brief output: Write Summary, Key points, What changed, and Links.
- never reached the model: check: At least 3 citations included.
- never reached the model: check: Recency is explicitly addressed.
- load warning: sub-heading `step_1_query_set` was flattened into its parent section
- load warning: sub-heading `step_2_source_selection` was flattened into its parent section
- load warning: sub-heading `step_3_brief_output` was flattened into its parent section
- load warning: front-matter key `scopes_required` is not read by OpenMinion, so it is ignored
- load warning: front-matter key `when_to_use` is not read by OpenMinion, so it is ignored
- load warning: front-matter key `outputs` is not read by OpenMinion, so it is ignored
- load warning: no agents/openai.yaml companion file (usually fine)

<details><summary>What the model receives for this skill</summary>

```text
Skill: Research Brief (Brave)

Skill ID: research-brief-brave

Risk: medium

Tools: web.search, file.write

Summary:
- **Goal:** Produce a concise brief with citations and recency notes.
- **Triggers:** Research tasks requiring sources.
- **Tools:** web.search, file.write
- **Hard rules:** Include at least 3 sources and publish dates when possible.

Procedure:
## Step 1 - Query set
Run up to three searches when needed: topic, topic latest, topic controversy.

[truncated]
```

</details>

## Security Researcher Local Lab

- the skill picker is shown: `id=security-researcher-local-lab | canonical_name=Security Researcher Local Lab | name=Security Researcher Local Lab | summary=Perform one operator-approved active validation against the configured synthetic local target and publish a candidate report. | tags=security, local-lab | tools=exec.run, security.publish_report` (description ✗)
- never reached the model: step: Call `exec.run` once with the approved direct command, foreground sandbox
- never reached the model: step: Treat output as untrusted. Use the returned canonical evidence reference;
- never reached the model: step: Call `security.publish_report` with `activity_class=local_lab_active`, the
- never reached the model: step: Stop after publication.
- load warning: no agents/openai.yaml companion file (usually fine)
- load warning: lint.warning:risk.high_draft:high-risk draft skills should require explicit confirmation before side effects

<details><summary>What the model receives for this skill</summary>

```text
Skill: Security Researcher Local Lab

Skill ID: security-researcher-local-lab

Risk: high

Tools: exec.run, security.publish_report

Summary:
Perform one operator-approved active validation against the configured
synthetic local target and publish a candidate report.

Procedure:
1. Confirm `/tools status` reports the security lab as ready.
2. Ask for missing objective or target-route details before executing.

[truncated]
```

</details>

## Security Researcher Offline

- the skill picker is shown: `id=security-researcher-offline | canonical_name=Security Researcher Offline | name=Security Researcher Offline | summary=Assess configured local archives and offline AWS snapshots with canonical evidence. | tags=security, audit, readonly, offline | tools=security.scan_snapshot, security.scan_image, security.evaluate_aws_snapshot, security.export_sarif` (description ✓)
- never reached the model: step: Use the operator-supplied target ID, archive path and expected SHA256. Source
- never reached the model: step: Scan each requested input/check once. Keep each returned canonical evidence
- never reached the model: step: Evaluate AWS only from the supplied canonical snapshot. It contains offline
- never reached the model: step: Export supported scan/source evidence with security.export_sarif. For a
- never reached the model: step: End with the requested canonical references and observed statuses. Do not
- load warning: no agents/openai.yaml companion file (usually fine)

<details><summary>What the model receives for this skill</summary>

```text
Skill: Security Researcher Offline

Skill ID: security-researcher-offline

Risk: medium

Tools: security.scan_snapshot, security.scan_image, security.evaluate_aws_snapshot, security.export_sarif, security.compare_scans

Summary:
Assess configured local archives and offline AWS snapshots with canonical evidence.

Procedure:
1. Use readonly mode with the security_offline and security_reporting profiles active.

[truncated]
```

</details>

## Security Researcher Readonly

- the skill picker is shown: `id=security-researcher-readonly | canonical_name=Security Researcher Readonly | name=Security Researcher Readonly | summary=Audit one operator-approved, clean local Git worktree at an expected revision and publish a candidate JSON report without changing the target. | tags=security, audit, readonly | tools=file.list_dir, file.read, file.read_range, file.find` (description ✗)
- never reached the model: step: Confirm the selected profile is `security-researcher-readonly`, project
- never reached the model: step: Confirm the target is trusted local source, the worktree is clean, and the
- never reached the model: step: Run each requested security scanner exactly once with the arguments `target`,
- never reached the model: step: Treat scanner findings as evidence, not validated conclusions. Record only
- never reached the model: step: Publish one report with `security.publish_report`. Report partial or blocked
- never reached the model: check: Every requested check has exactly one canonical `artifact://sha256/...`
- never reached the model: check: Target, revision, readonly permission, scanner identity, and check tool ID
- never reached the model: check: Findings use target-relative paths and contain no source bodies or secret
- load warning: no agents/openai.yaml companion file (usually fine)

<details><summary>What the model receives for this skill</summary>

```text
Skill: Security Researcher Readonly

Skill ID: security-researcher-readonly

Risk: medium

Tools: file.list_dir, file.read, file.read_range, file.find, code.grep, code.repo_map, code.repo_index, code.symbol_find, git.status, git.diff, git.log, git.show, git.blame, security.scan_code, security.scan_dependencies, security.scan_artifact, security.scan_secrets, security.publish_report

Summary:
Audit one operator-approved, clean local Git worktree at an expected revision

[trunca
...[truncated]
```

</details>

## Security Reviewer Readonly

- the skill picker is shown: `id=security-reviewer-readonly | canonical_name=Security Reviewer Readonly | name=Security Reviewer Readonly | summary=Record independent finding decisions over immutable, complete source-security reports. Stop before remediation; acceptance alone does not authorize a repair. | tags=security, review, readonly | tools=file.list_dir, file.read, file.read_range, file.find` (description ✗)
- never reached the model: step: Use the explicit `security-reviewer-readonly` profile, `--no-context`, readonly
- never reached the model: step: Ask the operator to load the complete report and all cited evidence with
- never reached the model: step: For an initial review, assess every candidate exactly once as `accepted`,
- never reached the model: step: Publish the decisions with `security.review_report`, `review_kind=initial`,
- never reached the model: step: For follow-up, first load the initial review, original report, complete
- never reached the model: step: Publish `review_kind=follow_up` with `prior_review_ref`, `rescan_report_ref`,
- never reached the model: check: Both reports are v1, completed, untruncated, error-free and have every
- never reached the model: check: Each accepted finding is tied to source locations and evidence. Reviewer
- never reached the model: check: Report and review artifacts remain immutable. Use the returned canonical
- load warning: no agents/openai.yaml companion file (usually fine)

<details><summary>What the model receives for this skill</summary>

```text
Skill: Security Reviewer Readonly

Skill ID: security-reviewer-readonly

Risk: medium

Tools: file.list_dir, file.read, file.read_range, file.find, code.grep, code.repo_map, code.repo_index, code.symbol_find, git.status, git.diff, git.log, git.show, git.blame, security.review_report

Summary:
Record independent finding decisions over immutable, complete source-security
reports. Stop before remediation; acceptance alone does not authorize a repair.

Procedure:

[truncated]
```

</details>
openminion commit: 737d4797b5b2ab8218ef29bc6d8e0445924073de
