# What We Learned

1. **Let code compute, let the model explain.** Every number in the report comes from deterministic signals. The model only writes the summary, so a model mistake cannot change a label. This is what made a 3B local model usable.
2. **Shape the tool output for the model you have.** Totals plus flagged items only, with item numbers written as "PR #103" and not as bare integers. Each of these removed a class of small-model errors we saw in real runs.
3. **Plan for unusable turns.** On a small local model a single turn gave a usable reply in 9 of 20 tries (see BUILDING_BLOCKS_TESTED.md). Retrying is cheap, and a fallback that still produces the report means the user never gets nothing.
4. **Product feedback for OpenMinion:**
   - Expose "unverified" and "tool skipped" as statuses, not only as reply text.
   - Make `echo` honour `forced_tools` (or say it doesn't), so tool wiring can be tested in CI.
   - Let a forced tool satisfy the freshness contract.
   - Allow a separate, stronger model for the closure judge, or let read-only turns skip it.
   - Document that the reply is prefixed with the agent name, and fix the dangling memory record that every run logs.
5. **Relevance to Cortensor builders.** Spam Sentry runs fully local with no key. Pointing the same `agents.json` at the `cortensor` provider (Portal) is a config change, not a code change, which makes it an easy way to compare a hosted Cortensor model with a 3B local model on the same deterministic task.
