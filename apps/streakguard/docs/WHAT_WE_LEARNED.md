# What We Learned

1. **Deterministic core, model shell.** The strongest pattern we found:
   put every number in a plain function with unit tests, expose it as a
   forced read-only tool, and let the model only explain. Judges can
   reproduce the math with `--offline`; the agent layer is where OpenMinion
   earns its place. We would recommend this shape in the quickstart itself.

2. **Approval policy is the feature, not a hurdle.** Making the only write
   tool `WRITE_SAFE` + `dangerous=True` gave us a demo moment (approve and
   deny paths) and a real safety property for free. Documenting
   `approval_callback`'s exact signature next to the capability map would
   make more builders use it.

3. **Provider errors need environment context.** Our hardest bug was not in
   our code or the SDK's logic: a `NO_PROXY` value containing `[::1]`
   crashes httpx client construction, and the resulting `PROVIDER_ERROR`
   pointed at the provider. Naming the proxy variable in that error, or
   validating proxy env at `doctor` time, would turn an hour into a minute.

4. **"Tools supported" must be tested with tools.** A free endpoint
   advertised tool support and handled plain chat, then rejected every
   request carrying a `tools` array. A `doctor --check-turn` variant that
   sends one tiny forced tool call would catch this class of failure
   before a demo does.

5. **Small agents are enough.** One workflow, two tools, one session:
   that was sufficient to exercise tools, policy, sessions, timeouts, and
   provider failure handling. The hackathon brief is right that a simple
   agent that works reliably beats a sprawling one.

6. **Timezone bugs are silent.** Our motivating bug — UTC day counting
   breaking a WIB streak — produced no error anywhere, just a missing
   bonus. Agents that report "hours until reset" in the project's own
   timezone catch a class of loss that dashboards counting UTC days miss.
