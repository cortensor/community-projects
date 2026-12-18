# What We Learned

1. **Deterministic exact matching is the easy half; the evidence boundary is the hard half.**  
   A zero-tolerance exact key plus a bounded candidate set kept the 3B model on five rows instead of forty. Every model proposal still had to pass the same code validator.

2. **A small local model is admissible only as an adviser.**  
   qwen2.5:3b proposed the wrong-number lookalike in the recorded run. Code rejected it because no approved alias linked 7777 and 7771. On another run it missed one of the two prefix aliases and left that row open. Both outcomes are acceptable: unknown is a valid answer, and the claim never invents evidence.

3. **A 3B model does not reliably return a whole array in one typed-output turn.**  
   The first all-row prompt returned one proposal. The fix was not a prompt hack: split the exceptions into small batches, retry omitted rows one at a time, and refuse the commit when any candidate row is still missing. This is an application guardrail; the SDK was not changed.

4. **A named, typed output still needs a safe shape.**  
   `reason` and `portal_invoice` are now optional with named defaults; the validator fills the single candidate when the model omits the invoice string. The schema's required fields were otherwise a reliable strictness check.

5. **The approval callback is the right place for the write.**  
   The commit turn had one write tool and accepted only a batch id. The callback received the exact tool name and args and could allow it once. In the recorded run the mode is `allow`, so the report says "unattended; no human prompted" rather than implying a person approved it.

6. **Record provider identity as measured data, not only as a label.**  
   `AgentRunResult` exposed `provider=ollama` and `model=brain-orchestrator`, not the concrete `qwen2.5:3b` tag. The report shows the measured fields and the operator label separately. A resolved provider/model field in the run result would remove that ambiguity for audit logs.

7. **Session reporting is not turn reporting.**  
   `sessions list` reported 98 "turns" for a session after repeated batches. That matched the known open issue about message count being labelled turns. Use the compact `sessions timeline` for evidence; treat the list field as what it is.

8. **The public sample and the real issue reports are different things.**  
   The GSTR-2B field shape was taken from a public Sandbox sample. The failure cases came from public india-compliance issues: a fixed ₹1 tolerance, a mismatched allocation, and a format drift. No code or rows were copied. The committed holdout is synthetic, which is the right default for financial data.

9. **A second pair of eyes changes the failure mode.**  
   A code review of the first draft found a stale `approved_matches.json` that could make a denied run look committed, a missed reverse-charge check, and an ITC cap checked after output. Those are now covered by tests that force the failure.

## Feedback for OpenMinion

- Add a measured, resolved provider and model tag to `AgentRunResult` (or a
  typed run manifest). `provider` and the role name are not enough for an audit
  line when a local model tag matters.
- Document the small-model pattern for typed output: chunk rows, require
  coverage, and retry only omitted rows. A reusable batch-coverage helper or an
  explicit `max_rows` guidance would save every builder the same discovery.
- Document the split between a typed decision turn and a forced tool turn.
  Combining `forced_tools` and structured output on a 3B model produced
  conversational text in testing.
- The 25% building-block score would be easier to earn if the CLI exposed the
  effective model/provider used for a run under the same `stats` or metadata
  surface that already reports token and tool counts.
