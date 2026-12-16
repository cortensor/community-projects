# GitHub issue drafts — NOT filed yet

These are ready-to-file drafts for the OpenMinion repository, prepared
during Cortensor Hackathon #5. They have **not** been filed: filing needs
the project owner's GitHub account. Each draft is self-contained (title,
environment, repro, expected vs actual, IDs where captured) so it can be
pasted into a new issue as-is. The repro scripts referenced live in
`../repros/`.

| Draft | Finding |
| --- | --- |
| `01-forced-tools-write-approval.md` | `forced_tools` + `WRITE_SAFE` tool: approval callback never invoked |
| `02-echo-forced-tools-and-typed-output.md` | Echo provider silently no-ops `forced_tools`; `output_type` + echo raises a schema validation error |
| `03-subagent-tool-inheritance-envelope.md` | Subagent inheriting parent tools can return `[system: UNEXECUTABLE_TOOL_ENVELOPE]` |
