# Demo script (3–5 minutes)

A shot list for a screen recording. Everything shown is a real run; timings are
measured on the free tier (one model reply every 45 s), so the video speeds up the
waiting segments and keeps the timestamps on screen.

The shipped recording (`demo/issue-radar-demo.mp4`, 1 min 32 s, no audio track) is
the shorter capture described in `DEMO_VIDEO.md`; this is the narration plan for a
longer cut.

## Before recording

```bash
cd issue-radar
python3.11 -m venv .venv && .venv/bin/pip install -e .
rm -rf var artifacts && mkdir -p var artifacts
```

Have these windows ready:
1. Terminal (large font).
2. `examples/snapshot.json` opened at issue #922 (a real config bug).
3. `src/issue_radar/tools.py` and `src/issue_radar/workflow.py`.

## 0:00–0:25 — the problem

**Screen:** `issue-radar status` on an empty database.

> “OpenMinion had 179 open issues this morning. Every one needs the same five
> decisions: what is it, how bad is it, which area, is it a duplicate, and what do
> we reply. Issue Radar does that in one bounded turn, and remembers what it did.”

## 0:25–0:50 — what it is

**Screen:** README architecture block (or a simple 3-box diagram).

> “Three parts: a deterministic fetch and SQLite memory, an OpenMinion agent with one
> typed tool, and a verification layer that never lets an issue go undecided.”

## 0:50–2:20 — the run

**Screen:** `make demo` (or `./scripts/demo.sh --limit 1`).

Narrate while it works:
- the proxy line “free tier: one reply / 45 s — serialising”;
- `[issue-radar] batch 1/1: triaging 3 issue(s)`;
- the model call count and latency from the proxy log.

> “The agent gets a brief with deterministic duplicate candidates, calls
> `submit_triage` with the decision, and the tool writes it to SQLite. The model
> proposes; the code verifies. (A larger provider raises the batch size; the free
> tier caps a request at 16k characters.)”

## 2:20–3:10 — the report

**Screen:** `artifacts/triage-*.md`.

Point at:
- the severity table (real issue numbers);
- the “Needs attention” section with the suggested reply;
- the duplicate candidate with its TF-IDF score;
- the run statistics line (calls, tokens, wall time).

> “This is the artifact a maintainer reads with coffee. Every P1 has a ready reply;
> every duplicate claim cites the candidate it came from.”

## 3:10–3:35 — memory / idempotency

**Screen:** run `issue-radar status`, then run triage again on the same snapshot.

> “Second run: zero pending issues, zero model calls. Decisions are keyed by the
> issue revision, so an edited issue comes back for re-triage and nothing else does.”

## 3:35–4:10 — how the SDK is used

**Screen:** `tools.py` (the `submit_triage` declaration), `agents.py` (`Agent(...)`),
`workflow.py` (reconcile + fallback block).

> “One `@tool` with a nested Pydantic model, a typed release-notes tool,
> sessions per repository, a subagent for duplicate audits, and an approval gate in
> front of every write: triage stages proposals, and gated write tools ask a human
> (allow once or deny) before anything is applied.”

## 4:10–4:40 — what we found

**Screen:** `docs/WHAT_WE_LEARNED.md` table, or `probes/probes.md`.

> “Ten probes, six confirmed defects on this release. The one that costs a real call:
> the model volunteers a `task_update` that the entry validator dislikes — a partial
> `start`, a quote that does not match — and the runtime throws the tool call away and
> answers ‘I could not safely update the task conditions’. We reproduced it three
> ways, on three releases, and shipped a workaround plus a patch proposal.”

## 4:40–5:00 — close

**Screen:** `probes.md` verdict column + repo tree.

> “Everything here is reproducible: `pytest` offline, `probes/` in ten seconds, and a
> real run with no API key.”

## Commands used on screen

```bash
issue-radar --db var/demo.db status
./scripts/demo.sh --limit 1
issue-radar --db var/demo.db status
issue-radar --db var/demo.db triage --snapshot examples/snapshot.json --limit 1
PYTHONPATH=src:probes .venv/bin/python probes/run_probes.py
```

## If the free tier is slow on the recording day

- Record the run once, then play it back at 4× with a corner clock; do not fake
  output.
- The proxy log (`evidence/provider-calls.jsonl`) is the receipt: keep it visible in
  one shot so the viewer can see every upstream call and its latency.
