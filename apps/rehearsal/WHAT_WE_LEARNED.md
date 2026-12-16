# What we learned

1. **"The skill was selected" is not "the skill was used".** In every check, OpenMinion stored the
   whole recipe and, once the picker chose the skill, delivered it. The loss happens in between: in a plain SDK
   turn the selected skill is rendered into a small, fixed budget, so the model sees the summary and
   the first step or so. A skill author has no signal that this happened; `skill test` passes and the
   agent answers confidently. You only see it by looking at what the model was actually sent.

2. **Watch the wire, not the result object.** The SDK result says how many calls of each kind
   happened (`skill_selection: 1`) but not what was chosen or delivered. A 200-line local proxy
   between the runtime and the provider answered every question we had, and the same recording
   doubles as a replayable fixture, so the rehearsal can be re-run in CI with no key and no cost.

3. **Write skills for the budget.** Until the snippet budget changes, what reaches the model is,
   in order: a header, the Skill Card / Summary section, then the Procedure, cut at about 120 tokens.
   So: put the non-negotiable rules in the Skill Card, keep steps short, and do not rely on a
   separate "Checks" section being seen at answer time. Live, that helped only partly: the two rules
   `plan-checkpoints` repeats in its Skill Card reached the model and were followed in 2 of 7 answers;
   the one it does not repeat ("2–5 checkpoints") was followed in none.

4. **We followed our own advice, and it went only so far.** A revised copy with the three checks in its
   Skill Card got all of them to the model, and checks passed went from 22% to 50%, 58% and 58% over three
   revisions. Two rules were now mostly followed (13 of 16); the third, "2-5 checkpoints", was not, even
   with "never more" in the card: the model writes as many stages as the task seems to need. Every revision
   still failed, and we kept it that way: no lower pass mark, no friendlier judge. A rehearsal tool is only
   worth something if a FAIL stays a FAIL. Then we wrote a skill for the budget from the start
   (`release-notes-compact`: two steps and three one-line checks in the card, 104 tokens). All of it
   reached the model, and it passed both live runs (8 of 8 picks and 11 of 12 checks each time). So the
   advice works when the task fits in that space; the price is a skill that small.

5. **The front matter you write is not all the front matter that is read.** `description` and
   `when_to_use` are natural places to say when a skill applies, but the picker is shown the name,
   the Skill Card summary, tags and tools (`description` only stands in when there is no Skill Card).
   Trigger phrases belong in the Skill Card's `**Triggers:**` line, which does reach the picker.

6. **Grading must not see the thing being graded.** A judge agent in the same OpenMinion home would
   be offered the skill under test. A separate profile with an empty `skill_catalog` keeps grading
   clean, and we verified it: zero picker calls, no skill text in the judge's prompt.

7. **Free tiers and agent runtimes.** One OpenMinion request is ~8,700 prompt tokens even with memory
   off (provider-reported, live). Groq's free tier allows 8K tokens per minute for `gpt-oss-20b`, so
   every answer turn is rejected before it starts; Cerebras' free trial works with calls paced 15 s
   apart. Watch the timeouts too: OpenMinion gives a model request 60 s by default, less than a
   provider's back-off, so it re-sends while the first request is still waiting. Rehearsal raises that
   to 300 s in its throwaway home and stops its own retries at 200 s.

8. **Pin and say so.** The picker and the snippet are recognised by OpenMinion 0.1.26's own prompt
   wording. That is brittle by nature, so it lives in one small module (`observe.py`), the version is
   pinned in `pyproject.toml`, and every report records the OpenMinion version it ran against.

9. **Check what the user saw, not only what the model said.** In 15 of 64 live turns the model wrote a
   full answer and OpenMinion showed a canned "please restate the task" line instead, while
   `run_state` said `completed`; in 3 more the user got the model's tool call as raw JSON. Comparing the
   model's `respond` call with `result.text` was the only way to notice. Typed output needs the same care: in 2 of 9 gradings OpenMinion swapped the judge's
   valid verdicts for a canned "closure judgment unavailable" line.

10. **Claim conservatively, and correct in public.** Our first version said the model "failed exactly the checks it never saw".
   It was wrong: the Skill Card repeats two of those checks in other words. Now a check only counts as
   "never reached the model" if not even its words arrived, and the report shows exactly what the model
   received, so anyone can check. Recordings make such corrections cheap: we first blamed the judge
   failures on a known truncation bug (#720); replaying the recording showed OpenMinion's own message
   and telemetry, and the recorded reply then reproduced the real cause offline: a decoder bug (#1087).
    Our own measurement had a bug too: the skill block we measured ran into the next message, so we first
    reported ~150 tokens where the model gets ~120. A review before submission caught it, every
    document in this repo now gives the corrected figure, and we posted the correction on the issue
    itself ([#1184](https://github.com/openminion/openminion/issues/1184#issuecomment-7770940017)).

11. **A live run is a sample.** The same plan gave 7, 8 and 7 right picks, and 3, 1 and 2 swapped
    answers, over three runs. A recording makes one run repeatable, not representative: rehearse more
    than once before trusting a borderline verdict.
