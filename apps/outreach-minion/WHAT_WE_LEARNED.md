# What We Learned — Outreach Minion

## The method transferred because it was already a checklist

The cold-email method came from a real campaign (50 prospects, 29 Nov
2026, 46 delivered) and a live Agensi skill: research first, one
verifiable observation, pick one of five styles, then eight hard rules
(under 200 words, no fixed price, no payment talk, sample-page link
present, end with one low-pressure question, and so on). Turning it into
an agent was mostly enforcement, not creativity: the tools check the
rules mechanically, and a draft that fails a check is refused, never
saved. The first generated draft ran 215 words and failed the length
check; trimming the template fixed it without touching the method.

## Live-site research is the fragile step

Fetching a real homepage is where the agent can go wrong. The Dreamboat
Salon demo site (Squarespace) renders only 1,801 characters of text
server-side, so the research tool must say what it could NOT verify
("prices checked on homepage only, not site-wide") instead of guessing.
That "unverified" flag travels with the draft into the saved file — a
human reading it knows exactly how far to trust it.

## Free-tier token budgets are the binding constraint, not model quality

OpenMinion's default entry call is ~9,100 tokens; Groq's free tier caps
every model on this key at 7,000–8,000 TPM. The fix was not a better
model but a smaller request (`forced_tools`). For builders on free tiers,
the SDK could help by (a) documenting the entry call's token budget,
(b) offering a minimal-context mode, and (c) stripping the harmony
channel markers that leak into gpt-oss tool-call names (see
BUILDING_BLOCKS_TESTED.md bugs 2–4). All three are small, concrete
improvements that would have saved us the most time in this build.

## Human approval belongs in the loop, not around it

Sending email is the one irreversible step, so the agent never sends it:
it drafts, a human approves in the terminal, and only then is the draft
saved as ready-to-send. During testing we found the approval callback
fires for every tool call, not just dangerous ones — slightly noisy, but
for a demo it is actually the right behavior: the reviewer sees each
step (research, draft, save) and can stop the run at any of them.

## What the 2026-12-07 retry loop taught us

- The entry contract is the flakiest part of the SDK, not the model.
  Same prompt, same model, fresh state: 7 passes out of 20 runs.
  Nothing we changed (prompt wording, explicit task_update instruction,
  fresh home, model switch) moved the rate. A builder's first
  impression of OpenMinion is a coin flip, and the failure message
  ("restate the current task") tells them to fix something that is not
  broken. Auto-creating the task context from the user input on the
  first turn would remove this entirely.
- Quotas stack: TPM first, then TPD. Forced tools fixed the 413,
  45-second pacing between approvals fixed the TPM rate limit, and then
  the 200,000/day cap stopped the run that had already researched and
  drafted. Budget for ~10 full runs a day per model on the free tier;
  each retry is not free.
- The most frustrating failure mode is dying AFTER the work is done:
  the closure judge failed on a formatting glitch after research and
  draft were both approved, so a good draft never got saved. In the
  best qwen run the same thing happened one step earlier: the model
  re-typed the draft JSON by hand to save it and broke the escaping
  twice, so the save tool refused with JSONDecodeError. The draft
  content was recoverable from the run logs in that case (only usage
  metadata is stored for most calls) — keep your own copy of tool
  outputs if you need them for a demo, and prefer passing structured
  values by reference instead of asking the model to re-type them.

## What the 2026-12-07 11:22 retry taught us (3 attempts, no clean save yet)

- Run 1 died on a harness bug, not the model: the shell `yes` command
  outputs "y", not "yes", so the approval callback read it as a denial
  and the run stopped before any tool ran. Test the approval piping
  before counting a run. (The entry call itself still consumed tokens.)
- Run 2 (gpt-oss-20b, run_id f22f0c27600f428eb6453a9f7e5ace0c) passed
  entry, research and draft were both approved — then the closure judge
  failed as "unavailable", a second judge failure mode distinct from
  the 400 parse failure in the first round. The draft text looked lost:
  the interactive log records only approval lines (args truncated to
  400 chars), and the run's home directory held no session files.
  Correction (verified 2026-12-07 ~12:30, offline, zero model tokens):
  the draft was reproducible all along — the tools are deterministic,
  so re-running them against the live homepage rebuilds it. Run 3's
  style-B draft body is identical to the saved 191-word file; run 2's
  differs only in "Hair salon" capitalisation. Fix applied the same
  day: `run_model.py` now logs full approval args to
  `logs/approvals-<date>.jsonl`, so a draft can no longer go missing
  this way.
- Run 3 (gpt-oss-20b) also passed entry and got research + draft
  approved, then hit the TPD wall mid-run: Used 197,186 / 200,000 at
  11:34 CST, although the previous day's burn was entirely on 6 Dec UTC
  and the morning's runs used only ~35,000 tokens. The 08:00 Beijing
  reset we assumed does not exist — the window is rolling or resets
  later. Groq said "try again in 31m24s", but that only frees the
  requested tokens, not a full run's ~20,000.
- /tmp is volatile: between sessions the venv and the runner script
  were wiped; rebuilding from the README instructions works (verified
  2026-12-07), but keep the runner somewhere persistent or rebuild
  each time. The project itself lives in ~/workspace and survived.
- A verbatim-copy instruction was added to the run prompt ("pass
  draft_json EXACTLY as draft_cold_email returned it — copy character
  for character, do NOT re-type") and the save target moved to a new
  file so the recovered draft is never overwritten. It is untested at
  the save step: no run since the patch has reached save_approved_draft.

## Submission process note (for the organizers)

As of 6 Dec 2026 the submission repository URL is still unpublished:
the Cortensor docs page lists the timeline and the repo as "TBD / to be
added before kickoff", and the DoraHacks listing still carries the same
"will be added" text (its submission form is currently disabled on the
live page). The deadline itself is clear (18 Dec 2026 Pacific Time), but
builders cannot see where to submit yet. Publishing the repo link earlier
— even as a placeholder — would remove the main uncertainty for
last-week builders.
Rechecked 2026-12-07 ~11:30 CST: unchanged — docs still say "will be
added before kickoff" with all timeline dates TBD; the cortensor org
still has 4 repos (installer, community-projects, salt, desktop-app)
and the openminion org shows no submission repo. The GitHub API was
rate-limited from the shared egress IP (403), so the org listings were
verified from the HTML org pages instead.
