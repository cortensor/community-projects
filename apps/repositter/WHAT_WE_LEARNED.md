# What We Learned

Updated 2026-12-16. Twenty one numbered findings, F1 to F21, are in
`FINDINGS.md` in https://github.com/Godson-droid/repositter
SDK `openminion==0.1.27`, 52 tests passing.
Demo: https://youtu.be/5-HeD0r-clk

Highlights:

- One run costs far more model requests than its visible tool calls,
  so every request is logged and budgeted.
- A run can report success while doing nothing; stages are judged by
  tool calls or read back, never by absence of an error. The record
  stage on SDK 0.1.27 proved this again and landed on retry.
- Free tier limits differ by provider; relay side pacing sized from
  limit headers makes the Groq route survivable.
- An ingested skill is invisible until admitted, and nothing says so.
- Typed outputs are fragile with small free models; JSON salvage plus
  orchestrator owned identity fields keeps reports usable.
- Tool names in agent instructions can leak into SDK internal
  decision calls; scan is deterministic by default, agent scan opt in.
- The memory operator CLI could not run in the standard layout:
  issue 805 filed, fix PR 815 merged.
- Approval resume is proven on SDK 0.1.27: propose held with zero
  writes, approval resumed the same thread, exactly one mock write
  executed, zero real GitHub writes.
- Portal/Gemma (F21): a signed in Portal key reaches Gemma, but
  attempts returned empty reasoning, HTTP 429, and HTTP 503 with no
  usable JSON. Access and routing are proven; a usable typed JSON
  classifier route is not claimed.
