# What We Learned

Building a starter for Cortensor builders on OpenMinion 0.1.26, Dec 14 2026.

1. **Count model calls, not turns.** One tool-using turn made 8 model calls on a local model
   (act 3, entry 2, freshness 1, judge 1, reflect 1), 12 to 15 when it read two issues, and sent
   16,000 to 34,000 input tokens. The lean switches we tried (memory off, self-improvement off,
   plan policy off) only cut it to 7.
   On a route that completes 45% of requests, as Portal did on Dec 14, that turns one flaky
   request into a turn that almost never finishes. That is why every starter run writes a
   receipt with calls by purpose, and why `starter doctor` multiplies the two numbers for you.

2. **Search first, then let the agent judge.** Letting a small local model drive the search
   failed three ways: it answered from memory (0 tool calls), looped until OpenMinion's guard
   stopped it ("repeated identical tool calls"), or read the wrong issue. Running the tracker
   search in plain code first and handing the agent the candidates worked: it read #603 and
   chose it with high confidence. The judgement and the write stay with the agent; the lookup
   that must not fail stays in code.

3. **Check what the model actually sees.** Two cuts on 0.1.26 happen without an error.
   OpenMinion never sets Ollama's `num_ctx`, so the server's 4,096-token default applies, and
   the act calls measured 4,366 to 4,468 tokens through a logging proxy: Ollama evaluated
   about 680 tokens fewer, the size of the user's message plus the task block (#725). And each
   string in a tool result reaches the model cut at 1,200 characters (#790). The second is why
   `llama3.1:8b` twice offered `--reset-session` for #603: the issue's results table, where that
   flag fails with rc=1, sat past the cut. `starter init` now runs a `num_ctx` 8192 variant of
   the model (same weights, no download), and `read_issue` returns short fields (the opening,
   the quoted error lines, the lines on what works or fails). With both, the same error got
   the working `--session <new-id>`.

4. **One job and one tool per turn.** With candidates in the message, two tools (read, or
   draft) beat three tools with the read forced. Splitting further worked better still: a check
   turn with only `read_issue`, then, only when nothing matches, a draft turn in the same
   session with only `save_report_draft`. With both tools in one turn, the model once answered
   "no match" without reading anything or drafting anything.

5. **`forced_tools` is a hint on Ollama.** Known upstream (#724, #909). In our runs it led to
   0 tool calls once and to prose answers the rest of the time, so the starter does not use it.

6. **Check the agent's claims in code.** Small models over-claim: `llama3.1:8b` once called #717
   (a rate-limit retry bug) a known issue for a missing API key, with high confidence. So the
   code checks what the model cannot fake: every issue number in the answer must come from a
   tool result; an answer given without reading any issue is a guess (one retry in a fresh
   session); a match is "strong" only when the issue repeats a phrase of the error, whatever
   confidence the model claims; and when the issue reports a suggested flag failing and never
   working, the answer quotes that row and the issue's own working row. After the window fix,
   `llama3.1:8b` still mentioned `--reset-session` in two of four runs (once in prose); the
   CLI now prints #603's rc=1 row for it and #603's `--session <new-id>` rc=0 row. #603 repeats the whole error; #717 repeats
   nothing, so it shows as a lead and the agent drafts a report.

7. **Don't ask for JSON on 0.1.26, and don't rely on `output_type`.** Our first design asked
   for one JSON object. On Ollama a correct turn then ended with "closure judgment
   unavailable": the provider bridge decodes JSON-looking strings in tool arguments, so the
   closure judge's JSON `final_answer` became a dict and the gate rejected it (#1087; only
   Portal is exempt; `repros/repro_6_json_final_answer.py`). And `output_type` validates after
   the run and, on failure, loses the run's stats and ids (#990, #1123). The starter asks for six
   labeled lines (`Known:`, `Issue:`, ...), parses them with pydantic in code, and still accepts
   JSON from models that send it anyway. The same decoding reaches ordinary tools: one draft
   body the model wrote as JSON was saved as a printed Python dict
   (`repros/repro_9_tool_string_arg_decoded.py`), so the draft tool now turns either shape into
   markdown sections. When the closure judge answers in prose instead, the code accepts it only
   if the prose names exactly one issue the agent read and that issue repeats the error.

8. **The first run fails on setup, not on code.** Traps we hit or found on the tracker: a daemon
   left from an earlier run poisons later in-process runs (#603); `config init --provider ollama`
   writes `llama3.1` whether or not it is pulled; the default 60 s timeout is too short for CPU
   models (#898); a bracketed `NO_PROXY` entry crashes startup (#834); a router without an
   explicit session silently uses session 1 (#1133); a key-less Portal default agent stops every
   agent from starting (finding 2); and a local model on Ollama's default window loses the
   start of its longer prompts (lesson 3). `starter doctor` checks each one and prints the fix.

9. **Put settings where a plain run reads them.** `model_connections.<provider>` overrides
   apply only when a run selects that connection; a plain run reads the agent's top-level
   `provider_config_overrides`. Our first config put each route's URL in a connection, so the
   router profile quietly used the default URL. A test now resolves every profile through
   OpenMinion's own `build_runtime_config` and checks the URL, model and key variable.

10. **The keyless Cortensor path is not usable from OpenMinion today.** The public router offers
   one trial request per 15 minutes under `/api/v1/trial/completions`, but OpenMinion rewrites
   `/api/v1/` to `/api/v2/` (finding 1), and our one direct request timed out at the router's
   proxy after 301 s. Builders without a Portal key should develop on local Gemma 4 or another
   local model, then switch profiles.

11. **Approval is a product feature.** "The agent drafts, you file": the only write in the
    example is a report draft, it goes through OpenMinion's approval callback, and a declined
    draft is reported plainly instead of as the runtime's "Confirmation denied". Catches:
    OpenMinion asked us to approve a `save_report_draft` call that had no arguments at all,
    so the tool itself refuses an empty draft; the model sometimes writes the report in its
    reply instead of calling the tool, so the starter asks once more, then offers to save the
    text it wrote, behind the same approval; and the first draft claimed OpenMinion 0.1.19
    (we run 0.1.26), so the facts a report needs (versions, platform, the error as pasted)
    are added by code, never by the model.

12. **Mind the free GitHub limits.** Unauthenticated, GitHub allows 10 searches a minute and 60
    other requests an hour, and a day of testing used them up. Search results already carry
    each issue's full body, so the starter reads candidates from the search response at no
    extra cost, and falls back to a bundled snapshot when GitHub says no.

13. **On Portal, pick the model by OpenMinion's structured calls, not by chat.** Every
    OpenMinion turn ends with a closure judge that answers through a forced `submit_output`
    tool. On Dec 15 Portal answered all 5 of `oss-20b`'s calls to it with HTTP 502 (4 said
    the arguments did not match the schema), and because a 5xx is a provider error, OpenMinion skipped its own retry ladder and
    voided the turn, though the agent had read the right issue. `gemma4` passed the same call
    in 2 of 3 tries (the third timed out). A one-line chat test would have shown neither. What we added:
    `--model` to switch Portal models per run, `repro_10` to test a model's judge calls in
    about a minute, and a stopped turn now prints the cause OpenMinion stores but does not
    return. (Portal keys are free and self-serve at portal.cortensor.network.)

14. **A follow-up turn needs its own instructions, and every line gets checked.** Recording
    the demo on Dec 16, we asked llama3.1:8b to restate a prose answer as the six lines, in
    the same session, under the first turn's instructions ("You must call read_issue before
    you answer"). It called read_issue on #1, #2 and #3. The follow-up now says what is
    already known (the error, each issue read by number and title) and that no tool is
    needed. In the next take the workaround was right but the next step suggested the flag
    the issue shows failing, so the check now covers every line the developer will run.
