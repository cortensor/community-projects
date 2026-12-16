# Demo video script

About 2:45 after the edit. Record one talking-head take of the lines below; the screen recordings, animation, captions and sound are added in the edit. The cued version (what appears on screen under each line) is in the editing project, not here.

## Lines

Hi, I'm Rohit. Introducing Gauntlet.
It's a test suite for the OpenMinion SDK that runs on the model you actually plan to ship with, and when a test fails, an agent tells you whether you just found a new bug.
Here's the thing that made me build it.
I made an OpenMinion agent with no tools of my own and asked it to say OK.
The SDK still attached eight built-in tool schemas, so the request was almost forty-five thousand bytes, and Groq's free tier rejected it before the model read a word.
It worked on my laptop, and nothing in my tests told me it would break on the provider.
So that's the gap Gauntlet fills.
There are thirty-six probes, one per contract, across all ten OpenMinion building blocks, from tools and permissions to memory, skills and delegation.
None of them ask a model to grade prose.
A probe passes on something it can measure: a canary token only a tool knows, a counter inside the tool function, the Python type an argument arrived as, or a stopwatch.
And because every check is mechanical, the same suite runs on any model.
I ran it on Groq, Gemini and Gemma 4, and this heatmap is every building block against every model.
Here's a failure that surprised me.
openminion skill test tells you to add a Goal section, and when you add one, it still says the Goal section is missing.
So is that new, or did someone already file it? That's the triage agent's job.
Four OpenMinion agents run in a row.
The investigator reads the evidence and searches three hundred fifty-two OpenMinion issues offline, the classifier returns a typed verdict, and a reviewer subagent checks it.
The last one wants to call save_bug_draft, which is a write tool, so OpenMinion's approval callback stops and asks me first.
I allow it once, and the draft lands in reports slash drafts.
And when a failure isn't new, it says so: a misspelled forced tool name gets silently dropped, and the agent matched it to issue eleven-oh-four instead of writing a duplicate.
Across the whole suite it found two SDK bugs nobody had reported, and I wrote a fix and a test for each.
The last piece is comparing providers.
Pick two targets and you get every probe where they split, block by block.
Put Cortensor Portal next to Groq, both serving gpt-oss-20b, and any split comes from the network or the adapter, not the weights.
It's open source, the offline suite runs in about ten seconds with no key, and the dashboard is live right now.
Run it on your model before you ship.

## Recording tips

- Light in front of you at eye level, never only behind you.
- Phone camera (or iPhone as Continuity Camera) beats a laptop webcam. 16:9, landscape. Head and shoulders, centered.
- Quiet room. Earbud mic is fine.
- Hit record, **clap once** with your hands in frame, wait a second, then start. The clap syncs picture and voice and gets cut.
- One take. If you stumble, pause, then say the whole sentence again; the edit keeps the last attempt.
- Talk to one person, not an audience. Leave a second of silence at the start and end.
- Record a 5 second test first and send it; it gets checked for frame rate, light and sound before the real take.
- Send the raw file, untrimmed.
