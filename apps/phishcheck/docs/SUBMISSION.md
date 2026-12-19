# Submission texts

Replace `PR_LINK` before pasting.

---

## A. DoraHacks: "Submit Build"

**BUIDL name:** PhishCheck

**Tagline:**
An OpenMinion agent that tells IT helpdesks whether a reported email is phishing, with evidence, and resists prompt injection hidden in the email.

**Description:**

PhishCheck turns the daily helpdesk question "is this email real?" into a repeatable, evidence-backed workflow on the OpenMinion 0.1 Python SDK (0.1.27).

**What it does:** give it a saved email (.eml). 19 deterministic rules score it (lookalike/punycode domains, display-name spoofing, link text that lies, SPF/DKIM/DMARC, dangerous attachments, hidden text, text aimed at AI tools). Then an OpenMinion analyst agent investigates with 5 READ_ONLY tools (forced to call `scan_email` first) and writes a verdict, evidence, helpdesk actions and a plain-language warning for staff. It never opens links or attachments.

**Real results (Groq openai/gpt-oss-120b, Windows 11):** 4/4 correct. The agent caught a hidden prompt injection telling AI assistants to mark a crypto scam safe. On a legitimate IT notice, it chose 3 tools on its own and overruled a false-positive rule ("IT will never ask for your password").

**OpenMinion usage:** `@tool(READ_ONLY)`, `forced_tools`, `run_stream(on_delta)`, `session_id`, `approval_callback`, 3 × `subagent()` (reviewer, formatter, direct-answer fallback), `output_type` + `AgentOutputValidationError.raw_text`, `ProviderError` / `TurnTimeoutError`, `run.stats`, `brain.auto_fact_extraction` config.

**Findings:** 20+ from 7 real-model runs, each with a telemetry timeline, cross-checked against OpenMinion's issue tracker:
- `output_type` is never shown to the model, and JSON wording in a tool turn lined up with the closure judge discarding finished answers (7/7 passes without it, 2/2 failures with it).
- About 30% of first turns, the hidden `task_update` gate discarded the forced tool call (confirms #895/#719).
- The fact-extraction timeout never reaches the request (confirms #1293; our no-key repro + patch included).
- `setup` leaves two default connections and rewrites the openai provider block (Gemini).

**Links:**
- Repo: https://github.com/theguynextd0r/phishcheck
- Demo video: https://youtu.be/Q9riCLBTen8
- Hackathon PR: PR_LINK

**Tags:** OpenMinion, Cortensor, AI agent, cybersecurity, phishing, IT support, Python

---

## B. Pull request to `cortensor/community-projects`

**Base:** `main` · **Branch:** `dev-theguynextd0r` · **Folder:** `apps/phishcheck/`

**Title:**
```
[Hackathon #5] feat(apps): add phishcheck (v0.1.0, MIT, openminion==0.1.27)
```

**Body:**

```markdown
Add **PhishCheck** (`apps/phishcheck`): an OpenMinion 0.1 agent that triages reported emails (.eml) for IT helpdesks, for Cortensor Hackathon #5.

- Standalone repository: https://github.com/theguynextd0r/phishcheck
- DoraHacks: Cortensor Hackathon #5 (#2418), BUIDL entry from the same account
- Demo video (1:48, captioned, real model run, AI-voice narration): https://youtu.be/Q9riCLBTen8
- SDK workflow: `apps/phishcheck/README.md#how-it-uses-the-openminion-sdk`
- Working example (real model): `apps/phishcheck/examples/run-07-groq-all-four/`
- Building blocks tested: `apps/phishcheck/BUILDING_BLOCKS_TESTED.md`
- What we learned: `apps/phishcheck/WHAT_WE_LEARNED.md`
- Full findings log with telemetry: `apps/phishcheck/docs/FINDINGS_LOG.md`

## What it does
19 deterministic phishing rules score the email. Then an analyst `Agent` with 5 `READ_ONLY` tools (`forced_tools=["scan_email"]`, `run_stream`, per-email `session_id`) investigates and writes a labelled analysis, which is parsed into a Pydantic `PhishReport`. Recovery runs through a fresh-session retry, then a tool-less direct-answer `subagent()`, then a formatter `subagent(output_type=PhishReport)`, then the rules verdict. A reviewer `subagent()` gives a second opinion when the model is more lenient than the rules. It never opens links or attachments.

## Real results
Groq `openai/gpt-oss-120b` on Windows 11 / Python 3.14: 4/4 correct. The agent flagged a hidden prompt injection aimed at AI tools (sample 3) and overruled a false-positive rule on a legitimate IT notice after choosing `get_body_text` and `get_links` itself (sample 4).

## Findings worth maintainer eyes
- `output_type` isn't sent to the model, and JSON wording in a tool turn lined up with closure-judge failure (7/7 judge passes without it, 2/2 failures with it). Workaround: labelled text, typed in code.
- The task-context gate discarded the forced tool call on about 30% of first turns (confirms #895, #719, #870); a fresh `session_id` retry recovers.
- The fact-extraction `timeout_seconds` is dropped by the phase-hint filter (confirms #1293). A no-key repro + one-line patch + regression test are in `docs/upstream/`.
- `setup` leaves several connections `default: true`, and the Gemini setup rewrites the `openai` provider block.

## Checklist
- [x] OpenMinion 0.1 SDK as a meaningful part of the runtime (Agent, tools, forced_tools, subagents, sessions, typed errors)
- [x] One useful, repeatable workflow (email phishing triage → report + triage summary)
- [x] Public source repository, README with setup and run instructions (+ Windows guide)
- [x] One working example (real model) plus a 1-5 minute demo video (1:48)
- [x] Building Blocks Tested and What We Learned notes
- [x] 16 offline tests passing, MIT license, STATUS.md, RELEASE.md, PROJECTS.yml

AI disclosure: built with AI assistance (Claude). Sample emails are fictional (`.example` domains). No secrets are included.
```

---

## C. Commit message for the community-projects branch

```
[Hackathon #5] feat(apps): add phishcheck (v0.1.0, MIT, openminion==0.1.27)
```
