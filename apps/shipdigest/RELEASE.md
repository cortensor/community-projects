# Release Notes – ShipDigest

## v0.1.0 – 2026-12-05
- Initial release for Cortensor Hackathon #5.
- Release-digest agent on the OpenMinion 0.1 Python SDK
  (`openminion.api.Agent`, pinned `openminion==0.1.24`).
- Working example: `agent.py` + `sample_CHANGELOG.md`, echo-provider
  run completes end-to-end with persisted session and memory capture.
- Findings diary: 9 findings, including a total-severity real-provider
  `InvalidURL` bug confirmed on 0.1.24 and 0.1.25, with a standalone
  repro (`docs/REPRO-invalid-url.md`).
- Demo video (82 s) in the source repository.
- MIT license.
