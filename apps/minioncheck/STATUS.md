# Status

- **Current Version:** `0.1.0`
- **Status:** Active / Hackathon #5 Submission Ready
- **OpenMinion SDK Tested:** `openminion==0.1.24`
- **Live Model Verified:** `gemini-3.5-flash-lite` (via OpenMinion `gemini` provider preset)
- **Test Suite:** 6/6 unit tests passing (`pytest -v`)

## Known Rough Edges
- `openminion setup --provider gemini` defaults to `gemini-3.6-flash`, which timed out (`ReadTimeout`) on the OpenAI-compatible endpoint; use `gemini-3.5-flash-lite` instead.
- `Agent(..., output_type=TriageReport)` requires explicit JSON schema keys in `instructions` for smaller/free models to avoid Markdown fallback.
