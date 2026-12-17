#!/usr/bin/env python3
import json, urllib.request, urllib.error
env = {}
for l in open('/home/ubuntu/.hermes/secrets/master.env'):
    l = l.strip()
    if l and not l.startswith('#') and '=' in l:
        k, v = l.split('=', 1)
        env[k] = v
headers = {'Authorization': 'Bearer ' + env['GITHUB_TOKEN'], 'Accept': 'application/vnd.github+json',
           'User-Agent': 'hermes', 'Content-Type': 'application/json'}
pr_body = """## ReproMinion — turn a bug report into a runnable failing test

ReproMinion is an OpenMinion 0.1 SDK agent that takes a GitHub issue, drafts a minimal reproduction (structured `ReproPlan`), runs it in a sandbox against a pinned package version, and returns a deterministic verdict (`REPRODUCED` / `NOT_REPRODUCED` / `INCONCLUSIVE`) with `repro.py`, `REPORT.md` and `verdict.json`. A publish-comment tool is approval-gated and never auto-posts.

### Real-model run (evidence)
- `openminion/openminion#1219` -> **REPRODUCED** on `openminion==0.1.27` (TokenRouter `deepseek/deepseek-v4.1-flash-1214-free`; planner turn 199.9 s; sandbox exit 1; deterministic re-run identical) — `demo/RUN_MANIFEST.json`, `demo/1219/*`.
- `pytest -q` -> 85 passed, 1 skipped (real-model integration gated).

### OpenMinion building blocks exercised
Agent + `@tool` scopes/forced_tools, structured output, sessions, memory, skills (`issue-reproduction`), bounded verifier subagent, approval callback, streaming progress, ProviderError fallback, `doctor` diagnostics. Details: `BUILDING_BLOCKS_TESTED.md`, `WHAT_WE_LEARNED.md`, `docs/SDK-WORKFLOW.md`.

### Building-block findings (independent 0.1.27 audit, filed upstream)
- #1242 — `status tokens`/`status context-trace`/`debug timeline` reject session ids `sessions show` finds -> fix PR #1251
- #1243 — `plugins install --root` enables an undiscoverable plugin and breaks `plugins list` -> fix PR #1250
- #1244 — `sessions expire --at not-a-date` succeeds and persists the invalid value -> fix PR #1249
- (also documented: `setup --json` rejected outside `--list-providers`; `run --image <missing>` reports internal FileNotFoundError; "what worked well" list in WHAT_WE_LEARNED.md)

### Links
- Public source repo: https://github.com/gopanihitansh5-collab/reprominion
- Demo video (1–5 min): link TBD (will be added before the DoraHacks deadline)
- Owner: @gopanihitansh5-collab
"""
payload = {
    'title': '[Hackathon #5] feat(apps): add reprominion (v0.1.0, MIT, openminion==0.1.27)',
    'head': 'gopanihitansh5-collab:hackathon5-reprominion',
    'base': 'main',
    'body': pr_body,
}
req = urllib.request.Request('https://api.github.com/repos/cortensor/community-projects/pulls',
                             data=json.dumps(payload).encode(), method='POST', headers=headers)
try:
    r = urllib.request.urlopen(req, timeout=30)
    d = json.load(r)
    print('PR #%s %s' % (d['number'], d['html_url']))
except urllib.error.HTTPError as e:
    print('ERR', e.code, e.read(600).decode('utf-8', 'replace'))
