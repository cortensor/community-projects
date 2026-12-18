# repo-pulse

An OpenMinion 0.1 Python SDK agent that turns a GitHub repository's
health into a ranked action brief: pulse score (0-100), issue staleness,
label coverage, bug load, PR merge throughput, contributor concentration,
and release/push recency — then the top actions a maintainer should take.

Built for **Cortensor Hackathon #5**. Distinct from deadline-scout:
that agent triages dated registries; this one audits live repo state.

## Design

Every number is deterministic code over the GitHub public API (or a
saved snapshot). The OpenMinion `Agent` only narrates over the fixed
pulse table through read-only tools (`get_pulse`, `submit_brief`), so a
small/free model cannot invent metrics.

## Run it

```bash
python3 repo_pulse.py --repo cortensor/community-projects   # live, no token
python3 repo_pulse.py --snapshot samples/snapshot.json       # offline sample
python3 repo_pulse.py --snapshot samples/snapshot.json --json
```

Agent narration (needs a configured provider):

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/openminion setup --no-chat
.venv/bin/python repo_pulse.py --repo owner/name --agent
```

Tests (no dependencies): `python3 -m pytest tests -q` or run the test
functions directly.

## Verified run (2026-12-18)

Live snapshot of `cortensor/community-projects` saved to
`samples/snapshot.json`; deterministic brief in `demo/transcript.txt`
(score 80/100 B; 46/50 sampled closed PRs merged; no tagged release).
Tests 4/4 pass (`demo/tests.txt`). OpenMinion SDK 0.1.27 installed and
the `--agent` path executed end-to-end with the echo provider; a free
hosted model endpoint failed in the provider layer
(`InvalidURL: Invalid port` — see `docs/WHAT_WE_LEARNED.md`), so agent
narration is verified as wiring, not as model output. We state that
plainly rather than claim a model run we did not get.

MIT license.
