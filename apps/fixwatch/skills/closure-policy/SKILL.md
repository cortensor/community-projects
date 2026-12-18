---
name: closure-policy
id: fixwatch.closure-policy
description: Decide whether an OpenMinion issue labelled awaiting-release can close, from Fixwatch evidence.
---

# Closure policy for awaiting-release issues

Use this when asked to triage an issue number.

1. FIXED on a released wheel means the fix shipped. It does not mean the issue can close.
2. Count the remaining checklist items. An issue can close only when partial, gap and hold are all 0.
3. If any item is partial, gap or hold, the decision is KEEP_OPEN.
4. Only the maintainer closes an issue. Never say it is closed.
5. Take every number from the evidence reader. Never invent a version, PR or count.
