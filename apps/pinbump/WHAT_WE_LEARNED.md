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

## 5. The guard layers decide more than the model does

The biggest surprise: most failed turns were not model mistakes. The model
called the right tools and wrote a correct answer; then a runtime guard (task
entry quote check F7, freshness verifier F8, closure judge F9/F10) replaced the
answer with a canned sentence. In the demo run that happened 12 times in 14
entries, and the caller only sees prose such as "closure judgment unavailable".

**Asks, in order of impact:**

1. When a guard replaces an answer, raise or return a typed state
   (`result.run_state == "unverified"`, `result.metadata["replaced_by"] = "closure_judge"`)
   with the guard's exception text, instead of only prose (#1021).
2. A documented per-`Agent` switch for "application mode": no freshness
   classification and no closure rewrite when the app owns verification
   (PinBump verifies by reading files back and by a skeptic subagent).
3. Never let the closure judge replace an answer when `output_type` is set,
   or validate the replacement first (#720).
4. Drop unknown `memory_use_refs` instead of failing the turn (F9).

## 6. Model choice interacts with the guards

`gpt-4.1-mini` passed none of the guards with the first design; `gpt-4.1`
passed most of them. Small models are what most builders try first (and what
Cortensor routes to), so the guards should be tested against small models in
CI, not only against the strongest one.
