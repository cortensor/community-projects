# DoraHacks BUIDL page

Created by the owner on 2026-12-19 (https://dorahacks.io/build/55475) from the text below, set as headed sections, with a tech-stack line and a list of where to find what the hackathon asks for added. The pull-request line was left out: the pull request was opened afterwards, https://github.com/cortensor/community-projects/pull/291

**Name**

```text
Outlast
```

**One line**

```text
Durable agent jobs for the OpenMinion Python SDK, for a network where an answer takes minutes and may not come.
```

**Description** (between the two rules)

---

**The problem.** Cortensor's own public Portal statistics for the week to 2026-12-17 show 54.0 % of 3,076 requests failing, and OpenMinion's `cortensor-portal` preset sends each request once, with no retry. If answers failed at that rate, a script that needs five in a row would finish about one run in eight (11 of 120 in our offline replay). Our first live run corrected that picture: for the three quarter hours it ran in, the Portal's statistics count 23 requests and 10 failures, exactly our own, and every failure was a second request OpenMinion adds to each turn, while every answer was served. Answers were lost in other ways: three of 13 came back empty, each took 69 to 145 seconds, and minutes later the Portal reported a disruption. A script that needs five answers in a row is fragile on that, and a crash in the middle throws away the turns that had already answered.

**What we built.** Outlast makes each OpenMinion agent turn a checkpointed step of a job. The job survives failed requests, hung turns, a killed process, a restart, a cut link between two services, and a person who takes hours to approve something. A turn whose answer was saved is not asked again, and a result is written exactly once. On top of it sits Farmhand: staff of a poultry farm report in English or Nigerian Pidgin, two OpenMinion agents read each report, code checks every number against the message, the owner approves what code could not confirm, and the ledger is written once.

**See it run.** `uv sync && make demo`: about 30 seconds, no key, no network. Two services over OpenMinion A2A, real agent turns against a stand-in model that fails half its requests, and a SIGKILL of the office in the middle of the work. It ends with checks computed from the ledger and the job store, and fails if any is off. CI runs it on every push.

**What we measured** (offline, stand-in model, at the public failure rates). A five-turn agent run 120 times behind the Portal preset: as a plain script 11 finished; restarted from the top after each failure 113 finished and sent 13,576 model requests; as an Outlast job 120 finished with 1,790. (Restarting from the top is the simplest retry: a script that retries each turn itself would send about as many requests as the job, but would lose its answers when its process stops.) Between two services, 3,000 jobs under process kills, freezes and link cuts: stock A2A background jobs retried under the same key recorded 1,665 exactly once; Outlast recorded all 3,000, none twice.

**What the live Portal showed** (free plan, small runs). In a first brief on `oss-20b`, every answer request was answered, in 69 to 145 seconds; every follow-up request OpenMinion adds failed with HTTP 502; and five of six plans came back inside OpenMinion's own `respond` envelope, which a typed turn refuses. That brief also exposed two faults in how our own code read a reply. Both are fixed and tested with the model's real replies. On the corrected code, one Outlast job then finished a five-turn brief on `oss-20b`: 5 of 5 turns saved in 24 tries, across an outage of the Portal (six timeouts in a row), a restart of its worker and a sleep of 3 hours 31 minutes of our own laptop, with no saved turn asked for again. The plain script on the same brief made one request and kept nothing. One brief is not a rate. Groq's free plan refused every request as too large: OpenMinion sends about 45,000 bytes for one turn.

**What we found in OpenMinion 0.1.27.** Eight findings, each with a standalone reproduction and a test that fails once a release fixes it. The one we found no report of: two agents that first run at the same moment in one process break each other, because storage migrations run with no lock. Runs fail, a home was left unusable once, and the process can die with SIGBUS. It killed our own demo in 5 of 87 runs before we found it; Outlast now builds one OpenMinion runtime at a time through the public `APIRuntime`, and the demo then passed 100 times in a row. We also tried the fix we propose upstream and report what it does and does not cure. Also: A2A background jobs lose work in five ways (direct calls do not); one turn is two or three model requests and eight after a tool call; `output_type` never shows the model its schema.

**What is not done.** Live numbers at scale: live, one brief was finished, on one model and one network. No chat front end. The upstream reports are drafted, not filed.

**Links**

- Repository: https://github.com/martinvibes/outlast
- What we learned: WHAT_WE_LEARNED.md, BUILDING_BLOCKS_TESTED.md and SDK_WORKFLOW.md in the repository
- Pull request to cortensor/community-projects: https://github.com/cortensor/community-projects/pull/291
- Demo video (2 min 12 s): https://youtu.be/M0lx5_K_IOs

---
