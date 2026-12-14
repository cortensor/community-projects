# Building Blocks Tested

Agent facade (`Agent` + `@tool`), tool policy annotations (`min_scope`/`idempotent`), pluggable provider configuration (echo + OpenAI-compatible slots), explicit `thread_id` sessions and cross-process memory, freshness verification of tool outputs, runtime timeout configuration, CLI (`config init`, `run`, `--version`), `APIRuntime.run_turn`, `forced_tools` routing.

Full detail: FINDINGS.md (13 numbered findings), including the NO_PROXY bracketed-IPv6 crash filed upstream as https://github.com/openminion/openminion/issues/686 with fix PR https://github.com/openminion/openminion/pull/687.
