# Mintwise

A plain-language safety check for Solana tokens, built on the [OpenMinion](https://pypi.org/project/openminion/) SDK with a small model that runs on your own machine. No API key and no cost.

You give it a token address. It looks the token up, applies a fixed set of rules (can new tokens still be minted, can wallets be frozen, how concentrated are the holders, how deep is the liquidity, and so on), and writes a short brief. Anything the data does not report is shown as "not reported", never guessed.

Built by Berry Creative LLC for Cortensor Hackathon #5. The same rules power our Android app, Secondlook.

**Demo video (76 s):** [mintwise-demo.mp4](https://github.com/BerryCreativ/mintwise/raw/2cad9ea30633b253e0d047b5407d1b1454dbf5ed/docs/demo/mintwise-demo.mp4). The video is made of rendered terminal frames of a real run, not a screen recording. The brief and watch scenes come from one run, and the test scene was recorded separately at v0.1.3; the full text is in [docs/demo/sample-run.txt](docs/demo/sample-run.txt).

> The token shown in the demo and below (JUP) is example data. It is not a recommendation.

## What it does

```text
$ mintwise token JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN
========================================================================
Be careful: some warning signs
------------------------------------------------------------------------
The Solana token mint address JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN has been checked. The result is AMBER: Be careful: some warning signs. The token has a price of $0.1900 and a liquidity of $3.04M. There is a concentration of holders, with the top 10 holders owning 64.7% of the supply. Four checks have passed successfully.
Look at first: JUP
========================================================================
Facts the brief is based on (straight from the data, not from the model):
TOKEN JUP (Jupiter) mint JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN
  result: AMBER: Be careful: some warning signs
  price $0.1900; liquidity $3.04M
  [AMBER] Concentrated holders: Top 10 holders own 64.7% of supply.
  4 checks passed

Brief written by the model and verified against the data. Turns: 1. Time: 224s.
Data provided by CoinGecko (https://www.coingecko.com/en/api)
For information only. Not financial advice, and not an endorsement of any token.
```

Output of a real run, including the approval prompts and the test run: [docs/demo/sample-run.txt](docs/demo/sample-run.txt). It is the program's own output with only the timestamped log lines removed (and the log text that shared a line with the approval prompt); no command lines or notes were added, so the commands are not shown. The brief itself took 224 s, and the whole command took 227 s, on a CPU-only machine.

Commands:

| Command | What it does | Needs the model |
|---|---|---|
| `mintwise token <mint> [<mint> ...]` | Brief on up to 5 tokens | yes |
| `mintwise wallet <address>` | Brief on the biggest tokens in a public wallet (read-only, never connects) | yes |
| `mintwise ask "<question>"` | Follow-up question on the last brief, same conversation | yes |
| `mintwise watch <mint>` | Add a token to a local watchlist after you approve | yes |
| `mintwise flags <mint>` | The rule engine on its own, no model | no |

## Setup

You need Python 3.11 or newer and [Ollama](https://ollama.com).

```bash
git clone https://github.com/BerryCreativ/mintwise && cd mintwise
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"            # installs openminion 0.1.26 and pytest
ollama pull qwen2.5:3b             # small model with tool calling
bash examples/setup_local_model.sh # writes an OpenMinion config for Ollama
export OPENMINION_CONFIG="$PWD/openminion-home/.openminion/agents.json"
mintwise token JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN
```

Run the tests (no network, no model): `pytest`. The test scene in the demo video and the test output in `docs/demo/sample-run.txt` come from this command, run in a fresh clone with an empty environment (it printed `30 passed in 1.80s`):

```bash
env -i HOME="$(mktemp -d)" PATH="$PWD/.venv/bin:/usr/bin:/bin" python -m pytest -q -p no:cacheprovider
```

## How it works

The model writes the words. The facts stay outside it.

1. An OpenMinion `Agent` with read-only tools (`check_token`, `scan_wallet`) fetches the data. Each tool also writes structured results into a ledger.
2. The model writes a short brief. A **grounding check** compares it with the ledger: every figure must appear in the tool output, tokens with warnings must be named, unchecked addresses must be admitted, and it may not give advice or call a token safe.
3. A failing brief gets one correction turn in the same session. If it fails again, or the model times out, Mintwise prints a plain brief built from the ledger and says why.
4. An **address guard** repairs or refuses addresses the model changes while copying them.
5. `watch` uses a tool that writes a file, so OpenMinion asks for approval through `approval_callback` first.

Details and code pointers: [docs/SDK_WORKFLOW.md](docs/SDK_WORKFLOW.md).

## For the Cortensor judges

- SDK workflow: [docs/SDK_WORKFLOW.md](docs/SDK_WORKFLOW.md)
- Building blocks tested: [docs/BUILDING_BLOCKS_TESTED.md](docs/BUILDING_BLOCKS_TESTED.md)
- What we learned: [docs/WHAT_WE_LEARNED.md](docs/WHAT_WE_LEARNED.md)
- Status and release notes: [STATUS.md](STATUS.md), [RELEASE.md](RELEASE.md)

## Settings

| Variable | What it does |
|---|---|
| `OPENMINION_CONFIG` | The OpenMinion config file (or pass `--config`). |
| `MINTWISE_MODEL` | Model name used by `examples/setup_local_model.sh` (default `qwen2.5:3b`). |
| `MINTWISE_WATCHLIST` | Where the watchlist is saved (default `var/watchlist.json`). |
| `MINTWISE_RPC_URLS` | Comma-separated Solana RPC addresses to read wallet contents from. |

## Limits

- Slow on a CPU: a brief takes a few minutes with a 3B model.
- Data covers only what CoinGecko onchain and a public Solana RPC report. A token that looks clean here can still be a scam, and a flagged one can be legitimate. Missing signals are listed as "not reported".
- Our runs used Qwen2.5 3B Instruct (4-bit, Q4_K_M), downloaded as a GGUF file and served by Ollama under the local name `qwen25-3b`, because the Ollama registry was not reachable from our build machine. The `ollama pull qwen2.5:3b` line above is the normal route for anyone else. If you use another local name, set `MINTWISE_MODEL` before running the setup script, and make sure the model's chat template supports tool calls.
- Cortensor Portal and Gemma4 were not tested.

Data provided by [CoinGecko](https://www.coingecko.com/en/api).

For information only. Not financial advice, and not an endorsement of any token.

## About

We're a small business, and we're excited and eager to be part of history in the blockchain community.

## Licence

MIT, see [LICENSE](LICENSE). Copyright Berry Creative LLC.
