# Project Status

**Date:** 2026-12-13
**Version:** v0.1.0, active

## Verified on OpenMinion 0.1.26

| Check | Result |
|---|---|
| Automated tests | 42 pass (32 unit, 10 integration) |
| Camit audits itself | no HIGH finding |
| Five scored runs on `openai/gpt-4.1-mini` | 2 passed every check; the other 3 missed only the specific fix for every HIGH finding in the model's notes |

## Known issues

- It supports OpenMinion only.
- It is not a full sandbox. The network guard covers the audited Python process only, so audit only code you trust.
- It does not call the audited agent's tools, so tool-result limits are measured generically.
- macOS and native Windows are untested. On Windows, use WSL.

## Not tested

Skills, tasks and scheduling, a handoff carried out from start to finish, Cortensor Portal and Gemma4.

## Next

- Submit the fix for openminion/openminion#1125 if the maintainer approves the design.
- Follow the maintainer's decision on openminion/openminion#1126.
