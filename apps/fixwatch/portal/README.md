# Fixwatch on the Cortensor Portal

`fixwatch ask` ran on Cortensor's own network through the Portal (`https://api.cortensor.app/v1`) on 19 December 2026. This folder has the runs, every reply the Portal gave, and the tests behind the findings.

## Run it

You need a Portal key from https://portal.cortensor.app. Never put it in a file inside the repo.

```
export CORTENSOR_API_KEY=...            # PowerShell: $env:CORTENSOR_API_KEY = "..."
export OPENMINION_HOME=$PWD/.omhome-portal
uv run openminion setup --provider cortensor-portal --model oss-20b --no-chat
uv run python portal/configure.py       # points that profile at the relay, with long timeouts
uv run python portal/relay.py portal/runs/my_calls.jsonl &
uv run fixwatch ask --issue 384
```

## The run

<!-- runs -->
Every run recorded with the relay and the longer lease in place, in order. 4 of 6 were accepted:

| Run | Model | Model calls | Time | Plain-code check |
|---|---|---|---|---|
| [01](runs/ask_384_oss-20b_01.json) | `oss-20b` | 4 | 250.3 s | REJECTED: the facts were right, but the SDK's closing call reworded the line and dropped the `#384:` the check looks for. The agent is now told to copy that line as it is |
| [02](runs/ask_384_oss-20b_02.json) | `oss-20b` | 4 | 461.5 s | ACCEPTED |
| [03](runs/ask_384_oss-20b_03.json) | `oss-20b` | 4 | 531.6 s | ACCEPTED |
| [04](runs/ask_384_oss-20b_04.json) | `oss-20b` | 5 | 361.0 s | REJECTED: the SDK decided before answering that the question needed an exact date, then replaced the answer with "Missing exact-date evidence" |
| [05](runs/ask_384_oss-20b_05.json) | `oss-20b` | 4 | 336.5 s | ACCEPTED |
| [06](runs/ask_384_oss-20b_06.json) | `oss-20b` | 4 | 394.3 s | ACCEPTED |

In run 02 (the one in the [demo video](https://youtu.be/zYlQN0CZZmk)) the model answered: `- #384: first wheel 0.1.12; accepted fix #405; BUG on 0.1.10 to 0.1.11`.
<!-- /runs -->

The model's answer counts only if plain code finds every version and PR number in it in the stored result. `portal/runs/calls.jsonl` has one line per Portal call: time, model, HTTP status, seconds, response id, token counts and the reply. It holds no key and no prompt.

## What broke, and what we did about it

1. **Long prompts are cut without an error.** `context_limit.py` puts a codeword at the start of the system message and filler after it. Up to 3,112 prompt tokens `oss-20b` repeats the codeword. With 6,000 and 12,000 filler words the Portal still answers HTTP 200, but reports 92 prompt tokens, and the codeword is gone. The limit is somewhere between the two. Compare `usage.prompt_tokens` with what you sent. Results: `context_limit.jsonl`.
2. **One failed call ends the turn.** One agent turn is 4 to 7 model calls, and the Portal answers some of them with HTTP 502 or 503. OpenMinion 0.1.27 never sends a Portal call again, on purpose (`cortensor_portal_no_idempotency`). `relay.py` does, because a chat completion changes nothing.
3. **The SDK's typed calls and the Portal disagree.** OpenMinion forces a `submit_output` tool call while its prompt says "Return JSON only". `oss-20b` writes the JSON as text, and the Portal turns that into a 502: "Model response did not contain the required tool call", or "Model tool arguments do not match the advertised schema". The relay asks for the same object as plain JSON, which OpenMinion reads just as well.
4. **A call longer than 60 seconds ends the session turn.** OpenMinion holds a session for 60 s and renews that only before and after the model runs, so the turn stops with "stale session turn fence". Portal calls took 40 to 290 s. `fixwatch/lease.py` holds it for 30 minutes.
5. **Tool calls do work.** The Portal docs say "Tool/function calling is not exposed on the hosted compatibility routes", but `oss-20b` and `gemma4` both answered with proper `tool_calls`.
6. **A model can be full.** On the morning of 19 December `oss-20b` and `gemma4` answered many calls with 503 "Router capacity is temporarily full", or with no reply at all, and `fixwatch ask --package` got no accepted answer. `relay.py` waits 300 s for a reply and tries a call 6 times, 15 s apart. Results: `runs/ask_scan_calls.jsonl`, `runs/ask_scan_calls_follow_up_trial.jsonl`, `runs/review_calls_oss-20b_full.jsonl`.

Before these fixes no agent turn finished. The failed runs are kept in `runs/before_lease_fix/` and `runs/no_relay/`.
