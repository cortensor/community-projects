# The recorded run, Dec 16 2026, 00:14 IST

The run the demo video plays uncut: `starter doctor`, then `starter explain` on the `local`
profile, recorded in a pseudo-terminal on a laptop. Ollama served `llama3.1:8b-ctx8k`
(llama3.1:8b with an 8,192-token window, made by `starter init`); OpenMinion 0.1.26.

| File | What it holds |
|---|---|
| `transcript.txt` | Everything the terminal showed, as plain text (colours and progress redraws removed). |
| `receipt.json` | The receipt the starter wrote for the agent turn. Its clock is UTC: `2026-12-15T18:45:16+00:00` is Dec 16, 00:15 IST. |
| `model_calls.json` | Each model call of that run, from OpenMinion's own session store (`llm.call.completed` events), on the recording's clock in seconds. Placed by matching the last call's end to the "Completed." line, and checked against the second-to-last ending at "Evaluating results" (they agree to 0.0 s). |

What it shows: the agent read #603, which quotes the error word for word, and named it with
high confidence. It also suggested `--reset-session`, which #603's own results table shows
failing (rc=1), so the starter flagged that flag and printed the command the issue shows
working. 7 model calls (act 3, entry 1, freshness_classify 1, judge 1, reflect 1), 1 tool
call, 20,189 tokens in, 626 out, 72.3 s.

Takes 1 and 2, recorded minutes earlier, exposed two starter bugs that were fixed before this
take: see `BUILD_LOG.md`, Dec 16.
