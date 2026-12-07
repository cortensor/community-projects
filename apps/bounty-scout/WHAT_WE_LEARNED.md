# What We Learned

Feedback for the OpenMinion team, from building Bounty Scout for
Cortensor Hackathon #5.

- Provider failures surface in two ways: an error-text reply
  ("openminion: The configured model provider failed...") or an
  `AgentOutputValidationError` when the error text can't coerce to the
  `output_type`. Client code should handle both and back off. A single,
  documented failure mode (or a typed provider-error exception) would make
  this much easier to handle correctly.
- The SDK's httpx transport fails on IPv6 entries in `no_proxy`
  (`InvalidURL: Invalid port: ':1]'`). Clearing `no_proxy`/`NO_PROXY` fixed it.
  Worth handling or documenting in the SDK.
- Free-tier hosted endpoints (1 req / 30s) make multi-turn tool loops slow;
  a client-side retry with 35s backoff was enough for this demo. A built-in
  retry/backoff option on the agent run would help every free-tier user.
- Small quality-of-life note: the `--provider` echo of the *effective* base URL
  in `openminion config show` already exists and helped debugging a lot.
