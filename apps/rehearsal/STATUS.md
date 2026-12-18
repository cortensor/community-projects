# Status — `rehearsal`

- **Version:** `0.1.2` (16 Dec 2026)
- **Repo:** https://github.com/Nailer/rehearsal (public since 15 Dec 2026)
- **Works:** `check`, `ping`, `init`, `run` (live and `--stub`), `replay`, `admit`. Verified on macOS,
  Python 3.12, `openminion==0.1.26`.
- **Live model runs:** eight full rehearsals on Cerebras `gpt-oss-120b` (free trial), 14–16 Dec 2026.
  The six of OpenMinion's `plan-checkpoints` skill and our revised copy all FAIL: the original mostly on the
  check OpenMinion never delivers; the revised copy gets all its checks to the model and passes 58% of
  them, short of the 75% pass mark. A short skill written to fit what OpenMinion delivers,
  `release-notes-compact`, PASSED both its live runs on 16 Dec (8 of 8 picks and 11 of 12 checks each time),
  and `rehearse admit` switched it on. Three recordings are in `examples/recordings/` and replay with no key to the same result
  (see `docs/FINDINGS.md`).
- **Tests:** 51 `pytest` tests, 7 of them through the real OpenMinion runtime: the live-forwarding path
  with recording and replay, the key-free check, `admit` in a throwaway home (with a plan-relative `..`
  path since v0.1.2), `ping`, and replays of all three saved live recordings. CI runs them on every push.
- **Demo:** `docs/demo/rehearsal-demo.mp4` (4 min 47 s), rendered from real terminal recordings. On 18 Dec we added
  scenes of the passing skill and `admit`, and a narration in a computer voice.
- **Try it:** `./try.sh` (no key; a few minutes, install included), or one click in [GitHub Codespaces](https://codespaces.new/Nailer/rehearsal?quickstart=1). CI runs
  `./try.sh --all` on every push, in the image a Codespace uses.
- **Submitted (16 Dec 2026):** [community-projects PR #213](https://github.com/cortensor/community-projects/pull/213)
  and the [DoraHacks BUIDL](https://dorahacks.io/build/54957), both under review.
- **Cortensor Portal:** preset included (`--provider cortensor-portal`), untested without Portal access.

## Next
- Multi-turn practice requests (skills that ask a clarifying question first).
- Token-aware pacing: Rehearsal paces free tiers by requests per minute, but providers also cap tokens per minute.
- A second model for the judge by default, and a check of the judge against human grading.
- Upstream: filed openminion#1184–#1187, live numbers on #719, and evidence on #1170 pointing to #1087
  (15 Dec); the team confirmed our #719 and #1170 evidence the same day, and another contributor opened
  fix PR #1194 for #1170; corrections posted on [#1184](https://github.com/openminion/openminion/issues/1184#issuecomment-7770940017) and [#1185](https://github.com/openminion/openminion/issues/1185#issuecomment-7770941051) (16 Dec). F7 (raw tool-call JSON
  shown to the user) was filed as openminion#1219 on 16 Dec. Possible follow-up: a patch
  exposing the selected skill ids in run metadata (#1187).
