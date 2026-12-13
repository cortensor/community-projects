# What We Learned — WebBrief

## Anchor the final report to tool outputs, not model prose

The free-tier model (`nvidia/nemotron-3-ultra-550b-a55b:free` via
OpenRouter) occasionally slips a detail into the brief that is not
exactly in the source text. The workflow therefore requires the
final reply to quote WORDS, TOP_KEYWORDS, and the saved file path
straight from tool outputs. That one design choice turned an
unreliable narrator into a verifiable report, and it is the
pattern we would reuse for any small-model agent.

## The freshness classifier can hijack research-shaped prompts

OpenMinion's built-in freshness classification misjudged a
research-style question prompt and damaged the final reply in an
early run. Framing the demo prompt as explicit document-processing
steps, with an instruction to answer only from tool outputs,
produced clean runs. Actionable feedback: when the classifier
reroutes or rewrites a turn, surfacing that decision in the run
log (the way policy decisions are already logged) would make this
far easier to diagnose than comparing final replies.

## Headless runs need a first-class non-interactive policy path

The interactive confirmation gate is a sensible default, but a
scripted agent's first run ends with no tool executed and an error
that does not name the config that fixes it. Documenting
`action_policy` with a minimal headless example next to the
quickstart, and naming it in the confirmation error, would remove
the single biggest onboarding detour we hit.

## Turn timeouts should account for tool chains

The default 90-second turn timeout was consumed by three tool
calls plus free-tier model latency; the run failed on the final
completion after all real work had succeeded. Either a higher
default for tool-using agents, a per-step budget, or a warning
when elapsed time approaches the cap would prevent "everything
worked, then it timed out" as a first-run experience.

## Small and reliable beats broad

WebBrief uses three tools, one write path, and no memory or
delegation, and it runs end to end for $0 on a free model. The
constraint that shaped it most was the free tier's 50
requests/day, shared across feasibility tests, build runs, and
the demo recording. Budgeting model calls like a scarce resource,
and proving the workflow once cleanly instead of iterating in
public, is what made the submission reproducible.
