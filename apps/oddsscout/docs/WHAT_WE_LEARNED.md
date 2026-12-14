# What We Learned — OddsScout

OddsScout mirrors a workflow we actually run daily: scan free contests,
drop the paid/closed/already-entered ones, rank the rest by win odds
(paid places ÷ participants) instead of headline prize pool. Building it
on OpenMinion 0.1.26 with a local qwen2.5:1.5b taught us where the SDK
helps, where it gets in the way, and what we would ask for next. Every
item below comes from a run we actually did; the spike log is in
`SPIKE.md`.

## The one design rule that mattered

**The model never does arithmetic.** The 1.5b model extracted contest
fields from unstructured announcements reliably, but when asked to
explain, it invented a win rate (claimed 1/1200 = 0.833%; truth
3/1200 = 0.25%) and credited a tool that never produced that number.
So OddsScout splits responsibilities hard:

- Model: extract fields, write the brief from pre-computed numbers.
- Deterministic code: odds, expected value, filtering, ranking, dedup —
  exact, unit-tested, reproducible without a model at all.

This split is the difference between a demo and a tool we trust daily.
We would love the SDK to make this pattern first-class (below).

## Actionable feedback, in priority order

1. **Expose the raw reply when structured-output validation fails.**
   Our model returned correct fields wrapped in `{"contest": {...}}`;
   `output_type` coercion rejected it and discarded the text, so we
   could neither salvage nor show the model its own mistake. Unwrapping
   single-key objects and returning raw text + validation error would
   have saved a full debugging cycle. (We now parse tolerantly
   ourselves and retry once with the error as feedback — that retry
   loop belongs in the SDK.)

2. **Let callers turn the freshness classifier off.** A contest
   announcement was misrouted as a live-data sports/finance question
   and refused. Batch text-processing agents know their input is
   self-contained; a `freshness="off"` switch (per agent or per run)
   beats discovering that a magic prompt prefix is required. If the
   classifier must run, don't let a very small model veto the turn.

3. **Harden provider HTTP against real-world proxy env vars.** A common
   `NO_PROXY` value containing `[::1]` crashed the local provider with
   `InvalidURL: Invalid port: ':1]'`. Loopback providers should ignore
   proxy settings, and env-parse failures should name the variable.

4. **Make long turns observable.** Local turns took 1–3 minutes,
   including silent provider retries after HTTP 500s (the retries
   themselves worked well). A progress callback or per-call timing in
   the result object would let batch agents log, time out, and demo
   honestly instead of staring at a blank terminal.

5. **Document the approval callback contract where people look.**
   `approval_callback(tool_name, args, approval_id) -> bool` worked
   exactly as hoped once we had the signature, but we found it by
   reading behaviour, not docs. One example in the getting-started
   guide — dangerous tool + callback + forced tool — is the whole
   human-in-the-loop story; it deserves top billing.

6. **Bless the "model extracts, code computes" pattern.** A documented
   recipe (schema-validated extraction → deterministic core → model
   explanation over pre-computed facts) would steer builders away from
   the most common small-model failure we hit: confident, wrong,
   tool-attributed arithmetic. Even a lint-style warning when a prompt
   asks the model to calculate would help.

## What we would do differently / next

- Try a hosted provider (Portal or an OpenAI-compatible endpoint) for
  the explanation step: local 1.5b is fine for extraction, but brief
  quality and latency would both improve. We deliberately stayed
  zero-credential for reproducibility.
- Use SDK memory/sessions for the entered-ledger once its durability
  story is documented; today a plain JSON file is easier to inspect,
  diff, and trust.
- Feed real contest feeds (RSS/API) instead of sample JSON; the core
  already handles the ranking/filter/dedup half unchanged.

## Bottom line

OpenMinion's building blocks — agent turns, tools, permissions,
providers — composed into a real daily workflow with surprisingly
little glue. The rough edges are all at the seams (env parsing,
classifier routing, structured-output failure handling, observability),
which is exactly where a 0.1 SDK should be spending its polish budget.
