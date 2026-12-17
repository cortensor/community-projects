## Summary

When a turn stops at a policy confirmation, the user's reply is matched exactly against an English-only token list. Any other reply is classified `unclear`. That includes "sim", "sí", "oui", "ja", and also the English "ok", "approve" and "yes please".

An `unclear` reply does not re-ask. It runs the `else:` branch in `modules/brain/runner/tick/confirmation.py` (line 363 on `dev` `fb0095b2`), which sets `state.pending_confirmation_command = None` and clears the confirmation metadata. The pending action is dropped without telling the user, and the reply is then processed as a new task. A Portuguese user who answers the prompt with "sim" loses the action and gets an unrelated refusal.

## Environment

- openminion 0.1.27 from PyPI, CPython 3.12.14, macOS
- Gemini preset, model `gemini-3.5-flash-lite`
- Same code on `dev` at `fb0095b2`

## Repro 1: offline, no model

```python
from openminion.modules.policy.runtime.confirmation import parse_confirmation_response as p

for t in ["yes", "Yes!", "sim", "Sim.", "não", "sí", "oui", "ja", "nein", "ok", "approve", "yes please"]:
    print(repr(t), p(t))
```

```
'yes' affirm
'Yes!' affirm
'sim' unclear
'Sim.' unclear
'não' unclear
'sí' unclear
'oui' unclear
'ja' unclear
'nein' unclear
'ok' unclear
'approve' unclear
'yes please' unclear
```

The defaults are `PolicyConfig.affirmative_tokens` and `negative_tokens` in `modules/policy/models.py` (line 217): `yes, y, proceed, go, confirm, sure, affirmative, sounds good` and `no, n, cancel, stop, abort, not now`.

## Repro 2: live, through `Agent.run`

```python
import os, tempfile
from openminion import Agent, tool

@tool(min_scope="WRITE_SAFE", idempotent=False)
def save_note(path: str, content: str) -> str:
    """Write a note file to disk."""
    open(path, "w", encoding="utf-8").write(content)
    return f"wrote {path}"

p = os.path.join(tempfile.mkdtemp(), "nota.txt")
with Agent(instructions="Use save_note to save exactly what is asked. Answer in the user's language.",
           tools=[save_note], session_id="i18n-confirm") as a:
    r1 = a.run(f"Salve uma nota em {p} com o conteúdo: Art. 1º revogado", timeout_seconds=180)
    print(r1.metadata.get("respond_kind"))           # policy_confirmation_prompt
    r2 = a.run("sim", thread_id=r1.thread_id, timeout_seconds=180)
    print(r2.text, os.path.exists(p))
```

Observed with `sim`:

- r1: `respond_kind=policy_confirmation_prompt`, with the prompt "Reply exactly yes or allow_once to allow once, session or allow_session to allow this tool for the session, or no or deny to cancel."
- r2: `openminion: I could not safely update the task conditions. Please restate the current task and its required conditions.` Nothing was written (`tool_calls_count=0`). The pending action is gone.

The same script with `yes` as the second reply writes the file (`tool_calls_count=1`).

## Expected

1. An `unclear` reply to a pending confirmation keeps the pending command and re-asks. The other two pending-reply paths already do this: feasibility and continuation each return `WAITING_USER` with a choice message on `unclear` (`input_processing.py`, lines 64 and 136). Silently dropping an approval request is the surprising part, whatever language the user writes in.
2. The default token lists cover more than English, or the confirmation prompt says that only the English words are accepted.

## Workaround

`action_policy.affirmative_tokens` and `negative_tokens` are configurable through `base/config/parser/action.py`, so a deployment can add `sim` and `não`. I found no mention of these keys in `docs/`.

## Search before filing

No open or closed issue covers non-English confirmation replies or the `unclear` branch dropping the pending command. The closest is #541 (closed), about a second `Agent.run` not answering a waiting confirmation, which is a different routing path.

Found while building a Portuguese-language agent for Cortensor Hackathon #5. I can send a PR for (1), with tests, if you confirm the scope.
