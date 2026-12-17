# Project Status – ShipDigest

**Maintainer:** @mbahmusang
**Current Version:** v0.1.0
**Status:** Active (Cortensor Hackathon #5 submission)

---

## Current State

- Submitted on DoraHacks: https://dorahacks.io/build/53327
- Source: https://github.com/mbahmusang/shipdigest (MIT)
- Echo-provider run completes end-to-end (session + memory persisted,
  814 ms on the test machine).
- Demo video (82 s) ships in the source repo at `media/demo.mp4` and
  shows the echo run and the real-provider failure honestly.

## Next Steps

- Re-test the real-provider path once the SDK InvalidURL bug
  (`docs/REPRO-invalid-url.md`) is fixed upstream.
- Add a decorated file-reading tool so the agent fetches the changelog
  itself instead of receiving it inline; test the approval flow for the
  digest file write.

## Known Issues

- Every real model provider (Ollama, OpenAI) fails before the first
  HTTP request with `ProviderError: InvalidURL: Invalid port: ':1]'`
  on openminion 0.1.24 and 0.1.25 on our test machine. Full repro and
  ruled-out causes: `docs/REPRO-invalid-url.md`.
- `openminion setup --provider echo` rejects the echo preset while
  `openminion config init --provider echo` accepts it.
