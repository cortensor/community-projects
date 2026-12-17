# Outreach Minion — Cortensor Hackathon #5 (Option A)

Status (2026-12-07, 11:40 CST): the agent works end-to-end on the
offline tool path, and a real model (Groq, qwen3.8-27b) has driven the
full pipeline — research + draft + save attempted, with human approval
at each step — in run ddec6f68abb64c8180cac187e059a89a. The model-generated
draft is saved at `demo-output/dreamboat-salon-model-draft.md` (style B,
191 words, zero hard-rule problems). One honest caveat: the agent's own
save call failed twice because the model re-typed the draft JSON by hand
and broke its escaping (JSONDecodeError); the file was written by calling
`save_approved_draft` directly with the draft tool's own captured output,
and the file says so in its provenance block. A clean in-agent save is
still the one missing step. Retry round 2026-12-07 11:22 (3 attempts,
gpt-oss-20b, prompt now pins verbatim copying of tool outputs and saves
to a new file `dreamboat-salon-model-draft-2.md`): run 1 died on a
harness bug (`yes` answers "y", approval denied); run 2 passed entry,
research + draft approved, then died on the closure judge reporting
"unavailable" (run_id f22f0c27600f428eb6453a9f7e5ace0c). Correction
verified 2026-12-07 ~12:30, no model tokens used: the run-2/3 drafts
were never truly lost — the tools are deterministic, so re-running
`research_business` + `draft_cold_email` offline against the live
homepage reproduces them. Run 3's style-B draft body is identical to
the saved 191-word file (`dreamboat-salon-model-draft.md`); run 2's
differs only in "Hair salon" capitalisation (its `trade` arg was
capitalised). What is still missing is only the clean in-agent save.
`run_model.py` now also logs full approval args to
`logs/approvals-<date>.jsonl` (verified: a 945-char arg survives whole),
so no future draft can go missing this way again.
then hit the Groq TPD wall (Used 197,186 / 200,000 at 11:34 CST —
the assumed 08:00 Beijing reset does not exist; Groq said retry in
~31 min, request ID req_01m9792505e9prkpkx6nyadxxj). The verbatim-copy
patch is therefore still untested at the save step. Nothing here is
staged: the demo video labels every screen as real output or as a run
that stopped early.

Deadline: 18 Dec 2026 Pacific Time (19 Dec ~15:59 CST). Submission
repository: still unpublished as of 7 Dec 2026 ~11:30 — the Cortensor docs
page and the DoraHacks listing both still say "will be added before
kickoff", and the DoraHacks submission form is disabled. No PR can be
filed until the repo appears. Prize pool $1,150 in $COR across 5
places, half liquid / half one-month locked, discretionary, may need ID
verification. Treat it as a portfolio piece, not income.

## What it is

Input a local service business (name + city + website). The agent:
1. `research_business` — fetches the real website, extracts services/reviews,
   checks prices / booking path. Never invents a fact; a failed fetch stops
   the run instead of drafting from guesses.
2. `draft_cold_email` — renders ONE email in style A (Observation), B (Praise)
   or E (Minimalist), from a tested method (real 50-prospect campaign,
   29 Nov 2026, 46 delivered; Agensi skill "Cold Email Outreach for Local
   Service Businesses", $2.99, live). Hard rules are checked mechanically:
   under 200 words (E: 80), no fixed price, no payment talk, sample-page link
   present, ends with one low-pressure question. A draft that fails a check
   is refused, not saved.
3. Human approval in the terminal, then `save_approved_draft` (marked
   `@tool(dangerous=True)`) writes the approved draft to a .md file.
   The build NEVER sends email.

## Run it (verified 2026-12-06/07)

System pip is blocked by the Debian typing_extensions package, so use a venv:

```bash
python3 -m venv /tmp/cortensor-venv
/tmp/cortensor-venv/bin/pip install "openminion==0.1.25"
cd outreach-minion
/tmp/cortensor-venv/bin/python demo.py            # offline path, no key
export GROQ_API_KEY="..."                         # free key, console.groq.com
/tmp/cortensor-venv/bin/python run_model.py       # live model path
```

Verified offline run (2026-12-06): OpenMinion 0.1.25 imports; `Agent`
wires with the three tools; demo business Dreamboat Salon (Portland,
dreamboatsalon.com, live site fetched 2026-12-06) produced a style-B
draft, 190 words, zero hard-rule problems, saved to
`demo-output/dreamboat-salon-draft.md`. Honest limits in that draft:
prices were checked on the homepage only, not site-wide (flagged
"unverified" in the file); the review quote is a real homepage
testimonial, truncated in the subject line only.

Verified live-model runs (2026-12-07): the agent called
`research_business` and `draft_cold_email` with human approval in the
terminal, multiple times, on both gpt-oss-20b and qwen3.8-27b (Groq).
Best run: qwen3.8-27b, run ddec6f68abb64c8180cac187e059a89a — research and
draft both succeeded against the real dreamboatsalon.com homepage and
were approved; the draft (style B, 191 words, zero hard-rule problems)
is saved at `demo-output/dreamboat-salon-model-draft.md`. The agent's
own `save_approved_draft` call failed twice in that run (the model
re-typed the draft JSON by hand and broke its escaping — JSONDecodeError),
so the file was written by calling the save tool directly with the draft
tool's own captured output; the file's provenance block says so. The run
then died on Groq's 7,000 ITPM cap (7,078 tokens requested, HTTP 413).
Other live runs stopped earlier: entry-contract failures, the Groq daily
quota (TPD 200,000 exhausted for gpt-oss-20b), or the closure-gate judge
failing on a harmony formatting glitch after the draft was approved.
The model-generated draft content from those runs is not recoverable
from OpenMinion's stored logs (only usage metadata is kept) — except for
the qwen run above, whose draft was recovered from the session event log.
It is, however, reproducible offline from the deterministic tools (see
the status note at the top — verified 2026-12-07): re-running
research + draft against the live homepage rebuilds the same draft.

## Known limits (honest)

- The entry task-update contract fails closed on ~58% of runs with an
  identical prompt and fresh state (10 passes out of 24 as of 2026-12-07).
  Retry.
- Groq free tier: 8,000 TPM / 200,000 TPD for gpt-oss-20b; 7,000 ITPM
  for qwen3.8-27b (a full run's decide call can exceed it once history
  grows). A full run needs ~20,000 tokens, so ~10 runs a day per model.
  Approvals pause 45 s to spread calls across TPM windows (see
  `run_model.py`). NOTE: the TPD window does NOT reset at 08:00 Beijing
  as first assumed — verified 2026-12-07 11:34 CST, Used was still
  197,186 / 200,000; the window is rolling or resets later.
- The model must copy the draft tool's JSON output back verbatim for the
  save step; hand re-typing it breaks escaping and the save refuses with
  JSONDecodeError (seen twice in the best run).
- `allam-2-7b` cannot drive tools on Groq at all ("tool calling is not
  supported with this model").
- gpt-oss-120b passed entry 0/4 times in this build; gpt-oss-20b is the
  better pick here. qwen3.8-27b passed 3/10.

## Files

- `outreach_minion.py` — the three tools + agent instructions
- `run_model.py` — live-model entry point (Groq via `GROQ_API_KEY` env var)
- `demo.py` — offline demo (no model key needed)
- `openminion-agents.json` — agent config (Groq, gpt-oss-20b, hybrid)
- `demo-output/dreamboat-salon-draft.md` — saved draft (offline path)
- `demo-video.mp4` — 1–5 min demo video (built by `build_demo_video.py`)
- `BUILDING_BLOCKS_TESTED.md` — what we used, 10 reproduced bugs/rough edges
- `WHAT_WE_LEARNED.md` — findings + feedback for the OpenMinion team

## Building Blocks Tested (summary — full text in BUILDING_BLOCKS_TESTED.md)

- `@tool` + `dangerous`/`idempotent`: works; note the approval callback
  fires for every tool call, not just dangerous ones.
- `Agent` + `forced_tools`: load-bearing — default entry is 9,102 tokens,
  over Groq's free-tier TPM; forced tools drop it to ~3,000.
- Multi-step tool calling: works offline and live (research -> draft).
- Model provider switching (Groq): works; 4 models tried, 2 usable.
- Sessions / memory / delegation / skills: not used, not tested.

## What We Learned (summary — full text in WHAT_WE_LEARNED.md)

- The method transferred because it was already a checklist; the
  agent's job is enforcement, not creativity.
- Live-site research is the fragile step: say what could NOT be
  verified instead of guessing.
- Free-tier token budgets are the binding constraint, not model quality.
- Human approval belongs in the loop, not around it.
