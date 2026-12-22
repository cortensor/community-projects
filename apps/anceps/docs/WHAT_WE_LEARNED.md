# What We Learned

Product feedback for OpenMinion, from building Anceps on 0.1.27. Each item says what we saw, what we did about it, and what we think would help the next builder. We have not yet opened issues for these, and we have not read the existing issues in full, so none of them is claimed to be new. The evidence is in [MEASUREMENTS.md](https://github.com/Dominion116/anceps/blob/main/docs/MEASUREMENTS.md).

## Suggestions, most useful first

1. **Do not force a tool in the freshness call, or skip it when a tool has already run.** Claude Sonnet 5.5 refuses `tool_choice: {type: "tool"}` with a 400 on every turn, three times per turn. It cost nothing and the turn finished, but it is noise and delay. Haiku 5.5 and Haiku 4.5 accept it.
2. **Make the Anthropic preset match current models.** Do not write `temperature` for models that reject it, and do not default `max_tokens` to 1024 for models that think before answering. We had to edit both by hand after setup.
3. **Let `openminion setup` run without the secret present.** It stores only the variable's name but still refuses to start unless the variable is set. This pushes people toward pasting a real key into scripts and chat.
4. **Say clearly how to end a turn after a tool runs.** Without `cancel_event`, one turn went on for 175 seconds and 21,772 tokens after its tool had already succeeded. A documented "stop after this tool" option would save tokens for every agent that returns data through a tool.
5. **Make confirmation rules easier to predict.** A tool marked only `idempotent=True` was treated as a write and stopped for confirmation until we set `min_scope="READ_ONLY"`. The relation between the flags and the confirmation rule is hard to guess.
6. **Make memory capture opt-in, or give it a schema that tool-based providers accept.** It was on by default and its extra calls failed on Groq.
7. **Honour the provider's "try again in" time on `429`.** Retries came less than a second apart.
8. **Report when a model does not call the tool.** A turn that ends in plain text looks like a success. Anceps treats success as "our tool ran", and a turn result that says so would help everyone.

## What worked well

- The approval callback. It paused exactly where we needed it, gave us the old and new wording, and both answers behaved correctly.
- Per-agent model profiles. Three Claude models in one run, and the reported model matched the request every time.
- Sessions. Isolating each builder was easy and made the comparison trustworthy.

## What we learned about the idea itself

- A gap you expect is not always a gap you get. On the checkout spec the four programs mostly agreed. On the library late-fees spec they split in all three recorded runs, with one, two and three splits.
- A fix can fail. In one run a corrected sentence opened a new gap in round two. That is why Anceps rechecks with new builders.
- "No splits found" means only that these models read the spec the same way. It does not prove the spec is clear, and the app says so.
