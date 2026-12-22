# Anceps

**Find out how many ways your spec can be read.** Built for Cortensor Hackathon #5 with the OpenMinion 0.1 Python SDK (`openminion==0.1.27`).

Two good developers can read the same spec and build different things, and nobody notices until a customer does. Anceps makes that happen early, on purpose. Four AI agents each write a small program from your spec, alone and in separate OpenMinion sessions. Ordinary code runs every program on the same inputs and compares the answers. Where the programs differ, the spec was open to more than one reading, and Anceps shows the sentence responsible, the simplest input that proves it, and what each reading gives. You choose what you meant and approve new wording, and four new agents rebuild from the corrected spec to check that they now agree.

The key claim, "these programs give different answers", is proved by running the programs. It is not a model's opinion.

## Links

| What | Where |
| --- | --- |
| Source code, with full setup steps | https://github.com/Dominion116/anceps |
| Live app | https://ancepss.vercel.app |
| Demo video (3 min 26 s) | https://youtu.be/7Tfvy8oedro, and the file in this folder: [docs/demo/anceps-demo.mp4](docs/demo/anceps-demo.mp4), with subtitles in [docs/demo/anceps-demo.srt](docs/demo/anceps-demo.srt) |
| OpenMinion, the SDK we build on | https://github.com/openminion/openminion |
| Guide for judges | [JUDGES.md](JUDGES.md) |
| Building Blocks Tested | [docs/BUILDING_BLOCKS_TESTED.md](docs/BUILDING_BLOCKS_TESTED.md) |
| What We Learned | [docs/WHAT_WE_LEARNED.md](docs/WHAT_WE_LEARNED.md) |
| OpenMinion SDK workflow | [docs/SDK_WORKFLOW.md](docs/SDK_WORKFLOW.md) |
| A real run, step by step | [examples/real-run-2026-12-18.md](examples/real-run-2026-12-18.md) |

The full project (the Python server and agents, the TypeScript sandbox and the React app) lives in the repository above. This folder holds the submission files and the example, so the folder stays small.

## One working example

The sample is a library late-fees rule in [examples/late-fees/](examples/late-fees/). The fastest way to try it:

1. Open https://ancepss.vercel.app and choose **Test a spec**.
2. Choose **Load the sample spec**, then **Start the live run**.
3. Open each split, pick the reading you meant, and approve the new wording. Round two checks the fix.

A real run uses Claude models paid for by the project, and there is one shared live run a day, so it may already be taken. The demo video and the [recorded run](examples/real-run-2026-12-18.md) show what it does. To run it yourself from a terminal you need Python 3.11 or newer, Node 24 and an Anthropic API key. The commands are in the [repository README](https://github.com/Dominion116/anceps#in-the-terminal).

## Models

| Job | Model |
| --- | --- |
| Builder A, reader, editor | Claude Sonnet 5.5 |
| Builders B and D, framer, prober | Claude Haiku 5.5 |
| Builder C | Claude Haiku 4.5 |

## Limits

"No splits found" means only that these models read the spec the same way. It does not prove the spec is clear. A run can find fewer splits than we saw. In our real runs the library late-fees spec showed one to three splits, and a checkout spec mostly showed none.

## AI assistance

This project was built with AI assistance (Claude Code). The runtime uses Anthropic's Claude models through OpenMinion. The demo video uses a text-to-speech voice for the narration.

## Maintainer

@Dominion116 on GitHub.

## License

MIT. See [LICENSE](LICENSE).
