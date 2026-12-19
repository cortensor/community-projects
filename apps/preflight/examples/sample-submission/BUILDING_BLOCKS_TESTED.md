# Building Blocks Tested

- `Agent` execution: one turn per digest run.
- `@tool` with `min_scope="READ_ONLY"`: the `read_links` tool.
- Sessions: reused session id `digest-minion`.
- Structured output: tried `output_type`, removed because the model added a prefix.

## What did not work

- The closure gate failed once with "closure judgment unavailable" and we retried once.
