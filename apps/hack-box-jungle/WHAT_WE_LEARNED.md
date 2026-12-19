# What We Learned

## Building the agent

**Give the model the smallest job that only a model can do.** We started with an agent that opened the code and judged every warning. On Portal one project took 20 minutes, and our own exam never gave it a mark, because it was too slow to finish. Then it wrote a whole report, and no report was ever saved. Now it does one thing that code cannot: see that two tools say the same in different words, and write that in one line.

**Let plain code do what plain code can do.** Running tools, reading their formats, hiding secrets and putting the list in order need no AI. Wapiti wrote about 50,000 characters for a five-page app. The model gets a short line for each problem.

**Find the size of question that each model can answer.** OSS-20B could compare fifteen warnings at once. Gemma 4 could not. It thinks for about 500 tokens before it writes anything, at about ten tokens a second, so even a one-digit answer takes a minute. In the one long answer we watched live it thought and then went silent. With one warning against the list, and one number as the answer, Gemma 4 answered five of seven questions, all five right, in about a minute each. So now Gemma 4 compares one by one, and OSS-20B, which is good with tools, writes the joined lines.

**Do not make people wait for the AI.** The tools need a minute or two, the models need from ten minutes up. The report is out when the tools finish, and the agents improve it later.

**Read the log before blaming the model.** For a day we thought the model was failing. The log showed right answers that we lost ourselves: one behind an extra question, one written as text, one that came 21 seconds after our own limit.

**Catch what you did not expect, too.** The day after the hand-in, one state file of OpenMinion was damaged twice on the live page. The first time we blamed a restart of the laptop. The second time there was no restart, so we do not know the cause yet. `Agent.run` raised `sqlite3.DatabaseError`, which is not one of the errors we were catching, so the thread that asks simply ended. The reports still came out, because the tools do not need the AI, but nothing was joined until we read the log five hours later. Now a turn that breaks is written in one line and asked again, and a state file that is no longer a database is set aside so that OpenMinion makes a new one. The second time, that took two seconds and nobody had to wake up. Two tests keep it that way.

**Do not crowd a shared network.** Two exams left running at the same time filled the five places of the model, and then every request said "capacity full". We had made our own outage.

**Keep what the tools said.** The joined line is the title, and the original words stay under it. Code drops a joined line that has a number no tool said.

**A failure must never look like a pass.** When a tool cannot run, or no tool reads a language, the report says so. If the model never answers, the list comes out complete, only with repeated lines.

**A safer setting can blind a tool.** To close the network we told OSV-Scanner not to look up what each library brings along. All tests passed, and a project with three known holes came out as "Clear". We saw it by comparing with an older report. Now that lookup goes through the closed proxy, and a test needs it.

**Test the big projects again after every change.** The closed proxy cut any download that took more than a minute. Small projects passed and every test was green, but the bigger Next.js projects stopped installing. An AI agent using our own address showed it.

**The audited project fights back.** A repo can carry its own ignore files. Our test found that Gitleaks still obeys a `.gitleaksignore` in the project when another path is given, so we delete it from our copy.

**Read the scale of each tool.** Wapiti uses 0 to 4. We guessed it wrong at first, and a command hole came out as "medium". Running it on our own broken sample showed it.

## Results with the real models

Ten warnings about one Dockerfile, with three repeated pairs, all in one question (`evals/join.py`):

| Model on Portal | Runs | All three pairs, none wrong | No answer |
|---|---|---|---|
| `oss-20b` | 6 | 5, in 115 to 623 seconds | 1 |
| `gemma4` | 1 | 0 | 1 |

Fifteen warnings about our sample shop, from the code and from outside, all in one question: three runs ended with no usable answer, while Portal reported a partial disruption. The log held three answers from `oss-20b` with five of six pairs right. We had lost them ourselves, and that led to the fixes above.

The same shop with the final design, one warning at a time with `gemma4`: in 10 minutes it joined two pairs and none wrong. One of them is the hard kind: Wapiti ran a command through `/ping` from outside, and Bandit had seen `shell=True` in `app.py`, line 29. `oss-20b` did not answer in time in that run, so those lines kept the words of the tools.

On the live page, with the real project `nadevrix/michi-hack` (15 lines from five tools), the two models finished the whole job: `gemma4` found the two repeated pairs, and `oss-20b` wrote one line for each with its tool. It needed two tries in the background. The report had been readable since the tools finished.

**It also made a mistake.** In `nadevrix/vela-cmc`, `gemma4` joined "a value is written into the page as HTML" with "Content-Security-Policy is missing". They are related, but they need two changes. We saw it by reading the report. Now code does not ask that kind of question: a missing browser protection is never compared with a line of code. Because every original note stays under the joined line, the mistake was easy to see.

These are small exams on our own projects. They show that the idea works, not how often it fails on other projects.

**Check a guess against the raw requests.** For a while we believed that Gemma 4 had a limit of 500 tokens. The logs said something else: no answer ever ended with `length`, and nobody had sent a limit. It was thinking time.

## Feedback for OpenMinion

1. **Do not hold a finished tool call behind another question.** The freshness check made us lose complete answers. A setting to turn it off for local tools would fix it.
2. **Say when instructions are cut.** The agent looks fine and only behaves a little worse. A warning in `AgentRunResult` would be enough.
3. **Ignore a wrong optional `task_update` on the first turn** instead of dropping the tool call.
4. **Name in the prompt only the tools that the request offers.** Today the prompt says "Use respond(...)" and lists `exec.run`, `browser` and more, while the request offers one function or none. A model that obeys fails the turn.
5. **Use the settings of the default model connection**, or do not write them there. `openminion setup` writes each value twice, and only one of the two places counts.
6. **Let a caller turn off `user_quote`.** A slow model copies the whole message into it, and pays a minute for a field we never read.
7. **Offer a small prompt for a small job.** An agent with no tools that answers with one number does not need 2,500 tokens of instructions about tasks, freshness and tools.

## Feedback for Cortensor Portal

1. **Sign-up and the first key took minutes**, and the OpenMinion preset worked at once.
2. **The strict tool check is useful, but hard to act on.** `model_tool_contract_violation` says if the name or the arguments were wrong (`param`), but not which name or which field. When the model calls a function that was not offered, knowing its name would tell at once if the prompt or the model is to blame. The check also costs time: the 502 comes after the whole answer was written, 22 to 182 seconds later.
3. **Show the status in the API error.** On December 17, 2026 at 04:45 UTC the [public stats](https://api.cortensor.app/public/stats/summary) reported a partial disruption: 757 requests in 24 hours, 55% failed, and the slowest 5% took more than 7 minutes. A client only sees a timeout.
4. **Busy and lost look different, and that helps.** "Capacity full" comes back in 4 to 7 seconds, so waiting 25 seconds works. A lost task says nothing for minutes, so a client needs its own limit.
5. **An error inside a 200.** With `stream: true` we got `router_v4_stream_incomplete` as a line of a stream that had started with HTTP 200. A client that only reads the status sees an empty answer.
6. **A question we stop waiting for seems to keep its place.** After nine of our requests were left hanging, 31 new ones got "capacity full" during 16 minutes. A way to cancel a request, or a shorter lease, would give those places back.
7. **Say how long a model thinks.** Gemma4 spends about 500 tokens of reasoning before any answer. With that number in the model list, we would have sized our questions on the first day.

[Building Blocks Tested](BUILDING_BLOCKS_TESTED.md) has the table with every answer that Portal gave us, by model.
