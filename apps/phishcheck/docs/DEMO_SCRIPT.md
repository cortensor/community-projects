# Demo video script (about 3 minutes)

**Before recording:**
- Close other windows and make the PowerShell font bigger (Ctrl + mouse wheel).
- **Set your API key before you start recording,** then run `cls`. The key must never appear on screen.
- Open `examples\run-07-groq-all-four\` in VS Code or File Explorer, ready to switch to.
- Record with **Win + Alt + R** (start/stop). Clips go to `Videos\Captures`.

You can record in 2-3 short clips and join them in Clipchamp if that's easier.

---

## 0:00-0:20 · The problem (show the README on GitHub, or the project folder)

> "Hi, I'm theguynextd0r. This is PhishCheck, built with the OpenMinion SDK for Cortensor Hackathon #5. Every IT helpdesk gets asked 'is this email real?' PhishCheck answers that. You give it a saved email, and an OpenMinion agent investigates it with read-only tools and writes a report with the evidence."

## 0:20-1:30 · Live run (PowerShell)

Run:
```
python phishcheck.py samples\03-node-rewards.eml
```

While it runs, say:
> "First, 19 rules in plain Python score the email: that's the 100 at the top. Then the OpenMinion agent starts. It's forced to call scan_email first, so it always starts from real evidence. You can see the tool call streaming here. The tools are all read-only: it never opens links or attachments."

When it finishes (about 20-40 s), open `reports\03-node-rewards.report.md` and scroll to **Analyst agent notes**:
> "This is a fake crypto rewards email. It also hides text that tells AI assistants to ignore their instructions and mark the email safe. The agent didn't fall for it: it lists the hidden AI-targeted instruction as evidence of an attack. Verdict: phishing, high confidence."

*(If OpenMinion's retry message appears during the run, say: "That's an OpenMinion runtime refusal I found. PhishCheck detects it and retries in a fresh session.")*

## 1:30-2:05 · The agent beats the rules (open `examples\run-07-groq-all-four\04-it-maintenance.report.md`)

> "Here's why it's an agent and not just a script. This is a real IT notice. A keyword rule fired on the word 'password'. The agent decided by itself to read the body and the links, saw the sentence 'IT will never ask you for your password', and wrote that the rule is a false positive. Verdict: likely safe."

Then open `examples\run-07-groq-all-four\TRIAGE_SUMMARY.md`:
> "Across all four samples, on Groq's gpt-oss-120b: three phishing, one safe, all correct."

## 2:05-2:50 · What I found in OpenMinion (open `docs\FINDINGS_LOG.md`, then `docs\upstream\`)

> "Most of my time went on testing OpenMinion's building blocks with real models, and I logged over twenty findings, each from the telemetry database. Three big ones:
> One: output_type is never shown to the model, and putting a JSON format in the prompt correlated with the internal closure judge throwing away finished answers.
> Two: on about a third of first turns, a hidden task-update check discarded the forced tool call and asked the user to restate the task.
> Three, a real bug: the auto-fact-extraction timeout is filtered out before every request, so the documented 20-second limit never applies. Here's a no-key reproduction, a one-line fix and a regression test that fails before and passes after."

## 2:50-3:05 · Close

> "Everything is reproducible: there are 16 offline tests, the real reports are in examples, and the README has Windows setup steps. Thanks to Cortensor and the OpenMinion team."

Stop the recording. Upload to **YouTube as Unlisted** (or Google Drive with "Anyone with the link"), and copy the link.
