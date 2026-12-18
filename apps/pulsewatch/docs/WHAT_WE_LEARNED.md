# What we learned

Full detail is in BUILDING_BLOCKS_TESTED.md. The short version:

- Small local models are not interchangeable: qwen2.5:1.5b answered from
  memory instead of calling tools (invented prices, verified three ways),
  while qwen2.5:3b tool-called correctly. A "does this model actually emit
  tool calls" probe should be part of SDK setup.
- Custom tools default to unknown-reversibility writes, so a headless run
  stalls on an approval prompt until read tools declare
  `min_scope="READ_ONLY"`. That default is safe but needs a louder warning.
- Default context (4096) truncates OpenMinion's ~5.4k-token prompt with
  Ollama; `OLLAMA_CONTEXT_LENGTH=16384` was required. The SDK could detect
  and warn about this instead of failing silently.
- Durable sessions and thread continuation worked as documented across
  processes, which is what makes the daily-brief memory loop possible.
