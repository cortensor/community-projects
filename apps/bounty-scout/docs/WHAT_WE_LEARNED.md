# What We Learned
1. Echo mode should say "tools are not executed in echo mode" — silent echo of the prompt looks like a broken agent.
2. `forced_tools` semantics vs policy are well documented; keep that.
3. A one-command `openminion scaffold` example with a real tool + structured output would cut setup time.
4. Deadline/prize extraction belongs in deterministic tools, ranking in the model — OpenMinion's tool scoping (`READ_ONLY`, idempotent) made that split natural.
5. Cold-start latency (~20s first run) matters for demo videos; a `--warm` or daemon note in quickstart would help.
6. Provider HTTP client chokes on IPv6 entries in `no_proxy` (`InvalidURL: Invalid port: ':1]'`) — unsetting `no_proxy`/`NO_PROXY` fixed it. Sanitizing proxy env or a clearer error would save first-run debugging.
