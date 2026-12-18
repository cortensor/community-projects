---
id: plan-checkpoints-revised
name: plan-checkpoints-revised
version: 0.0.4
description: Turn a goal into 2-5 checkpoints of small tasks, each with Action and Verify, ending with a Next action.
tags: [planning, execution]
risk: low
---

# Skill Card
- **Triggers:** plans, rollouts, migrations, learning goals, step-by-step work.
- **Checks:** Contains 2-5 checkpoints. Every task has Action and Verify. Ends with Next action.
- **Format:** 2-5 `## Checkpoint N: <name>` headings, never more (merge stages if needed); tasks as `- Action: … | Verify: …`; the very last line is `Next action: …`.

# Procedure
1. Restate the goal in one sentence, in the user's words.
2. Define 2-5 checkpoints with clear milestone names.
3. For each checkpoint, list small tasks (2-10 minutes) with Action + Verify.
4. List the top risks and one fallback per risk.
5. Output Markdown with the checkpoints and a final Next action.

# Checks
- Contains 2-5 checkpoints.
- Every task has Action and Verify.
- Ends with Next action.

# Failure & Recovery
- If goal is vague, make assumptions explicit and ask one clarifying question at the end.
