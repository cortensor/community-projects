# Demo script (1–5 min)

Narration (English, one TTS pass; rendered by `demo/render_demo.py`):

1. **Problem** — "Every day I run a pile of small testnet automations:
   faucet claims, check-ins, volume pushes, an XP farm, a trading bot. Each
   writes its own log, and failures hide in the noise. Garapan Watch is a
   monitoring agent built with the OpenMinion Python SDK that reads those
   artifacts and writes my daily brief."
2. **How it works** — "Collectors normalize proof files and logs into
   project statuses, read-only. Deterministic rules flag anomalies: emission
   stopped, faucet failed, rank dropped. Then an OpenMinion agent calls two
   run-scoped read-only tools and narrates the brief. The model prioritizes;
   code decides. It has no tool that can post, sign, or spend."
3. **Run** — "Here is a real run over one day of five projects. Buzzchain
   claimed zero for the seventeenth straight day. The Flop faucet was
   refused with HTTP 429. Cardinal dropped eighty-one ranks. Polyester hit
   its fifty-thousand-dollar volume target, and Numen gained a hundred and
   two XP."
4. **Approval gate** — "The brief is a draft. Nothing posts until a human
   approves, and posting itself is a stub behind that gate."
5. **Feedback** — "Building this surfaced eight OpenMinion rough edges,
   documented in FEEDBACK.md — including a freshness guardrail that first
   refused to summarize dated tool data, and provider errors that drop the
   provider's own message. Garapan Watch: the model narrates, code decides,
   the human approves."

On screen: title slide, architecture slide, real terminal output of
`python -m garapan_watch.cli --sample --no-model`, the real model-backed
brief summary, approval-gate output + feedback highlights.
