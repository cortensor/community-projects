# What We Learned

> Feedback for the Cortensor and OpenMinion teams, written after building and
> recording a real end-to-end agent on `openminion==0.1.24` (Windows 11, mainland-China
> network, DeepSeek as the model provider). Every point below comes from an observation
> we can reproduce, not from reading the docs.

## 1. "Boring but stable" is a winning combination

No multi-agent orchestration, no frontend — two tools and one clear pipeline. The effort
went into failure handling instead: if a source will not load, move to the next one; if
the brief is missing one of its six sections, refuse to save it; if there is no API key,
refuse to start rather than run empty. For a judged hackathon, a run that always
finishes beats a run that is impressive when it works.

## 2. Permissions are product logic, not decoration

Making `fetch_source` `READ_ONLY` and routing `save_brief` through an approval callback
with a path allow-list means every "action" the agent takes is auditable. That is much
closer to something deployable than letting everything through automatically — and it
gave the demo a concrete moment to show.

## 3. Letting the model verify its own sources is more interesting than verifying for it

In one end-to-end run the model noticed that a single source claiming "first to break the
error-correction threshold" contradicted the other four, downgraded it to "unverified
lead" and wrote it into the *disagreements* section. That is where a cross-checking
workflow actually earns its keep — the diff between sources is the signal.

## 4. Windows + the mainland network is a real constraint, not an edge case

Non-ASCII home paths break native SSL libraries, DuckDuckGo / Baidu / Wikipedia are
unreachable, and mirrors lag behind. We put the fixes **in the code**, not in a docs
paragraph, so someone reproducing in the same environment just works. Later we found the
scraper channel could fail wholesale while system `curl` returned 200 — which became a
two-channel fallback. **Being able to run often just means you kept a second road open.**

## 5. Diagnostics are what make a demo credible

`stats` (token usage, call counts, duration), `logs/agent.log`, and `openminion doctor`
form three layers of evidence that the model was actually called — verifiable instead of
asserted. If we had to cut features, diagnostics would be the last thing to go.

## 6. Runtime guards damage the experience more than the model does

Freshness validation, the 100k token budget, the entry task-condition contract — miss any
one and a perfectly good run gets replaced by a single English sentence. Reading the
guard's actual trigger conditions (needs `retrieved_at`, needs bounded context, needs
`task_update` first) was far more effective than iterating on the prompt.

## 7. A tool's error message has to reach the model

The runtime rewrites `status: "error"` into a generic "Tool execution failed", so the
model concludes the whole task failed. Switching to the `{ok, content, error, data}`
envelope let the model fix itself immediately (complete the missing section, save again).

## 8. Honesty is a feature

Refusing to invent a brief when zero sources succeed, stamping cached copies with their
original retrieval time, printing a retry on screen instead of hiding it — those
constraints are what keep the output between "runs reliably" and "does not lie", which
happens to be exactly what "reproducible and demonstrable" means to a judge.

---

## Concrete suggestions for the OpenMinion SDK

1. **Document `thread_id` continuity next to `session_id`.** Reusing `session_id` alone
   silently loses context on follow-up turns; this cost us a debugging cycle and it is
   the single most important thing for anyone building a conversational agent.
2. **Expose the per-turn token budget as configuration.** 100k hard-coded is invisible
   until a run fails with a message that reads like a model problem.
3. **Keep the original error payload next to "Tool execution failed"** (or make the
   rewrite opt-in). Silently swallowing tool errors changes model behaviour drastically.
4. **Let the freshness guard accept a caller-provided timestamp field** rather than a
   specific key name; we discovered the required shape by trial and error.
5. **Give `task_update` a lenient mode** for the first turn. Requiring a verbatim copy
   of the user's line means any reformatting fails the whole turn.
6. **Ship a `doctor` hint that names the failing subsystem** in the same line as the
   warn, so it can be grepped in CI.
