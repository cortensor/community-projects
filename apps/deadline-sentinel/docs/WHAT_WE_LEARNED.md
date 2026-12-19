# What we learned

- Forced tool calls are the right primitive for "numbers first, narration
  second" agents. One line (`forced_tools`) removed a whole class of
  hallucinated-deadline risk.
- The permission model reads well: READ_ONLY vs write vs dangerous maps
  cleanly onto real app actions, and the approval callback is easy to wire
  into a CLI flag.
- Provider neutrality is real: the same file ran against a local Ollama
  model and an OpenAI-compatible endpoint with config-only changes.
- Asks: (1) surface proxy/environment parse errors distinctly from provider
  errors — `Invalid port: ':1]'` cost us real debugging time; (2) a
  documented `approval_callback` signature in the SDK examples (we had to
  read the decorator docstring); (3) session/todo persistence should
  preserve LRU order across reopen (see Building Blocks note).
