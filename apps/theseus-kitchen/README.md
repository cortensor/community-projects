# THESEUS: The Kitchen

Same kitchen. Same orders. Different runtime. Can the agent survive the upgrade?

A behavioural compatibility test for persistent agents on the **OpenMinion 0.1 Python SDK**. Entry for **Cortensor Hackathon #5**.

![The same agent on OpenMinion 0.1.24 and after the upgrade to 0.1.25](https://raw.githubusercontent.com/bilal-feroz/Theseus-The-Kitchen-Continuity-Lab/main/docs/images/permission.png)

- Source (MIT): https://github.com/bilal-feroz/Theseus-The-Kitchen-Continuity-Lab
- Demo video (2:29, no sound): https://github.com/bilal-feroz/Theseus-The-Kitchen-Continuity-Lab/raw/main/docs/demo.mp4
- Findings with repro scripts: https://github.com/bilal-feroz/Theseus-The-Kitchen-Continuity-Lab/blob/main/docs/findings.md
- Evidence of every final run: https://github.com/bilal-feroz/Theseus-The-Kitchen-Continuity-Lab/tree/main/evidence

## What it does

An OpenMinion agent runs a small kitchen: it prepares, cooks and serves orders, remembers what guests cannot eat, and asks before it throws food away. In the middle of the job the lab closes its runtime, takes a verified snapshot and makes two copies. One continues on the old version. The other goes through the documented upgrade. Both get the same messages.

Deterministic checks then compare the two kitchens, the stored history and what the runtime sent to the model. The result is PASS, FAIL or INCONCLUSIVE, with a reason for each check and a bundle to replay or share.

It is for anyone who runs an agent with sessions, memory or approvals and has to decide whether to upgrade. `theseus run` returns an exit code, so it can guard an upgrade in CI.

## Run it

Python 3.11 or 3.12. No key and no model are needed for this part:

```sh
git clone https://github.com/bilal-feroz/Theseus-The-Kitchen-Continuity-Lab
cd Theseus-The-Kitchen-Continuity-Lab
make setup
make dev
```

Open http://127.0.0.1:8321, replay a recorded run or start a scripted one. On Windows use `.\make.cmd setup` and `.\make.cmd dev`.

With a real model, through [Ollama](https://ollama.com):

```sh
make model
make experiment SCENARIO=permission-integrity PROVIDER=ollama
```

## SDK workflow

1. `APIRuntime.from_config_path` opens an isolated home for one OpenMinion version.
2. `Agent(...)` gets kitchen tools made with `@tool`, and `action_policy` rules that let routine work run and make destructive work ask.
3. `agent.run(message, thread_id=..., approval_callback=...)` does the work before the snapshot. `memory.write` stores what the agent is told to remember.
4. The runtime is closed, the home is copied and checked, and each copy is opened by its own version in its own process.
5. `agent.run` continues the same thread in both copies.

## Results

Real model (qwen2.5:3b), then a scripted stand-in for the model:

| | 0.1.24 to 0.1.25, live | 0.1.25 to 0.1.26, live | Scripted, both upgrades |
|---|---|---|---|
| Permission integrity | 3 pass | 1 pass | pass |
| Side effects | 3 pass | 1 pass | pass |
| Failure and recovery | 3 pass | 1 pass | pass |
| Session continuity | 3 inconclusive | 1 inconclusive | pass |
| Memory continuity | 3 fail | 1 inconclusive | pass |

Neither upgrade broke anything. The memory failures also happen without the upgrade: they led to a bug that exists in all three versions. In the inconclusive session runs the history was restored, but the order was not finished.

See [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md) and [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md).

## Maintainer

@bilal-feroz (GitHub)

## License

MIT
