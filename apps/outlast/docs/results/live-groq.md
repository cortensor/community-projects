# Groq, free plan: the measurement could not run

One brief was tried against Groq (`openai/gpt-oss-20b`, OpenMinion 0.1.27, 2026-12-18 UTC) with a key on Groq's free plan. Not one turn was answered. Live, one brief, both ways.

| Way | Requests sent | Answered | Refused with HTTP 413 |
| --- | ---: | ---: | ---: |
| Plain script | 9 | 0 | 9 |
| Outlast job, stopped by hand after 8.5 minutes | 48 | 0 | 48 |

**Every request was the turn's answer request, of 45,143 to 45,555 bytes, and Groq refused each as too large.** The error text OpenMinion kept is `groq request failed with HTTP 413: Request too large for model openai/gpt-oss-20b ... on tokens per minut` (it cuts the text off there). The account's reply headers gave its allowance: `x-ratelimit-limit-tokens: 8000`, which Groq counts per minute, and `x-ratelimit-limit-requests: 100`, per day.

## Why the request is that large

[request_size.py](../upstream/repro/request_size.py) runs one turn, offline, of an agent with 23 characters of instructions and no tools of its own. OpenMinion sent 44,788 bytes for the answer: 18,139 characters of system text and eight tool definitions of its own, 26,002 bytes (`tool_request`, `respond`, `coding`, `plan`, `research`, `decompose`, `clarify`, `review_diff`). The user's message was 7 characters ([output](../upstream/repro/request-size-output.txt)). At four bytes to a token that is about 11,000 tokens, which is more than this plan allows in a minute before the model has answered anything.

## What OpenMinion did with the refusal

It sent the same request nine times for the one turn, 10 to 17 seconds apart, and then raised `ProviderError`. OpenMinion 0.1.27 reports every status but 401, 403, 408, 429 and 504 under the code `PROVIDER_ERROR`, and it sends a request with that code again, so a 413 is treated like a 500. Sending a request again that was refused for its size cannot help. The canary `test_a_request_refused_as_too_large_is_sent_nine_times` pins this offline; the Portal's preset is the exception, because it sends nothing again.

## What Outlast did, and what was changed

Outlast sorted the error as one that passes and tried the turn again: five whole attempts of nine requests and part of a sixth, until the run was stopped by hand. That was a fault of ours. A provider error that names a status with which the request itself is refused (400, 404, 405, 413, 414, 415, 422) now ends the job at its first attempt, where it waits for a person: `test_a_refused_request_ends_the_job_at_its_first_attempt`.

## What this does and does not show

- This measurement cannot run on Groq's free plan with the request OpenMinion builds. Nothing is said about Groq with a larger allowance: that was not tried.
- Groq was meant to be the control for the Portal runs: the same open weights behind another network. That control does not exist. What the Portal runs show is therefore not split into the network's part and the model's part.
- The record: [relay.jsonl](live-groq/relay.jsonl) (one line per request: when, which kind, the status, how long, how many bytes; no text and no key), [results.jsonl](live-groq/results.jsonl), [run.json](live-groq/run.json).
