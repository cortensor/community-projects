This `SKILL.md` is a modified copy of OpenMinion's example skill `plan-checkpoints`
(https://github.com/openminion/openminion/tree/main/examples/skills/plan-checkpoints),
Copyright 2026 OpenMinion Contributors, licensed under the Apache License 2.0
(`../LICENSE-APACHE-2.0.txt`; OpenMinion's NOTICE: `../NOTICE-OpenMinion.txt`).

Changed by the Rehearsal authors, 15 Dec 2026, following what Rehearsal found about the original:

- The Skill Card now carries the skill's three checks word for word and the output format, because in a
  plain SDK turn OpenMinion delivers only about 120 tokens of a skill (the Card and part of Step 1), and
  the original's Checks never reached the model. Version 0.0.4's format line also says "2-5 … headings,
  never more (merge stages if needed)"; it pushes the Procedure out of the delivered block.
- Trigger phrases moved into the Card's `**Triggers:**` line, which the skill picker does see;
  `when_to_use` is not shown to the picker. Front-matter keys OpenMinion ignores were removed.
- `id`/`name` changed to `plan-checkpoints-revised`, a valid Agent Skills name; `tools: [file.write]`
  removed (the plan is answered inline).
- The Procedure's five `## Step` headings became a numbered list with the same content (OpenMinion
  flattens the headings and warns about each one).

The Checks and Failure & Recovery sections are unchanged, so both versions are graded on the same checks.
