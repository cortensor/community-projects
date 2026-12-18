# What We Learned

1. **Force the grounding tool.** Left to itself, a model will happily
   summarize a CSV it never read. `forced_tools=["analyze_log"]` plus a
   "never invent readings" instruction turned the agent from plausible-text
   generator into a brief writer grounded in deterministic analysis. This is
   the single most valuable SDK pattern for operational workflows.
2. **Deterministic core, model shell.** Excursion detection, severity and
   statistics are plain Python with tests; the model only interprets. When
   the model is weak or rate-limited, `--offline-check` still produces the
   verified analysis — the workflow degrades gracefully instead of failing.
3. **Typed output is the contract.** `output_type=HandoverBrief` made the
   report renderer trivial and validation failures explicit
   (`AgentOutputValidationError.raw_text`) instead of silently malformed.
4. **Approval belongs on the write, not the read.** Read-only tools without
   prompts + one approval-gated write matched how plant operators actually
   work: look freely, sign before filing.
5. **Sessions beat re-uploads.** The follow-up turn reused session context;
   a fresh `session_id` per shift/log keeps handovers isolated.

## Actionable feedback for OpenMinion / Cortensor

- Quickstart: show one complete approval-callback payload and one
  `WRITE_SAFE` vs `dangerous=True` decision table.
- Echo provider: warn at config/run time that echo cannot satisfy
  `output_type` or tool-choice, with the exact next command to configure a
  real model.
- Provider layer: optional request pacing (`min_interval_seconds`) and
  surfacing `Retry-After` in `ProviderError.details` would make free-tier
  and Portal-capacity demos far more reliable.
- Docs: a short "grounding pattern" page (forced tool + deterministic core
  + typed output) would raise submission quality across the builder round.
- Portal: a self-serve, rate-limited builder key (even tiny quota) would let
  every Hackathon #5 entry demo on Cortensor-backed inference instead of
  third-party free tiers.
