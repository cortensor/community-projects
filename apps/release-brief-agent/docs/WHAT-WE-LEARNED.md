# What We Learned

Kickoff notes, 2026-12-12. Updated as the build progresses; feedback is
written to be actionable for the OpenMinion/Cortensor teams.

## Design lessons (from building against the 0.1.25 SDK docs)

1. **Exact work belongs in tools, narrative in the model.** Release notes
   fail when a model recounts or re-groups commits. Forcing one
   deterministic `summarize_commits` tool call (`forced_tools`) and letting
   the model only narrate that JSON makes the output auditable — and makes
   the demo verifiable by judges without trusting the model.
2. **`min_scope` + `idempotent` on `@tool` is good friction.** Declaring
   `READ_ONLY` forced us to keep the tool pure, which is exactly why it is
   unit-testable without a provider. More examples showing scope choices for
   write tools (and the approval flow they trigger) would help builders.
3. **Lazy SDK import pays off.** Keeping `openminion` out of the tool/test
   import path means CI for the deterministic layer runs anywhere, and a
   missing SDK produces one clear install message.

## Product feedback

- **Restricted-network install:** behind an egress proxy that cuts parallel
  connections, `pip install openminion==0.1.25` fails repeatedly with
  `ProxyError: RemoteDisconnected` during metadata fetches, while a
  single-file download works. A documented fallback (e.g. pinned wheel +
  `--no-deps` guidance, or a concurrency note) would unblock hackathon VMs.
- **Demo-validity signal:** echo mode is documented as wiring-only, but
  builders under deadline pressure can still ship it by mistake. A loud
  `doctor` verdict distinguishing "wiring OK" from "real model turn OK"
  would raise submission quality across the hackathon.
- **Submission repo timing:** the Hackathon #5 page still says the
  submission repository URL "will be added". Publishing it early (even
  empty) lets builders prepare PRs and follow/star in one pass.

## Open questions for the team

- Is there a recommended provider/model pairing known to handle
  `forced_tools` reliably for small demos?
- Any guidance on expected RAM footprint of the runtime for tiny VMs
  (this build targets <2 GB available)?
