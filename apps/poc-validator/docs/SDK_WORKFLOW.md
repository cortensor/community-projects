# SDK workflow

PoC Validator uses OpenMinion as the agent runtime, not as a text wrapper:

1. `read_file` is registered with `@tool(min_scope="READ_ONLY")` so the model
   can inspect the report and PoC without write access.
2. `run_poc` is a write/execute tool. It only runs after the operator approves
   the exact action through `approval_callback`.
3. The agent runs in a named session and is forced to start with `read_file`.
4. The model proposes a structured verdict, but the application validates it
   and independently checks the observed PoC output. The app check wins.
5. If the model completes the tool workflow but returns non-JSON prose, a
   deterministic fallback uses the report's declared expected marker and the
   observed output. It refuses to decide when there is no PoC output.

The security boundary is deliberate: untrusted PoC code is never executed
without human approval, runs in a subprocess with a 30-second timeout, and
the demo target is localhost-only.
