# PR Saring — status (Tue 1 Dec 2026, ~16:35 WIB)

Cortensor Hackathon #5, DoraHacks https://dorahacks.io/hackathon/2418/detail
Prize $1,150 in $COR (1st $500 / 2nd $300 / 3rd $200 / 4th $100 / 5th $50).
Deadline **19 Dec 2026, 14:59 WIB**. Repo: https://github.com/Harwansyah/pr-saring

## DONE
- Agent built: "PR Saring" — reviews a GitHub PR with the OpenMinion 0.1
  SDK (investigator + publisher agents, read tools, forced structured
  `submit_review` with pydantic PRReview, dangerous `post_review_comment`
  behind the approval callback, per-PR sessions, memory.json recall).
- Offline tests: **12/12 pass** (`tests/test_offline.py`).
- Repo public + pushed: https://github.com/Harwansyah/pr-saring
  (commit cf45874; channel fix + docs still to push).
- SDK plumbing verified end-to-end up to the model call. Two real SDK
  bugs found and fixed/worked around:
  1. `Agent.run()` from Python fails inbound-authenticity
     (`invalid_channel`) — fixed with `"default_channel": "console"` in
     the agent profile; poisoned sessions deleted from the state DB.
  2. httpx `InvalidURL` on bracketed IPv6 in `no_proxy` — unset the vars.
- Demo target picked: **OpenMinion/openminion#894** (+51/-1, 2 files,
  "fix(llm): fall back to direct HTTP client when proxy env is
  unparseable" — same bug class as finding #2 above).

## LIVE RUN — DONE 1 Dec 2026 ~16:46–16:50 WIB
- He created the OpenRouter account himself on his phone (Chrome, Google
  sign-in worked); first API key auto-created. Key was used transiently
  (env var only, never written to disk — verified: no API-key string in
  any working-dir file). **Note: he pasted the full key in chat at 16:43
  — exposed in chat history; rotate it at openrouter.ai after the demo,
  and store the new one only in the secure vault.**
- Key verified: OpenRouter /v1/models → 200, 437 models, target model
  present. Live run: `PR_SARING_PROVIDER=openrouter ./run.sh review
  OpenMinion/openminion 894` — **verdict approve, 0 findings, 81.3s**,
  model nvidia/nemotron-3-ultra-550b-a55b:free. Ran twice (16:46 + 16:49
  UTC); both approve, 0 findings; second review slightly richer
  (mentions the `_build_httpx_client()` helper + issue #893). Review in
  `runs/OpenMinion-openminion-pr894/review.md` + `review.json`;
  both runs recorded in `memory.json` (recall works).
- Demo video recorded: `demo/pr-saring-demo.mp4` (112s, 1280x720, real
  screen capture under Xvfb of the second live run + review.md on
  screen; frames verified) + `demo/TRANSCRIPT.md`. NOT pushed yet.
- Pollinations 402 / GitHub Models blocked / local model dead remain
  true but no longer block anything — OpenRouter is the working path.

## OPEN ITEMS (for the parent / browser)
1. **Free API key** — DONE (see live-run section above). Rotate the
   chat-exposed key after the demo; store the replacement only in the
   secure vault.
2. **Submission repo URL** — the hackathon page said "The repository URL
   will be added before kickoff" but no URL was found (checked Cortensor
   + OpenMinion orgs and other entrants' READMEs). Resolve via live
   browser / Discord before 19 Dec.
3. **DoraHacks registration** — submission is via PR to the hackathon
   repo, not a DoraHacks build submit; whether DoraHacks registration
   is also required is unverified.
4. **Demo video** — DONE (`demo/pr-saring-demo.mp4`, 112s) + transcript;
   needs commit + push; harwansyah uploads it from his phone
   (Tagihan Kilat precedent).

## Files
- Working dir: `~/workspace/dorahacks/cortensor-hackathon-5/`
- Docs: `README.md`, `docs/BUILDING_BLOCKS_TESTED.md`,
  `docs/WHAT_WE_LEARNED.md`, `STATUS.md` (this file)
