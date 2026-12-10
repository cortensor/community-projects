# AGENTS.md

## Project recovery
Read `docs/PROJECT_CONTEXT.md` before acting. Repository evidence outranks documented state; if they disagree, report it.

## Evidence rules
- Never claim a test, build, deployment or Portal run succeeded unless it was actually run; record exact commands.
- MOCK runs (scripted model) validate the harness only and must stay labelled MOCK everywhere.
- Never present Layer A observations as confirmed vulnerabilities without maintainer acknowledgement.
- Security-relevant SDK findings are disclosed privately to the OpenMinion maintainers first.

## Commits
No co-author or assistant attribution lines in commits. Do not push, publish or submit without explicit approval.

## Do not
Store secrets (CORTENSOR_API_KEY etc.) in the repo. Touch anything outside the scratch workspaces from fixture tools.
