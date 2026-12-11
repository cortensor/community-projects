# Submission to Cortensor Hackathon #5

Submitted on 2026-12-11 as [cortensor/community-projects#165](https://github.com/cortensor/community-projects/pull/165):
`[Hackathon #5] feat(apps): add hallmarked (v0.1.0, MIT, openminion==0.1.25)`, from the fork branch
`Mramaran:dev-Mramaran` into `main`. Deadline: December 18, 2026, Pacific Time (docs.cortensor.network).

## Before the pull request

- [x] https://github.com/Mramaran/hallmarked made public (2026-12-11).
- [x] Demo video (110 s): committed with the submission as `docs/demo/hallmarked-demo.mp4`. It includes a
      live `probe` run against Gemini and OpenRouter, recorded on 2026-12-11.
- [x] License: MIT, matching the shared license of that repository.

## What the pull request contains

One commit, adding `apps/hallmarked/`:

- Every file this repository tracks, except `.github/`, because CI does not run in a nested folder. Ignored files
  such as `.env`, private keys and `jobs/` are not tracked, so they are not included.
- `PROJECTS.yml`, in the app folder rather than at the repository root. The repository's template and the other
  Hackathon #5 submissions put it there.
- `docs/demo/hallmarked-demo.mp4`. This file is not in this repository, which keeps it out of git history.

The `PROJECTS.yml` entry:

```yaml
- name: hallmarked
  category: apps
  owner: "@Mramaran"
  collaborators: []
  status: active
  created: 2026-12-06
  version: v0.1.0
  hackathon: "Cortensor Hackathon #5"
  license: MIT
  sdk: "openminion==0.1.25"
  repository: "https://github.com/Mramaran/hallmarked"
  demo_video: "docs/demo/hallmarked-demo.mp4"
  summary: "Checked, judged and signed code reviews on OpenMinion: reviewer agents on a pinned snapshot, mechanical checks against the code, two cross-provider judges, and a signed hash-chained evidence bundle anyone can verify offline."
  tags: [openminion, code-review, evidence, agents, hackathon-5]
```

The pull request body, with the checklist, the live-probe table, feedback for OpenMinion and the "Not done"
list, is on the pull request itself.

## Updating the submission

The submission is a copy, so changes made here do not reach the pull request on their own. After changing
this repository, copy it into the fork checkout (a clone of `Mramaran/community-projects` on branch
`dev-Mramaran`, next to this repository) and push. The pull request picks up the new commit:

```bash
cd community-projects
(cd ../hallmarked && git ls-files | grep -v '^\.github/') | rsync -a --files-from=- ../hallmarked/ apps/hallmarked/
git add apps/hallmarked
git commit -m "chore(apps): update hallmarked"
git push origin dev-Mramaran
```

The copy never deletes anything. To remove a file from the submission, delete it in `apps/hallmarked` too.
