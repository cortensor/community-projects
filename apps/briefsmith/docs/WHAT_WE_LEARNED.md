# What We Learned — BriefSmith

# OpenMinion SDK feedback — BriefSmith (Cortensor Hackathon #5)

Environment for everything below: `openminion 0.1.23` from PyPI, Python
3.12.3, Linux VM (shared vCPU, ~6 GB RAM). Providers exercised: echo,
Ollama (`qwen2.5:1.5b`, local, no key), OpenRouter (up to the credential
boundary). Every claim below comes from a run or a source file I actually
executed or read during this build; where a behaviour is known only from
documentation or config inspection — not from a live observation — it says
so.

---

## What we learned
— What We Learned

### 1. The default 90-second turn timeout is too small for local models — and the env var that looks like the fix does not affect the Python SDK path

A single `agent.run()` makes several sequential model requests (the
Ollama server log shows 4 `POST /api/chat` calls for my successful turn,
20–57 s each on a shared vCPU). With the generated config's
`runtime.chat_turn_timeout_seconds: 90.0` (the parser default is also
90.0), runs died with `TurnTimeoutError: Turn execution timed out after
90.00 seconds` even though the model was healthy and mid-generation.

I first tried `OPENMINION_TURN_TIMEOUT_SECONDS=900` — it is a documented
env var in the config schema — and the run **still** timed out at exactly
90.00 s. That variable feeds the gateway turn runtime; the embedded SDK
ingress path reads `chat_turn_timeout_seconds` from the runtime config
instead. Editing that one value in `agents.json` to `900` fixed it.

**Suggestion:** make the env var and the config value agree (or document
which surface each controls), and add one line to the Ollama/local-model
docs: "if you see TurnTimeoutError with a local model, raise
`runtime.chat_turn_timeout_seconds`." Local models are the only fully
free route into this SDK, so this will hit many first-time users.

### 2. Proxy environments fail with a misleading error; loopback providers should bypass proxies

On this VM, `http_proxy`/`https_proxy` are set globally and `no_proxy`
contains a bracketed IPv6 entry (`[::1]`). Every provider call then failed
with `PROVIDER_ERROR: The configured model provider failed before it could
return a decision (InvalidURL: Invalid port: ':1]')` — including calls to
`http://127.0.0.1:11434`. I reproduced the identical `InvalidURL` with a
bare `httpx` POST and no OpenMinion code involved, so the root cause is
httpx 0.28.1's parsing of that `no_proxy` entry, **not** an OpenMinion
logic bug. But from the SDK user's seat, the surfaced message points at
"the model provider failed… retry or switch models", which sends you
debugging the wrong layer. Stripping the proxy variables from the process
environment fixed it immediately.

**Suggestion:** when a provider `base_url` is loopback, bypass proxy env
vars by default (or expose a `trust_env`-style toggle); and when URL
parsing fails, include a hint such as "check proxy environment variables"
in the error details.

### 3. The runtime silently retried a failed provider request — good resilience, invisible to the user

During the successful turn, one `/api/chat` request was aborted server-side
at exactly 60 s (Ollama logged a 500) and the runtime retried and completed
the turn. Nothing in the CLI/SDK output mentioned the retry. The
resilience is genuinely good; surfacing it (a line in the run result or
the event stream at default verbosity) would help users distinguish "slow
model" from "flaky provider" when a turn takes minutes.

### 4. `result.text` is prefixed with the agent profile name

In both the echo run and the real Ollama run, the returned text — and the
persisted outbound message — begins with the literal prefix `openminion: `
(the default agent profile name). Any SDK consumer that saves the result
to a file (as a brief generator naturally does) ships that prefix in the
artifact unless they know to strip it.

**Suggestion:** return the raw model text from `run()` and keep display
prefixing in the CLI layer, or document the prefix in the API reference.

### 5. `openminion agent logs` does not work in embedded SDK mode

`openminion agent logs` answers `Log file does not exist:
…/.openminion/logs/openminiond.log` when the SDK is used embedded (no
daemon running). All the turn data *is* in the SQLite state store, but the
only way I found to inspect it was querying the DB by hand.

**Suggestion:** a `openminion session show <id>` / turn-export command
that reads the state store would close this gap for SDK-first users.

### 6. Small doc drifts that cost time

- openminion.com says "Install v0.1.22" and "The 0.1.22 recipes…", while
  PyPI serves 0.1.23 (what I installed and tested against).
- The OpenRouter preset's recommended model is a paid one
  (`openai/gpt-4.1-mini`). Free `:free` models work with the same preset,
  but nothing in `setup --list-providers` or the provider page I read
  mentions them. For a hackathon that advertises free-model
  experimentation, naming one known-good free model per free-capable
  provider would remove a real stumbling block.
- Positive note: the missing-credential error (OpenRouter) and the
  `doctor` report are both clear and actionable — the two best pieces of
  DX I hit.

### 7. Model-side honesty: instruction-following, not the SDK, was the quality bottleneck

With facts in the prompt and explicit instructions ("use ONLY facts from
the brief or tool results; never invent a source"), `qwen2.5:1.5b` still
(a) paraphrased vaguely instead of using the concrete Wikipedia extract,
(b) invented a "Google Scholar" source with a fabricated URL in the
Sources section, and (c) never called the provided tools. The section
structure *was* followed exactly. Lesson for builders (and why BriefSmith
keeps a deterministic, non-model fact layer plus a `facts.json` audit
file): validate your chosen free model's instruction-following early, and
don't let the model be the only grounding mechanism. A schema-enforced
`output_type` or a post-hoc source check would be natural SDK-level
mitigations to document for this use case.

### 8. Hackathon process feedback (not SDK)

The Hackathon #5 docs page (last updated 2026-10-07) still says the
submission repository URL "will be added before kickoff" and lists the
timeline as TBD, while the DoraHacks page carries the real dates
(submission deadline 18 Dec 2026 Pacific Time). As of 2026-11-20 I could
not find a hackathon/submissions repository in either the Cortensor or
the OpenMinion GitHub org. Participants currently cannot tell where the
submission PR is supposed to go — worth pinning down publicly well before
the deadline, since the PR *is* the submission channel.
