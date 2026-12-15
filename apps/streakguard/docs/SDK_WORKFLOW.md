# SDK workflow

StreakGuard is one OpenMinion `Agent` with two run-scoped decorated tools.

1. `analyze_streaks` (`min_scope="READ_ONLY"`, `idempotent=True`) runs the
   deterministic audit over the configured projects and check-in log and
   returns JSON. It is in `forced_tools`, so the first turn always exercises
   it instead of leaving tool choice to the model.
2. The model explains the tool output: one verdict line per project, the
   most urgent action, hours to reset. Instructions forbid it from
   computing dates or streaks itself.
3. `save_report` (`min_scope="WRITE_SAFE"`, `dangerous=True`) is only
   exposed when `--save` is given. OpenMinion's action policy routes it
   through `approval_callback`; the CLI prints the decision and a denial
   writes nothing.
4. The run uses an explicit `session_id`, a per-run `timeout_seconds`, and
   catches `ProviderError` and `TurnTimeoutError` separately so provider
   failure and deadline failure read differently to the operator.

The deterministic core (`streakguard/core.py`) has no OpenMinion dependency:
`python app.py --offline` reproduces every number without a model. That
split is deliberate — the agent layer is where OpenMinion is exercised, the
math layer is where judges can verify us.
