# Probe run

openminion **0.1.24**, Python 3.12.16, generated 2026-12-03T08:20:32Z — 5 confirmed-bug, 3 improvement, 2 pass.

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
- note: Without default_channel every SDK turn is rejected before the model is called, even though channel_authenticity.mode defaults to 'warn'. A warn mode should let the turn proceed with a warning; here it raises. Tracked upstream as openminion/openminion#874; fixed in 0.1.25 by PR #864 (default_channel now falls back to 'console'), which this probe passes.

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

## P07 — The runtime injects task_update but @tool's args model forbids it
- block: tools / task contract
- verdict: **improvement**
- expected: the injected key never costs a builder a tool call, and the contract is stated once
- observed: `args model: ValidationError: task_update | real turn: tool ran | declared: refused before any model call: default: The selected tool uses the reserved entry argument task_update. Its schema must be adjusted before th`
- note: The entry contract tells the model to include `task_update` in the tool arguments, while @tool builds its args model with extra='forbid' and the runtime refuses a tool that declares the key ('The selected tool uses the reserved entry argument task_update'). Measured consequence: the runtime repairs the payload before dispatch, so a valid task_update does NOT stop the tool from running; a direct handler call with the key does raise. The cost is diagnoseability, not a lost call: the schema the model sees, the instruction it is given, and the reserved-argument guard disagree, and the error text does not say which layer rejected the key. This project strips the key in its own tool factory (sdk_tools.permissive_tool) as defence in depth, not as a required workaround.

## P08 — forced_tools narrows the entry request to the forced tool
- block: tools
- verdict: **improvement**
- expected: the forced tool is guaranteed without hiding the rest of the toolset
- observed: `tools per call: [['alpha_tool'], ['submit_output'], ['submit_output'], ['alpha_tool', 'beta_tool'], ['alpha_tool', 'beta_tool'], ['submit_output'], ['submit_output']]; full set after the tool result: True`
- note: Documented as 'makes the first call a tool'. Measured: the entry request carries only the forced tool (with seven registered tools, one is sent), and the call after the tool result carries the full set again — so a model can still look things up, but it cannot choose a different tool on the entry call (for example to fetch detail before submitting). We do not force a tool in production and put the instruction in the prompt instead; the narrowing is worth documenting, not a defect on its own.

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
- note: With the same tool call, omitting task_update stores the decision, a valid task_update stores it, and a task_update whose user_quote does not match the latest user message makes the runtime answer 'I could not safely update the task conditions' and the tool never runs. The model cannot know which quote validation applies, so this is a silent failure for builders; it is the user-visible form of the same root cause as upstream #719, reproduced here on 0.1.22, 0.1.24 and 0.1.25. Suggested fix: validate task_update after the tool result, or downgrade a bad optional update to a warning.
