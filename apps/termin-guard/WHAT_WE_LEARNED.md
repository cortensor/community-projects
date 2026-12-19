# What We Learned

1. **Deterministic tools + model explanation is the right split for money.**
   The agent was reliable exactly where the tool decided numbers and the model
   only explained. OpenMinion's READ_ONLY vs dangerous tool classification
   maps cleanly onto "check" vs "write report".
2. **First-run friction is config, not code.** Empty-config validation, the
   profile-name-as-id trap, and dual timeouts (90s turn vs provider) each cost
   a failed run. A `openminion init` that emits a valid minimal catalog +
   zero-key provider would remove most of it.
3. **Zero-key reproducibility matters for judging.** A public OpenAI-compatible
   endpoint let us show a real model run with no keys and no payment; Portal
   access being optional (per docs) is the right call, and a documented
   zero-key demo path in the SDK quickstart would help every builder.
4. **Error messages should name the user's own identifiers.** The
   UnknownProfileError quoted a display name as if it were an id; quoting the
   dict key the user actually passed would self-explain.
5. **Proxied/CI environments are real.** IPv6 `NO_PROXY` entries breaking
   provider HTTP will hit corporate and sandboxed builders first; sanitize
   proxy env or wrap the error with the offending variable.
