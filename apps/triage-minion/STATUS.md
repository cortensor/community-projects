# TriageMinion — Status

- **Status:** active
- **Version:** v0.1.0
- **Built for:** Cortensor Hackathon #5 (OpenMinion SDK)
- **Source repository:** https://github.com/Bidan11/triage-minion
- **Demo video (2:22, public):** https://youtu.be/CatYoPCl5io

## What works

- Live GitHub issue fetch (`--github owner/repo`, public REST API) and
  JSON-file input.
- Model-led classification through the OpenMinion SDK: the model reads
  issues via the paged `get_issue_page` tool and records each decision
  (category, priority P0–P3, labels, missing information, reason) through
  the structured, enum-validated `record_triage` tool.
- `save_report` renders a Markdown report from the recorded decisions and
  refuses to save while any decision is missing.
- Deterministic fallback rules fill gaps a model run leaves, disclosed in
  the report's "Repaired entries" section — a run is never silently partial.
- Offline mode (`--offline`) reproduces the report shape with no key and
  no network.
- 35 offline tests: `python -m pytest -q`.

## Known limits

- Verified with free OpenRouter models; a free model sometimes stops
  early, which is why the disclosed repair path exists (see
  `report.live-model*.md` for the contrast between runs).
- Applying labels/comments to a real repository is a separate, explicit
  step (`github_actions.py`): dry-run by default, owner's own repos only.
- Built and tested with OpenMinion SDK 0.1.20 (pinned in
  `requirements.txt`).

## Roadmap

- Re-verify against newer OpenMinion SDK releases.
- Optional scheduled runs for a maintainer's own repository.
