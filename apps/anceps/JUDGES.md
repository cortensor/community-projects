# Guide for judges

This page helps you judge Anceps quickly and fairly. It shows where each scoring criterion is answered, how to check each claim, and what does not work yet. Everything here can be checked from the links.

**Anceps** finds the unclear sentences in a written spec. Four AI agents on three Claude models each write a program from the same spec, in separate OpenMinion sessions. Ordinary code runs every program on the same inputs and compares the answers. Where the programs differ, the spec allowed more than one reading, and Anceps shows the sentence responsible and the input that proves it. The person chooses what they meant and approves new wording, and four new agents rebuild from the corrected spec to check that they now agree.

## Links

| What | Where |
| --- | --- |
| Demo video (3 min 26 s) | https://youtu.be/7Tfvy8oedro |
| Live app | https://ancepss.vercel.app |
| Source code | https://github.com/Dominion116/anceps |
| Submission PR | https://github.com/cortensor/community-projects/pull/275 |
| Building Blocks Tested | [docs/BUILDING-BLOCKS.md](https://github.com/Dominion116/anceps/blob/main/docs/BUILDING-BLOCKS.md) |
| What We Learned | [docs/WHAT-WE-LEARNED.md](https://github.com/Dominion116/anceps/blob/main/docs/WHAT-WE-LEARNED.md) |
| Every measurement, including the runs that found nothing | [docs/MEASUREMENTS.md](https://github.com/Dominion116/anceps/blob/main/docs/MEASUREMENTS.md) |
| OpenMinion, the SDK we build on | https://github.com/openminion/openminion |

## Choose how much time you have

**5 minutes: watch and read.**
1. Watch the demo video. It shows one real run from start to finish.
2. Read [what a real run looked like](https://github.com/Dominion116/anceps/blob/main/docs/MEASUREMENTS.md) in the measurements, then the two notes above.

**15 minutes: use the live app.**
1. Open https://ancepss.vercel.app and choose **Test a spec**.
2. Choose **Load the sample spec**. It is a library late-fees rule with one worked example.
3. Choose **Start the live run**. Four builders write programs, the programs run on about 60 inputs, and the split appears in a few minutes.
4. Open the split. You will see the quoted sentence, the simplest input that shows the difference, the answer each reading gives, and which builders gave it. The builder cards show which Claude model each one used.
5. Choose the reading you meant, then approve or reject the new wording. Round two runs four new builders on the corrected spec and reports whether the fix held.

The live run is paid for by the project, and **there is one shared run a day for everyone**, so it may already be taken. If it is, use the terminal path below or rely on the video.

**30 minutes: run it yourself.** You need Python 3.11 or newer, Node 24 and an Anthropic API key. A GitHub Codespace on the repository has the tools ready. A run costs 4 to 12 cents in our runs, and it stops by itself at a $5 spend limit.

```sh
python3 -m venv .venv && .venv/bin/pip install -r server/requirements.txt
(cd runner && npm install)
export ANTHROPIC_API_KEY=...          # read from the environment, never written to a file
bash server/checks/setup_claude.sh    # builds the three agents

cd server
../.venv/bin/python -m anceps doctor  # checks the set-up, never shows the key
../.venv/bin/python -m anceps run \
  --spec ../specs/late-fees/spec.txt \
  --example ../specs/late-fees/example.txt \
  --db run.sqlite
```

The run asks which reading you meant and whether to approve each new wording. Add `--auto` to answer every question from a script. The result then says so.

Tests use stand-in models, so they cost nothing and need no key:

```sh
(cd runner && npx tsc --noEmit && npx vitest run)   # sandbox, comparison, grouping, shrinking
(cd server && ../.venv/bin/python -m pytest -q)     # loop, roles, limiter, store, API
```

## The scoring criteria, and where to look

### Working functionality and a useful outcome (25%)
- **What to check:** a real run ends with a split, a chosen reading, an approved edit, and a round two that confirms the fix.
- **Evidence:** the demo video, and the recorded runs in [docs/MEASUREMENTS.md](https://github.com/Dominion116/anceps/blob/main/docs/MEASUREMENTS.md). On the library late-fees spec the programs split in all three recorded runs, with one, two and three splits.
- **The useful part:** the output is a corrected spec you can copy or download, with the exact input that proves each gap.

### Meaningful OpenMinion SDK usage (20%)
OpenMinion is the runtime for every agent. Nothing calls a model without it.

| Where | What it does |
| --- | --- |
| [server/anceps/runner_sdk.py](https://github.com/Dominion116/anceps/blob/main/server/anceps/runner_sdk.py) | `run_role`: one `Agent`, a new session every time, `forced_tools`, `approval_callback` and `cancel_event` |
| [server/anceps/tools.py](https://github.com/Dominion116/anceps/blob/main/server/anceps/tools.py) | The custom tools each role must call: `submit_contract`, `submit_program`, `submit_inputs`, `submit_finding`, `propose_edit` |
| [server/anceps/roles.py](https://github.com/Dominion116/anceps/blob/main/server/anceps/roles.py) | The instructions for the framer, builders, prober, reader and editor |
| [server/anceps/loop.py](https://github.com/Dominion116/anceps/blob/main/server/anceps/loop.py) | The two-round loop that calls the roles |
| [server/anceps/cli.py](https://github.com/Dominion116/anceps/blob/main/server/anceps/cli.py) | The command line, including `doctor` |

Blocks used: agent execution, custom tools with `forced_tools`, several models through agent profiles, sessions, approvals, cancelling a turn, and error handling. The detail, with what worked and what did not, is in [docs/BUILDING-BLOCKS.md](https://github.com/Dominion116/anceps/blob/main/docs/BUILDING-BLOCKS.md).

### Reproducibility and demo quality (20%)
- Setup and run steps are above and in the [README](https://github.com/Dominion116/anceps/blob/main/README.md). A `doctor` command checks the setup without showing the key.
- Runs are saved in SQLite and can be resumed (`resume --run-id`) or exported (`export`).
- The video shows a real run. The waiting parts are sped up and labelled "Sped up".

### Building-block findings and improvement feedback (25%)
- [docs/BUILDING-BLOCKS.md](https://github.com/Dominion116/anceps/blob/main/docs/BUILDING-BLOCKS.md) lists each block, what we used it for, and the result.
- [docs/WHAT-WE-LEARNED.md](https://github.com/Dominion116/anceps/blob/main/docs/WHAT-WE-LEARNED.md) has eight concrete suggestions for OpenMinion, for example that Claude Sonnet 5.5 refuses the forced-tool call OpenMinion adds to every turn, and that the Anthropic preset writes a temperature and a token limit that the new models reject.
- Every finding comes from our own measurements. We did not read the existing OpenMinion issues in full, so we do not claim any finding is new, and we have not opened bug reports or fix PRs.

### Relevance to Cortensor builder workflows (10%)
Anceps is for anyone who writes a spec before they build: it finds the sentence two readers would build differently. It does not use Cortensor Portal or Gemma4, because we did not have access.

## How the claims are checked

| Claim | How it is checked |
| --- | --- |
| "These programs give different answers" | Ordinary code runs the programs in a QuickJS sandbox and compares the outputs. No model decides it ([runner/src/](https://github.com/Dominion116/anceps/blob/main/runner/src/)) |
| "The spec says this sentence" | The reader's quote must appear in the spec word for word, or it is refused ([server/anceps/guards.py](https://github.com/Dominion116/anceps/blob/main/server/anceps/guards.py)) |
| "The builders used different models" | The model name in each provider reply is compared with the one the job was given, and a mismatch stops the run |
| "The spec changed only with approval" | `propose_edit` is `dangerous=True`, so OpenMinion pauses and calls our `approval_callback`. A rejected edit does not run |
| "The fix held" | New builders see only the corrected spec, and code checks that they give the person's chosen answer on the input that caused the split |
| "The programs are safe to run" | Model-written programs run only in QuickJS compiled to WebAssembly, with no network, storage or clock, and limits of 200 ms and 16 MB a call |
| "No key leaks" | The key is read from the environment and stripped from anything stored or shown. In our checks, no file under the OpenMinion folders or the home folder contained it |

## What does not work, or is not proved

Please weigh these when you score.

- **"No splits found" is not "your spec is clear".** All three models come from one company and can share a blind spot. The app says so on the report page.
- **A gap you expect is not always a gap you get.** On the checkout demo spec the four programs mostly agreed. Only the library late-fees spec split reliably in our runs.
- **A fix can fail.** In one recorded run a new wording opened a new gap in round two, and one fix did not hold.
- **The counts are small.** They come from single runs, not averages, and the same spec found one split in one run and three in another.
- **One shared live run a day.** A visitor may find it taken. The site also has a "Watch a sample run" replay. That replay is **hand-written sample data, labelled as such on every screen**. It is not model output, and it is not the evidence for our claims.
- **Not tested:** Cortensor Portal, Gemma4, OpenMinion delegation (`subagent`), and memory beyond switching it off.
- **Programs run on the server for now.** Running them in the browser is not built.

## Credits and disclosure

- Built with OpenMinion 0.1.27, Anthropic's Claude models, FastAPI, SQLite, React, Vite and QuickJS. Licence: MIT.
- Running independent versions of a program and comparing them comes from N-version programming and differential testing.
- Built with AI assistance (Claude Code). The demo narration is a text-to-speech voice.

## Contact

Questions about the submission: open an issue at https://github.com/Dominion116/anceps/issues or comment on the [submission PR](https://github.com/cortensor/community-projects/pull/275).
