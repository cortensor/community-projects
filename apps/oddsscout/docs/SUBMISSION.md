# Submission — Cortensor Hackathon #5

- **Project:** OddsScout — free-contest win-odds scout
- **Source repository:** https://github.com/akura-vic/oddsscout
- **DoraHacks BUIDL:** https://dorahacks.io/build/54280
- **Demo video (2:13):** `docs/demo/oddsscout-demo.mp4` in this folder,
  also at https://files.catbox.moe/2q9lyn.mp4
- **SDK:** OpenMinion 0.1.26 (Python), local Ollama qwen2.5:1.5b,
  zero credentials
- **Building blocks tested:** `docs/BUILDING_BLOCKS_TESTED.md`
- **What we learned:** `docs/WHAT_WE_LEARNED.md`
- **SDK workflow:** `docs/SDK_WORKFLOW.md`

One useful, repeatable workflow: scan free contests, drop paid /
closed / already-entered ones, rank the rest by win odds (paid places
/ participants) instead of headline prize pool — a $50 contest at
5/80 = 6.25% beats a $5,000 lottery at 1/40000 = 0.0025%. The model
extracts and explains; deterministic code computes; writes are
approval-gated.
