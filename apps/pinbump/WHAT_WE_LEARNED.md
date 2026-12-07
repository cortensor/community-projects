# What We Learned

Actionable product feedback from building PinBump on `openminion==0.1.25`.

## 1. Upgrades are the next builder pain point

OpenMinion shipped 0.1.18 through 0.1.25 in 29 days. Hackathon entries already
pin anything from `>=0.1.11` to `==0.1.25`, and many use `>=`, so they float to
whatever is newest on install day. The CHANGELOG is detailed and honest, but it
is written for maintainers (internal paths, issue refs) and has no version
anchors (FINDINGS F1).

**Ask:** version headings, plus a short "Upgrade notes" block per release that
lists only public-surface changes (`Agent`, `@tool`, `subagent`, CLI groups,
config keys). PinBump would then need no date join, and humans would not need
PinBump for the common case.

## 2. "Did the agent actually do it?" needs a first-class answer

`forced_tools` that silently does nothing (F2) and a write tool behind an
approval pause mean the application must read its own state back to know what
happened. That is the right habit, and PinBump does it, but the SDK can help:

**Ask:** put `tool_calls: [{name, approved, executed}]` and
`forced_tools_satisfied: bool` in `AgentRunResult.metadata`.

## 3. Setup should separate "write config" from "have secret"

F4 blocks the template flow every hackathon project uses: commit an example
config, inject the key at run time. F5 means the first error a new user sees
when the path is wrong is an internal class name.

## 4. Small things that cost time

- `dir(openminion)` hides public names (F6).
- `"openminion: "` text prefix (F3, #1022) leaks into validation errors.

<!-- LIVE_LEARNED -->
