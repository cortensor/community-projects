# Project status

**Maintainer:** @alandebortolo
**Status:** submitted to Cortensor Hackathon #5. The BUIDL is 50461. This pull request is the copy the repository asked for.

## Current state

- `checks.py` reads a page, robots.txt, the sitemap, `llms.txt` and a missing URL. No model call.
- On 5 Dec 2026, `python3 -m unittest test_checks` ran 6 tests and finished OK.
- Before `HTTPError.close()`, `test_http_error_response_is_closed` failed: `ResourceWarning: Implicitly cleaning up <HTTPError 404: 'Not Found'>`. After the close, that test passes with the other five.
- The saved example under `examples/capegraniteconnection.com-20261028T174922Z/` is from 28 Oct 2026 (verdict ready, 11 checks). That model run was not repeated for this update.
- Demo: https://youtu.be/tVH-x62QV3I

## Known limits

- A socket warning at process exit was already printed by the local test server before this change. This update only closes the 404 response the warning named.
- The model-run limits stay the ones already written in README.md under "What We Learned". They were not measured again here.
- This update did not call the Cortensor network.
