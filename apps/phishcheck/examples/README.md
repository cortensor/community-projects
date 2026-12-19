# Examples: real model runs

| Folder | Model | Result |
|---|---|---|
| [`run-07-groq-all-four/`](run-07-groq-all-four/) | Groq `openai/gpt-oss-120b`, Windows 11, 18 Dec 2026 | **4/4 correct.** Samples 1, 2 and 4 via the analyst agent with tools. Sample 3's first pass hit OpenMinion R17 twice and went to the formatter; it was rerun at 19:08 (analyst with tools, 19.6 s) and that report replaced it. `RUN_LOG.jsonl` is from the first pass. |
| [`run-06-groq-first-full-run/`](run-06-groq-first-full-run/) | same model, 18:37 | First full run: 3/4 correct. Sample 4 hit R17 and the rules-only formatter called it a false-positive "suspicious". This is kept as evidence for FINDINGS_LOG R17/R21 |

Each `*.report.md` shows the model's own analysis ("Analyst agent notes"), the rule evidence, the links and attachments (never opened), and a footer with provider, model, session, run id, LLM/tool calls and tokens. No API keys or personal data are included; the sample emails are fictional.
