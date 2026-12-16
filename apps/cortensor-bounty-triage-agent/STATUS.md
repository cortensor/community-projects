# Project Status

- **Version**: `0.1.0`
- **Status**: Submission candidate for Cortensor Hackathon #5
- **OpenMinion SDK Tested**: `openminion==0.1.27`
- **Test Suite**: `python -m pytest -v` (21/21 unit & workflow contract tests passing)
- **CI**: GitHub Actions workflow (`.github/workflows/ci.yml`) running `pytest` and `repro_sdk_finding.py`
- **Live Model Verification**: Verified end-to-end on both contested (`Feel-ix-343/markdown-oxide #274` -> `SKIP`) and uncontested (`Feel-ix-343/markdown-oxide #541` -> `GO`) live GitHub issues with `Verdict Source: LLM (Parsed JSON)`.

## Reliability notes

An additional run against both issues returned a task clarification beginning with `default: I could not safely update the task conditions`. After the retry, both results were marked RULE_FALLBACK. They are excluded from the model success examples. HTTP 200 alone does not establish a valid verdict.

Each new attempt now supplies a fresh session ID and a complete issue snapshot. This isolates unrelated tasks. The parser accepts the default console prefix while still requiring valid JSON and a matching repository and issue number. Offline contract tests cover session separation, the prefix and a rejected reply. A new live run is still needed to assess the effect on this endpoint.

## Next steps

Measure first-attempt success, retries and fallback rates across providers. Add linked pull request and assignment checks before extending the recommendation beyond competition level.
