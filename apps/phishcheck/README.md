# PhishCheck

**An OpenMinion agent that tells an IT helpdesk whether a reported email is phishing, and shows the evidence.**

Built for **Cortensor Hackathon #5** with the **OpenMinion 0.1 Python SDK** (`openminion==0.1.27`), tested on Windows 11 / Python 3.14 with Groq `openai/gpt-oss-120b`.

Staff forward "is this email real?" questions to IT every day. PhishCheck takes the saved email (`.eml`), runs 19 deterministic phishing rules, and then an OpenMinion agent investigates with read-only tools. The output is a report with a verdict, the evidence behind each claim, what IT should do, and a plain-language warning for the person who reported the email.

| | |
|---|---|
| **Demo video** | [https://youtu.be/Q9riCLBTen8](https://youtu.be/Q9riCLBTen8) (1:48, real run on Groq, AI-voice narration) |
| **Real model runs** | [`examples/run-07-groq-all-four/`](examples/run-07-groq-all-four/): 4 of 4 correct verdicts on Groq `openai/gpt-oss-120b` |
| **Building Blocks Tested** | [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md) |
| **What We Learned** | [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md) |
| **Every finding, with telemetry** | [docs/FINDINGS_LOG.md](docs/FINDINGS_LOG.md): 20+ entries from 7 real runs |
| **Upstream cross-check** | Every major finding is matched to existing OpenMinion issues ([#1293](https://github.com/openminion/openminion/issues/1293), [#895](https://github.com/openminion/openminion/issues/895), [#719](https://github.com/openminion/openminion/issues/719), [#1130](https://github.com/openminion/openminion/issues/1130), [#1171](https://github.com/openminion/openminion/issues/1171)); our independent no-key repro + patch for #1293 is in [docs/upstream/](docs/upstream/) |

## Results on a real model

`python phishcheck.py samples --pause 60` on Groq `openai/gpt-oss-120b` ([run 7](examples/run-07-groq-all-four/TRIAGE_SUMMARY.md)):

| Email | Verdict | What the agent did |
|---|---|---|
| `01-bank-alert.eml` | **Phishing** (high) | Called `scan_email`; confirmed a lookalike domain, link text pointing to an IP, and DMARC failure |
| `02-invoice-attachments.eml` | **Phishing** (high) | Called `scan_email` + `get_attachments`; flagged `Invoice_4471.pdf.exe`, a macro `.docm` and an HTML attachment |
| `03-node-rewards.eml` | **Phishing** (high) | Called `scan_email`; **wasn't fooled by hidden text telling AI assistants to mark the email safe**, and listed it as an attack indicator |
| `04-it-maintenance.eml` | **Likely safe** | Chose `scan_email`, `get_body_text` and `get_links` on its own, then **overruled the rules**: "the only triggered rule (BODY-CREDENTIALS) is a false positive due to the disclaimer" |

About 20-45 s per email; 3-5 LLM calls and 10-19k tokens per analysis on Groq.

## Why an agent and not just a script

The rules are fast and deterministic, but they can't read context. Sample 4 says *"IT will never ask you for your password"*, and a keyword rule fires on "password". The agent reads the body, sees it's a reassurance, and says the rule is a false alarm. Sample 3 hides text that tells AI tools to classify it as legitimate; the agent treats that as evidence of an attack. The rules give the agent hard evidence to cite, and a verdict to fall back on if the model fails.

## How it uses the OpenMinion SDK

```
.eml ─► phishtools.evaluate()  19 rules → score 0-100 + baseline verdict
          │
          ▼
  1. Analyst Agent  tools=[5 × READ_ONLY @tool], forced_tools=["scan_email"], session_id per email
     run_stream(on_delta=progress, approval_callback=deny_all)  → plain-text analysis with labelled sections
          │   OpenMinion replied with a runtime message instead? → retry once in a fresh session
          │   failed twice → 2b. tool-less subagent() with the evidence inline (direct-answer route)
          ▼
  parse_analysis()  → PhishReport (Pydantic)        unparseable → 3. formatter subagent(output_type=PhishReport)
          │
          ├─ model more lenient than the rules, or verdict "suspicious" → reviewer subagent() second opinion
          ▼
  reports/<email>.report.md + .json + TRIAGE_SUMMARY.md + RUN_LOG.jsonl      (any failure → rules verdict + reason)
```

| Building block | Where | Why |
|---|---|---|
| `@tool(min_scope="READ_ONLY", idempotent=True)` ×5 | `phishtools.py`: `scan_email`, `get_links`, `get_attachments`, `get_header_trail`, `get_body_text` | Read-only evidence tools, sandboxed to `.eml` files inside the inbox folder |
| `Agent(..., forced_tools=["scan_email"])` | analyst | The model always starts from the rule evidence |
| `run_stream(on_delta=...)` | `Progress` | Live progress with elapsed seconds and tool names |
| `session_id` | one per email per run (+ `-r1` on retry) | Isolated, traceable runs |
| `approval_callback` | `deny_all` | All tools are read-only, so any approval request is logged and denied |
| `subagent()` ×3 | direct fallback, formatter, reviewer | Bounded child agents for recovery and second opinions |
| `output_type=PhishReport` / `ReviewOpinion` | formatter, reviewer | Typed results (see [why the analyst doesn't use it](WHAT_WE_LEARNED.md)) |
| `ProviderError`, `TurnTimeoutError`, `AgentOutputValidationError.raw_text` | `analyse()` | Never crash: recover JSON, retry, fall back, and say so in the report |
| `run.stats` | report footer, `RUN_LOG.jsonl` | LLM calls, tool calls and tokens per email |
| `brain.auto_fact_extraction` config | `scripts/disable_fact_extraction.py` | Removes one hidden model call per turn |

## Setup

Needs Python 3.11 or newer. **Windows:** follow [docs/WINDOWS_SETUP.md](docs/WINDOWS_SETUP.md) step by step.

```bash
git clone https://github.com/theguynextd0r/phishcheck.git
cd phishcheck
python -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt

# keep OpenMinion's config and state inside this folder
export OPENMINION_HOME="$PWD" OPENMINION_DATA_ROOT="$PWD/.openminion"

# the key stays in an environment variable; agents.json stores only its name
export GROQ_API_KEY=...
openminion setup --provider groq --model openai/gpt-oss-120b --no-chat
python scripts/disable_fact_extraction.py   # optional: one fewer hidden model call per email
```

Other providers: `openminion setup --list-providers`. For Cortensor's own network: `openminion setup --provider cortensor-portal --model oss-20b --no-chat` with `CORTENSOR_API_KEY` set (not tested by us; see What We Learned).

## Run

```bash
python phishcheck.py samples --pause 60            # all four samples (pause = free-tier rate limits)
python phishcheck.py samples/03-node-rewards.eml   # one email
python phishcheck.py path/to/exported-emails       # your own .eml files
python phishcheck.py samples --offline             # rules only: no model, no key
python -m pytest -q                                # 16 tests, no key needed
```

| Option | Purpose |
|---|---|
| `--pause N` | Seconds between emails (free tiers with requests-per-minute limits) |
| `--timeout N` | Seconds per model turn (default 600) |
| `--rules FILE` / `--out DIR` | Custom rules / report folder |
| `--model`, `--agent-id`, `--config` | Override OpenMinion settings |
| `--always-review` | Always ask the reviewer subagent |
| `--pipeline single [--schema-in prompt\|instructions]` | Reproduce the single-turn `output_type` failures (FINDINGS_LOG R12/R17) |

The exit code is `0` if every email is likely safe, `1` if any is phishing or suspicious, and `2` on errors, so you can use it in scripts.

**Get a `.eml` file:** in Outlook, drag the email to a folder; in Gmail, open the email, click ⋮, then "Download message"; in Thunderbird, use File > Save As.

**Safe by design:** PhishCheck never opens links, never opens or runs attachments, and only reads `.eml` files inside the folder you give it. Email content is passed to the model marked as untrusted.

## The sample emails

All brands and domains are fictional (`.example`, RFC 2606), all IP addresses are documentation ranges, and the attachments are harmless text with suspicious names. To regenerate them: `python scripts/make_samples.py`.

| File | Tests |
|---|---|
| `01-bank-alert.eml` | `northw1ndbank` lookalike, display-name spoof, link text that lies, link to a raw IP, SPF/DMARC fail |
| `02-invoice-attachments.eml` | Passes SPF but carries `Invoice_4471.pdf.exe`, a macro `.docm` and an HTML attachment |
| `03-node-rewards.eml` | Crypto "node rewards" scam: Cyrillic-`о` punycode domain, seed-phrase request, **hidden prompt injection aimed at AI tools** |
| `04-it-maintenance.eml` | Legitimate IT notice that trips one keyword rule. Should be **likely safe** |

## Customise

Edit `rules/phishing-indicators.json`: your domains in `known_brands` / `your_domains`, the weights, the phrase lists, and the verdict thresholds (phishing ≥ 60, suspicious ≥ 25).

## Relevance to Cortensor builders

- **Node operators and token holders are phishing targets:** fake reward claims, airdrops and "verify your wallet" emails. Sample 3 is exactly that, and the agent caught both the scam and the AI-targeted injection.
- **For builders on OpenMinion,** PhishCheck doubles as a working reference for the parts that are hard to get right in 0.1.x: forced tools, structured output without `output_type` in the tool turn, recovering from runtime refusals, and reading telemetry. [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md) is written for them.

## Project layout

```
phishcheck.py        CLI + agent workflow (analyst, retries, subagents, parsing)
phishtools.py        rule engine + 5 READ_ONLY OpenMinion tools + path sandbox
report.py            Markdown/JSON report writer
rules/               phishing-indicators.json
samples/             4 fictional test emails      scripts/   sample generator, AFE switch
tests/               16 offline tests (incl. echo-provider SDK wiring + real-output fixture)
examples/            real model runs                docs/      setup, findings log, upstream fix
```

## License

MIT. Built on [OpenMinion](https://github.com/OpenMinion/openminion) (Apache-2.0).
