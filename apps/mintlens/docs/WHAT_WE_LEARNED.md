# What We Learned

1. Simulation sender identity decides what a probe can see: identity-gated free mints revert from any plain address, so report "not detected", never "does not exist".
2. Tool scope annotations are load-bearing: a bare `@tool` is treated as a write and ends non-interactive runs at a confirmation prompt.
3. `session_id` alone does not resume history across processes; an explicit stable `thread_id` does.
4. Freshness verification shapes tool design: structured dicts stamped `observed_at` are required for time-sensitive answers.
5. Host environment can break the SDK HTTP stack: bracketed IPv6 in `NO_PROXY` crashes provider transport (issue #686, fix PR #687 upstream).
