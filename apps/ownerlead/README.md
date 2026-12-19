# ownerlead

An owner-posted lead finder built on the OpenMinion 0.1 Python SDK, plus an honest test of how far a small hosted model can be trusted with it. Synthetic data only.

- Source repository: https://github.com/sollid-web/leadminion
- Demo video (about 2.5 minutes): https://youtu.be/k2ARDOsbxkQ
- Building Blocks Tested: github.com/sollid-web/leadminion/blob/main/BUILDING_BLOCKS_TESTED.md
- What We Learned: #github.com/sollid-web/leadminion/blob/main/WHAT_WE_LEARNED.md
- DoraHacks build: Cortensor Hackathon #5, "ownerlead"

Run it: `pip install -e "./ownerlead[dev]"`, then `make test`, `make baseline`, `make baseline-heldout` (no key needed). See the source repository README for model runs.

Headline result: on 30 unseen synthetic listings, keyword rules got 10/30 and the model (v0.8, one run) got 26/30. On the development set the v0.8 run scored 12/30 because 6 of 10 batches failed on timeouts and network errors, so that is not a clean result. Full caveats are in the source repository's FINDINGS.md.
