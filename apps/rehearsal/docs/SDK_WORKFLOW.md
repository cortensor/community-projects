# How Rehearsal uses the OpenMinion SDK

Rehearsal is built on `openminion==0.1.26`'s public surfaces only: the `Agent` class, typed
`output_type`, the approval callback, the documented exceptions, run metadata, and the
`openminion setup` / `openminion skill …` commands. It never imports private modules at run time.

```
rehearse run plan.yaml
 │
 ├─ 1. throwaway OpenMinion home ........ openminion setup --no-chat --provider custom-openai-compatible
 │                                         (then: memory off, self-improvement off, file tools sandboxed)
 ├─ 2. stage the skill + neighbours ..... openminion skill test   (structural + portable-format check)
 │                                         openminion skill ingest --scope global
 │                                         openminion skill admit  (verification fields, CAS on "none")
 │                                         openminion skill show    (what was stored, per mode)
 ├─ 3. local recorder (127.0.0.1) ....... OpenMinion's model base URL points here; the real key is
 │                                         added on the way out and never written to config or recordings
 ├─ 4. one turn per practice request .... Agent(config_path, agent_id="rehearsal-actor", session_id=…)
 │                                         .run(request, timeout_seconds, approval_callback)
 ├─ 5. observe the recorded calls ....... which skill the picker chose · how much of the recipe reached
 │                                         the model · what the model answered · calls and tokens
 ├─ 6. grade answers .................... Agent[str, JudgeReport](output_type=JudgeReport,
 │                                         agent_id="rehearsal-judge")   ← profile sees no skills
 │                                         grades what the model wrote, even if OpenMinion showed
 │                                         something else (see "Answers OpenMinion replaces" below)
 └─ 7. scorecard ........................ report.json · report.md · recording.jsonl (replayable)
```

## 1. Three agent profiles in one config

`openminion setup` writes the config; Rehearsal then adds three profiles next to the default one:

| profile | role | skills it can see |
|---|---|---|
| `rehearsal-actor` | the agent under test | every skill admitted in the throwaway home (the skill + its neighbours) |
| `rehearsal-judge` | grades answers | none (`skill_catalog: ["__rehearsal_no_skills__"]`) |
| `rehearsal-writer` | drafts practice requests (`rehearse init --draft`) | none |

`skill_catalog` is an allow-list on `AgentProfileConfig`; pointing it at an id that does not exist
gives the judge an empty catalog, so OpenMinion skips skill selection for it entirely and the
skill under test cannot leak into its own grading.

## 2. The actor: a plain `Agent`

```python
with Agent(config_path=cfg, agent_id="rehearsal-actor", session_id=f"rh-{run_id}-{case.id}") as agent:
    result = agent.run(request, timeout_seconds=240, approval_callback=approve)
```

- No `instructions=`: the skill must be the only guidance the agent gets.
- A fresh `session_id` per case, and memory switched off, so cases cannot learn from each other.
- `approval_callback(tool_name, args, preview) -> bool` allows only file tools (with
  `runtime.tool_workspace_root` pointed at the rehearsal's own sandbox folder), denies everything
  else, and logs every request in the report.
- `ProviderError` and `TurnTimeoutError` are caught per case; a failed case is reported, the
  rehearsal carries on.
- From `AgentRunResult` Rehearsal reads `text`, `run_state`, `stats` and
  `metadata["llm_call_counts_by_purpose"]` (a JSON **string** in 0.1.26, so it is decoded).
  `result.text` is prefixed with the agent's name (openminion#1022); the prefix is removed before grading.

## 3. The judge: typed output

```python
class CheckVerdict(BaseModel):
    check: str
    passed: bool
    evidence: str

class JudgeReport(BaseModel):
    verdicts: list[CheckVerdict]
    summary: str = ""

with Agent(config_path=cfg, agent_id="rehearsal-judge", instructions=JUDGE_INSTRUCTIONS,
           output_type=JudgeReport, session_id=…) as judge:
    report = judge.run(message, timeout_seconds=180).output   # a JudgeReport
```

The judge's `instructions` stay short on purpose: OpenMinion silently truncates long
`instructions` (openminion#811). The checks, the request and the answer travel in the message.
`AgentOutputValidationError` triggers one retry; after that the case is marked "judge failed"
rather than guessed. Verdicts are re-aligned to the check list, so a check the judge skipped
counts as not passed.

## 4. Why a recorder

`AgentRunResult` tells you that a skill choice happened (`skill_selection: 1`) but not which
skill was chosen, and the session timeline has no skill event. The only place the choice and the
delivered recipe are visible is the traffic between OpenMinion and the model. The recorder:

- forwards each call to the real OpenAI-compatible provider (live), answers from an earlier
  recording (replay), or answers locally (stub);
- tags each call with the case it belongs to, so observations never mix;
- retries 408/409/425/429/5xx with backoff, honours `Retry-After`, and paces calls for free tiers;
- answers streamed requests as server-sent events;
- writes `recording.jsonl` without the API key, with local paths replaced by placeholders
  (OpenMinion puts its working folder, `cwd: …`, in every prompt; the sandbox lives in a neutral
  temp folder and is written as `{REHEARSAL_SANDBOX}`), and with the run's result, so
  `rehearse replay` can say whether it reproduced it.

The picker call is recognised by OpenMinion 0.1.26's own wording ("internal skill selection
helper"), the delivered recipe by the `[SKILL SNIPPET]` block. Both are pinned to 0.1.26; if a
future version changes them, `observe.py` is the one file to update.

### Answers OpenMinion replaces

The model answers through OpenMinion's `respond` tool, as a native tool call or as JSON in its text
(`gpt-oss-120b` did both within one run; OpenMinion accepts both). In OpenMinion 0.1.26 a reply whose
`task_update` starts a task without an `objective` is thrown away: the user gets
"I could not safely update the task conditions. Please restate the current task…", while
`AgentRunResult.run_state` is `completed` and no error is raised (known: openminion #719, #895).
Rehearsal compares the `answer` in the model's last `respond` call with `result.text`. When they
differ, the case is marked "canned reply", the reason is recorded, and the judge grades what the model
actually wrote, because that is what the skill shaped. The scorecard lists these as OpenMinion
problems, not as the skill's.

## 5. Skill lifecycle, end to end

`rehearse admit report.json` closes the loop in the user's real OpenMinion home: it refuses
reports that failed, came from the stub, or whose SKILL.md changed since the rehearsal (SHA-256),
then runs `openminion skill ingest` and `openminion skill admit` with the rehearsal as the
verification evidence (`--verification-evidence-ref file://…/report.json`) and a compare-and-swap
on the currently active version.
