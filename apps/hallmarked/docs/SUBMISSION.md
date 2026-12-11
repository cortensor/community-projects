# Submitting to Cortensor Hackathon #5

Submissions are pull requests to https://github.com/cortensor/community-projects (base `main`), one
folder per project under `apps/`. Deadline: December 18, 2026, Pacific Time (docs.cortensor.network).
These steps are done by a person; nothing here posts on its own.

## 1. Before the pull request

- [ ] Make https://github.com/Mramaran/hallmarked public.
- [ ] Record the 1–5 minute demo video and put its link (or file) in the body below.
- [x] License: MIT, matching the shared license of that repository.

## 2. The branch

```bash
gh repo fork cortensor/community-projects --clone
cd community-projects
git checkout -b dev-<your-github-user>
mkdir -p apps/hallmarked
# copy the project without job folders, private keys, .env or unpublished issue drafts:
rsync -a --exclude .git --exclude .venv --exclude jobs --exclude .env --exclude 'keys/*.key' \
  --exclude canary-runs --exclude 'spikes/issues/*-proposal*.md' /path/to/hallmarked/ apps/hallmarked/
```

Add this entry to the root `PROJECTS.yml` (replace the owner handle):

```yaml
- name: hallmarked
  category: apps
  owner: "@<your-github-user>"
  collaborators: []
  status: active
  created: 2026-12-06
  version: v0.1.0
  tags: [openminion, code-review, evidence, agents, hackathon-5]
```

Commit, push the `dev-<user>` branch to your fork, and open the pull request against `main` with the
title and body below.

## 3. Pull request

Title: `[Hackathon #5] feat(apps): add hallmarked (v0.1.0, openminion==0.1.25)`

Body:

````markdown
## Hallmarked: checked, judged and signed code reviews on OpenMinion

**Hackathon:** Cortensor Hackathon #5 · **SDK:** `openminion==0.1.25`
**Source repository:** https://github.com/Mramaran/hallmarked
**Demo video:** <link>

### What it does

Hallmarked runs several OpenMinion reviewer agents on a pull request or issue, keeps only the findings
that survive mechanical checks against the code and two judges on different providers, and writes a
signed, hash-chained evidence bundle that anyone can verify and replay offline with `hallmarked verify`.

### Real-model evidence

`evidence/probe-live` (2026-12-09, Gemini free tier and OpenRouter `:free` models), verified in CI
against the pinned key `keys/hallmarked.pub`:

| | Gemini | OpenRouter |
|---|---|---|
| worked | execution, tools | execution, tools |
| worked with workaround | structured output (#1004), MCP, tasks | structured output (#1004), MCP, tasks |
| failed on provider quota | delegation, diagnostics, memory, permissions, sessions, skills | delegation, diagnostics, memory, skills |
| failed, cause unconfirmed | none | permissions, sessions |
| not run | daemon (no daemon) | daemon (no daemon) |

Free tiers only: the quota failures are not results about the blocks.

### Submission checklist

- [x] Public source repository and README with setup and run instructions
- [x] SDK workflow explanation: `docs/SDK_WORKFLOW.md`
- [x] Working example: the README walkthrough (`check` and `verify`) and `hallmarked probe`
- [ ] Demo video, 1–5 minutes
- [x] Building Blocks Tested: `docs/BUILDING_BLOCKS_TESTED.md`
- [x] What We Learned: `docs/WHAT_WE_LEARNED.md`
- [x] `STATUS.md`, `RELEASE.md`, `PROJECTS.yml`

### Feedback for the OpenMinion team (details in the two notes)

- `output_type=list[...]` returns a list of characters with no error (openminion/openminion#1004).
- `doctor --check-turn` reports a quota failure the same way as a broken setup.
- `cron run` without a daemon leaves the run `queued` with no message.
- MCP publishing needs an explicit `include_tools`, and plugin tools are listed as
  `openminion.tool.plugin.<name>.*`; neither is documented.

### Not done

Live `review --pr`, `triage`, canaries and `report` (implemented, tested offline). Paid-tier rerun of the
quota-limited probes. No Cortensor Portal run.

### Run it

```bash
cd apps/hallmarked
uv sync
uv run pytest -q
uv run hallmarked verify evidence/probe-live --public-key keys/hallmarked.pub
```
````
