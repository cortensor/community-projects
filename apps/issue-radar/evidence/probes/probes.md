# Probe run

## P01 — Runtime posture, capabilities and tool inventory are inspectable offline
- block: diagnostics
- verdict: **pass**
- expected: all three reports return structured data without a provider call
- observed: `posture_keys=9 capabilities=7 tools=106`
- note: Diagnostics are available without a model call, which is what makes the probe suite cheap. posture/capability payload shapes are undocumented; the inventory rows use different key names across versions.

## P02 — SDK turns need default_channel even in warn mode
- block: security / channel authenticity
- verdict: **confirmed-bug**
- expected: mode=warn records a warning and the turn proceeds
- observed: `RuntimeError: inbound authenticity denied (reason=invalid_channel, mode=warn)`
- note: Without default_channel every SDK turn is rejected before the model is called, even though channel_authenticity.mode defaults to 'warn'. A warn mode should let the turn proceed with a warning; here it raises. Tracked upstream as openminion/openminion#874.

## P03 — A failed turn binds the session to an empty channel for good
- block: sessions
- verdict: **confirmed-bug**
- expected: after fixing the config, the same session id should run normally
- observed: `first=RuntimeError: inbound authenticity denied (reason=invalid_channel, mode=warn)
second=ValueError: Session 'poisoned-session' belongs to channel '', not 'console'`
- note: The first rejected turn still persists a session row with channel ''; once default_channel is set, resolving that session raises 'Session ... belongs to channel '', not console'. Operators must invent a new session id, losing the promised continuity. Suggested fix: do not persist the session until channel resolution succeeds, or allow an explicit channel migration.

## P04 — Two different @tool functions may share one name in a single Agent
- block: tools
- verdict: **confirmed-bug**
- expected: Agent raises at construction and names the collision
- observed: `Agent accepted two different functions with the same tool name`
- note: Silent shadowing: whichever tool registers last wins, and the model sees one description while a different function may run. A constructor-time check with the conflicting names in the message would prevent this class of bug. Tracked upstream as openminion/openminion#918.

## P05 — forced_tools accepts names that are not registered
- block: tools
- verdict: **improvement**
- expected: construction fails fast when forced_tools names an unavailable tool
- observed: `Agent construction and enter accepted an unregistered forced tool`
- note: The typo is only discovered at run time (or silently ignored, depending on the provider), which turns a configuration mistake into an ungrounded answer.

## P06 — Nested Pydantic models survive @tool schema generation
- block: tools
- verdict: **pass**
- expected: decision object carries its own $defs and required fields
- observed: `top-level keys=['$defs', 'description', 'properties', 'required', 'title', 'type']; decisions item=#/$defs/TriageDecision; $defs=True`
- note: Nested models are inlined through $defs. Providers that only accept a flat JSON schema (or GBNF-constrained servers) need an explicit conversion step; the SDK does not document that requirement.

## P07 — The runtime's task_update contract collides with @tool extra='forbid'
- block: tools / task contract
- verdict: **confirmed-bug**
- expected: a tool call carrying task_update is accepted (or the key is stripped before validation)
- observed: `@tool: ValidationError: 1 validation error for plain_probe_toolArgs | permissive_tool validates after stripping task_update`
- note: The injected tool-calling contract tells the model to include `task_update` in the tool arguments. @tool builds its args model with extra='forbid', so that same call fails validation, the tool never runs, and the turn can loop. Observed live: the model produced a correct submit_triage call plus task_update and the store stayed empty (evidence/requests/req-003.resp.json). Declaring task_update is refused by the runtime as a reserved argument. Fix: strip runtime control keys before args validation, as brain/tools/executor/arguments.py already does for command-style calls. This project works around it with sdk_tools.permissive_tool.

## P08 — forced_tools silently removes every other tool from the request
- block: tools
- verdict: **confirmed-bug**
- expected: forced_tools guarantees the first call; the rest stay available
- observed: `tools per call: [['alpha_tool'], ['submit_output'], ['submit_output']]`
- note: `forced_tools` is documented as making the first demo exercise a tool. In practice it also shortlists the request: with seven registered tools and one forced, the provider receives a single tool. A model that needs a lookup tool after the forced call cannot use it, which looks like the model ignoring instructions. Workaround: do not force a tool in production; put the instruction in the prompt instead.

## P09 — output_type schema is not described to the model
- block: structured output
- verdict: **confirmed-bug**
- expected: the generated JSON schema (or its field list) appears in the prompt
- observed: `schema field names present in prompt: False`
- note: Agent(output_type=Model) enforces validation after the fact but never tells the model which fields to produce; the request carries no response_format or schema text. Unless the prompt spells the schema out (this project does), validation fails on the first try. Tracked upstream as openminion/openminion#853.

## P10 — An invalid optional task_update discards the whole tool call
- block: tools / task contract
- verdict: **confirmed-bug**
- expected: an invalid optional argument should be ignored or reported, not hide the tool result
- observed: `omitted=True valid=True invalid=False`
- note: With the same tool call, omitting task_update stores the decision, a valid task_update stores it, and a task_update whose user_quote does not match the latest user message makes the runtime answer 'I could not safely update the task conditions' and the tool never runs. The model cannot know which quote validation applies, so this is a silent failure for builders. Suggested fix: validate task_update after the tool result, or downgrade a bad optional update to a warning.
