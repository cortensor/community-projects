# What We Learned — actionable feedback for the OpenMinion team

Distilled from `findings/findings.md` (F1–F6, K1–K4, and this build's
additions). Each item names the smallest change that would have saved a
builder real time.

## The three that cost us the most time

1. **Make the local route work with defaults, or say why it can't.**
   The only credential-free path (Ollama) fails out of the box on
   CPU-only hardware: the provider timeout defaults to 60 s while the
   runtime composes ~3.7k-token prompts that need ~4 min of prompt
   processing at CPU speeds (K3). Either scale the default timeout for
   the local preset, or have `openminion setup`/`doctor` detect a local
   provider and warn: "raise `timeout_seconds` for CPU inference".
   A builder currently gets a generic provider error whose cause is
   three config layers away.

2. **Fix — or loudly scope — structured output on the Ollama preset.**
   `Agent(output_type=…)` is the documented pattern, and on the only
   free provider it returns prose and raises
   `AgentOutputValidationError` after ~11 minutes of compute (K2).
   The same model answers the same schema correctly at the raw API
   level, so the gap is in the turn pipeline, not the model. If the
   schema-constrained call cannot be made canonical for local
   providers, the docs for `output_type` should say which providers it
   is verified on. Our workaround (text mode + local extraction +
   Pydantic validation, `src/triageminion/parse.py`) works and is
   offered as a pattern other local builders can copy today.

3. **One timeout story, told in one place.** At least three clocks can
   kill a slow local turn — gateway 45 s, ingress 90 s, provider 60 s —
   plus the per-run `timeout_seconds` (K4). The official structured
   output example dies from one of them, uncaught. A single docs page
   listing every timeout, its config key, and which error names it
   would turn a whack-a-mole afternoon into a five-minute fix; having
   the raised error name the layer that fired would do the same for
   debugging.

## Smaller, cheap fixes

4. **Echo should not be able to fake success.** The flagship tool
   example exits 0 under `echo` while the forced tool never fires (F2).
   A result-level marker ("no model was called; plumbing only") on
   echo runs — or a non-zero exit for examples that assert a tool call
   — would prevent builders from recording demos that never ran.

5. **Export the whole public surface you document.** `MemoryBundle`
   is a top-level export; its companion helpers are not, and callers
   must source-dive to the deep submodule path (K1). Export the
   helpers next to the class, or document the import path where the
   class is introduced.

6. **Small-model guidance for modest hardware.** The local docs
   recommend an 8B model with no CPU guidance (F6). One line — "on
   CPU-only machines start with a 1.5B–3B instruct model; expect
   ~15 tok/s prompt processing" — plus the timeout note from item 1 is
   the difference between a working first hour and a dead end. This
   project's `docs/model-comparison.md` contributes measured 1.5B vs
   3B numbers on a 2 vCPU box as a starting data point.

7. **Publish process artifacts before kickoff, not after.** The
   Hackathon #5 submission repo was still unpublished six days after
   kickoff although both pages promised it before kickoff (F1);
   Portal access coordination was likewise "TBD". Builders plan
   around these dates; a placeholder repo with a README costs an
   afternoon and removes the uncertainty entirely.

8. **First-run noise.** The first successful `openminion run` prints
   an internal-looking `identity.bridge_fallback` WARNING with no
   explanation (F4). Either fix the fallback or make the message say
   "this is expected on first run".

9. **Keep presentation out of programmatic results.** Every
   `Agent.run` reply text arrives prefixed with `openminion: ` (K5) —
   a chat-UI decoration baked into the SDK surface. Strict consumers
   (`json.loads(result.text)`) break on it; document the prefix or
   drop it from `result.text`.

## What worked well and should be protected

- **Typed errors.** `ProviderError.code/.message/.details` and the
  dedicated exception classes are the right API shape; our classifier
  distinguishes "model produced unusable text" (retry once) from
  "provider/transport failed" (stop) precisely because the errors are
  typed.
- **Provider neutrality is real.** Swapping models/providers was a
  config change (`openminion setup` + `OPENMINION_HOME`), zero code
  changes — the model comparison in this repo exists because that
  promise held.
- **`doctor --check-turn`** caught a real environment fault (proxy
  corruption of the local provider URL) before any project code ran.
  That is exactly what a readiness tool is for.
