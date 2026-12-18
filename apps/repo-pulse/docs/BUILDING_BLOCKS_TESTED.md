# Building blocks tested
- Agent(instructions, tools=[get_pulse, submit_brief], forced_tools=["get_pulse"], session_id)
- @tool(min_scope="READ_ONLY", idempotent=True) x2
- ProviderError / TurnTimeoutError mapped to stderr + exit 1
- openminion config init --provider echo (wiring verified end-to-end)
- GitHub public REST API, unauthenticated (60 req/h): repo meta, issues, closed PRs, latest release
