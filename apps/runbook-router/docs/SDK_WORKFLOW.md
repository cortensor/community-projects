# SDK workflow — one turn, step by step

This is the exact flow of `runbook-router ask --provider sdk`, with the SDK call
behind each step. Line numbers are for `src/runbook_router/`.

## 0. Ingest (once per runbook change)

```
cli.cmd_ingest
  └─ ingest.ingest_documents
       ├─ sdk.SkillSDK.ingest(path)        -> skill_id, version_hash, warnings
       ├─ sdk.SkillSDK.admit(...)          -> active version (compare-and-swap)
       └─ ledger.Ledger.record_ingest(...) -> file sha256 <-> skill id <-> version
```

`ingest` alone leaves a draft (`admission_state: pending`); `admit` is what makes the
skill visible to `skill list --json`. Both are recorded so the demo can show the
difference.

## 1. Ask

```
cli.cmd_ask
  └─ sdkrun.sdk_run(...)                 # CaptureProxy + isolated OPENMINION_HOME + agents.json
       ├─ capture_proxy.CaptureProxy(mode="fixture"|"passthrough")
       └─ sdk.SkillSDK.ensure_config(base_url=proxy.base_url, model=...)
  └─ ask.ask(question, documents=..., model=SDKAgentModel(...))
```

## 2. Routing (app side, deterministic)

```
ask.ask
  ├─ router.Router(documents).select(question, k)         # BM25-lite, EN + Korean bigrams
  ├─ ledger active version -> the text the capsule must carry
  └─ capsule.render_bundle(...)                            # bounded, marker-tagged
```

The capsule is what the model will see; `capsule.summary()` records `chars`,
`truncated`, and whether each runbook's end marker survived.

## 3. Prompt assembly

```
ask.build_prompt(bundle, question) -> (instructions, user_message)
```

* `instructions` ≤ ~620 characters: the runtime truncates the identity block at
  ~621 (FINDINGS F1), so only the persona and the four rules live there.
* `user_message`: answer schema + `<runbook skill_id=… version=…>` blocks +
  `QUESTION: …`. This is where retrieved text belongs.

## 4. One Agent turn

```
model.SDKAgentModel.reply(system=instructions, user=user_message)
  └─ openminion.Agent(
         instructions=..., output_type=Answer,
         config_path=agents.json, session_id=...,
         tools=[lookup_metrics, read_log_tail, write_stub]   # optional, --tools
     ).run(question, timeout_seconds=..., approval_callback=...)
```

Provider resolution, the session thread, the tool loop and the structured-output
contract are the SDK's. The proxy sits between the runtime and the provider, so the
request body (and the runbook markers in it) is recorded.

## 5. Validation (app side, no model)

```
ask.parse_answer(model_reply)
  └─ cite.validate_answer(answer, resolver)
       ├─ skill_id + skill_version -> stored version (ledger) or current file
       ├─ heading must exist in that version
       ├─ quote (NFKC, lowercase, whitespace-collapsed) must be inside that heading
       └─ no surviving citation -> status = insufficient_runbook + reason
```

## 6. Record

```
ask.write_run_record -> runs/<UTC>.json
  {answer, validation:{reasons, downgraded, valid_citations}, trace:{route, capsule,
   validator_reasons, refused_by, markers_seen, run_id, session_id, termination_reason,
   instructions_chars, prompt_chars, raw_reply}}
```

`markers_seen` is filled from the capture proxy after the turn, so `route_hit` in the
bench is measured from the request the provider received, not from the app's plan.

## Refusals

`guard.classify(question)` runs before any model call. A decision returns
`insufficient_runbook` with `missing[]` and an empty `steps[]`, and the trace records
`refused_by: policy:<rule>`. The bench counts these separately
(`policy_refusals`), so a refusal is never mistaken for the model's own restraint.

## What the SDK owns vs what the app owns

| Concern | Owner |
|---|---|
| Skill storage, versions, admission, refresh | SDK (`skill` CLI) |
| Provider resolution, session thread, tool loop | SDK (`Agent`) |
| Retrieval, capsule budget, prompt shape | app |
| Answer schema enforcement | app (`Answer`) + SDK (`output_type`) |
| Citation truth | app (`cite.py`) |
| Policy refusals | app (`guard.py`) |
| "What did the model actually see" | capture proxy |
