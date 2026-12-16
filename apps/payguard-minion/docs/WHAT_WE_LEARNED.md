# PayGuard Minion - What we learned

## What we learned

- For money-moving agents, the model proposes and **code disposes**:
  policy checks must be deterministic tools the model cannot argue
  with, and the write tool must sit behind human approval.
- Audit blocked attempts, not just successes — the refusals are the
  product.
- Force the safety check as the first tool call; do not rely on the
  model remembering to check.
- Duplicate-check your bug reports before filing; the tracker moves
  fast during a hackathon.
