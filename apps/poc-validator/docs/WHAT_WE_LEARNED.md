# What We Learned

1. **Approval is the right primitive for security agents.** A PoC validator is
   only trustworthy if untrusted code cannot run silently. OpenMinion's
   approval callback made that boundary explicit and demoable.
2. **The model should propose; the app should decide.** For reproduction
   checks, observed output is stronger evidence than model prose. Keeping the
   final CONFIRMED / NOT CONFIRMED decision in deterministic app code made the
   workflow safer and easier to test.
3. **Structured output needs a failure path.** Free models sometimes complete
   the tool workflow and then fail the final JSON format. A declared marker
   plus observed output is a practical fallback that does not fake success.
4. **Memory needs a visible proof path.** Our probes could not distinguish
   session recall from file quoting. A small official memory smoke test with
   expected output would help builders verify this block quickly.
5. **Provider/model naming should fail early with guidance.** Sending a
   provider-prefixed model ID produced a provider 400; a local validation
   message naming the expected format would save a debugging cycle.
6. **Tool scope names are load-bearing.** `WRITE` is not a valid scope and
   `POWER_USER` silently never executed our tool after approval;
   `WRITE_SAFE` is the scope that both gates and runs.
