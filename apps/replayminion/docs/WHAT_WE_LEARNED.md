# What We Learned — ReplayMinion

Actionable feedback from building on OpenMinion 0.1.26 (Python 3.12) for
Cortensor Hackathon #5. Each item: what bit us, what we did, what would help
the next builder. Evidence and repro steps live in BUILDING_BLOCKS_TESTED.md.

## 1. The first five minutes decide whether builders stay
Our first `Agent(...)` call died on a missing `.openminion/agents.json` with no
hint which command creates it (F1), and the credential-free echo path is
absent from `setup --provider` where docs send you (F2). Two one-line fixes
would erase both: (a) make the facade error end with "run `openminion config
init` or `openminion setup --provider <name>`"; (b) accept `echo` in setup, or
point to `config init` in the unsupported-preset message. Hackathon builders
judge an SDK by whether the hello-world runs before coffee gets cold.

## 2. Silent no-ops are worse than loud errors
Echo ignoring tools is understandable; echo silently ignoring explicit
`forced_tools` is not (F3). Any contract the runtime cannot honour on the
selected provider should surface as a diagnostic on the result (even a warning
field), not vanish. We designed a labelled fallback because of this — good
outcome, wrong discovery path. The same principle applies to approval
callbacks: tell us when a dangerous tool was auto-denied vs never requested.

## 3. Typed output is the feature we would build on again
Strict coercion + a typed, catchable `AgentOutputValidationError` (F4) turned
"the model said something unparseable" into a countable, reportable event.
That is exactly what audited agent workflows need. The exception already
carries the raw reply (`raw_text`, found in F10) — documenting that attribute
where builders first meet the error would save a debugging round. One upgrade
would compound it further: a bounded repair retry (one re-ask with the
validation error) as an SDK option instead of every builder hand-rolling it.

## 4. Import weight shapes architecture
~7.6 s cold import (F5) pushed us to lazy-import the SDK so offline paths stay
instant. That pattern should be documented (or the facade import lightened),
because every CLI-shaped agent otherwise pays it on `--help`.

## 5. Deterministic tools + model judgement is the right split
The pattern that made ReplayMinion trustworthy: code owns facts (market state,
hash-chained log, scoring), the model owns judgement (BUY/SELL/HOLD + reason),
typed output is the contract between them, and a dangerous tool behind an
approval callback owns publication. OpenMinion's scopes (`READ_ONLY` /
`WRITE_SAFE` / `dangerous=True`) map onto this cleanly. More worked examples
of this split — especially approval-callback UX in a CLI — would help builders
copy the safe shape instead of inventing it.

## 6. Portal discoverability is the Cortensor-side gap
`cortensor-portal` is a first-class preset in `setup --list-providers` with a
sensible default model (`oss-20b`), which is great. What we could not find in
public docs: how a hackathon participant actually gets a Portal API key
(signup URL, free/paid, wallet/stake requirements, Discord coordination).
Portal is optional for qualification and we are not blocked — but every
builder who cannot find the door is a Portal test that never happens, and
Portal testing is explicitly bonus-scored. One page ("Hackathon #5: get
Portal access in 3 steps") would convert that bonus from lottery to funnel.

## 7. Version drift is already real
Docs and visible competitors reference 0.1.24–0.1.25; PyPI served 0.1.26 on
our install day. We pinned exactly what we tested. A short changelog note per
0.1.x (even three bullets) would let builders know whether a finding they
read about still applies to the version they just installed.

## 8. The real-model run worked; three silent contracts nearly hid it
We recorded a full Gemini free-tier run through OpenMinion (15 decisions,
14 committed via tool, publish denied by the approval gate, 2 lessons
banked — examples/real-run-gemini.md). Getting there burned three traps
that all failed *silently* (F7–F10): a bracketed IPv6 `NO_PROXY` entry
killing httpx transport before any request left the machine, an
approval-callback signature mismatch quietly denying every write tool, a
dataclass typed-output that can never validate, and a brain-synthesised
final text that fails typed coercion after successful tool commits. Each
presented as "the model failed"; none was the model. The pattern worth
fixing SDK-wide: contract violations by the *builder's* code (callback
arity, output_type class, env parsing) should raise loud, named errors at
setup/first use — the same standard the SDK already meets for model-output
validation (F4). Builders will forgive rough edges; silent no-ops (see §2)
are what cost hackathon days.

## What we would test next with more time/access
- Real model run on Portal `oss-20b` vs the recorded Gemini run, same
  seeded market, published side-by-side (the MCP server exists for exactly
  this).
- SDK-native memory/session resume across processes vs our own ledger.
- `run_stream` for live decision narration in the demo.
- Approval-callback allow-once path with a human at the CLI (deny path is
  verified; allow path is wired but not yet exercised live).
