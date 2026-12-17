# FirstBad

[![CI](https://github.com/Investorquab/firstbad/actions/workflows/ci.yml/badge.svg)](https://github.com/Investorquab/firstbad/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

FirstBad answers the questions you have about a bug in a Python package you depend on:

- Is the latest release still broken?
- Which release broke it, and which release fixed it?
- Which versions should you pin or avoid?

It installs real releases from PyPI, each in its own environment, and runs one test against them, searching the release history the way `git bisect` searches commits. With an OpenMinion agent, it can also start from a bug report: the agent writes the test, and FirstBad only believes what it saw the test do.

Built for Cortensor Hackathon #5 on the OpenMinion 0.1 Python SDK (`openminion>=0.1.27,<0.2`).

```
0.1.0                                            0.1.27
? x     x .   .             .                         .
  ^       ^
  since 0.1.1
x bug   . ok   ? couldn't run   (blank) not tested
```

**Demo video (3 min):** https://youtu.be/lvugLagvp0E

**Judges:** every judging criterion, with where to check it, is on one page: [`docs/JUDGES.md`](docs/JUDGES.md).

## Why not a plain bisect

Other release-bisect tools ask one question per release: did the test pass? Old releases often fail for reasons unrelated to the bug, such as an argument that didn't exist yet or a different API. A yes/no search counts those failures as the bug and blames the wrong release.

FirstBad gives each run one of three verdicts:

| Test outcome | Verdict |
| --- | --- |
| exits 0 | **ok**: the behaviour is correct |
| raises `AssertionError` (with your symptom text, if you gave one) | **bug** |
| anything else: `ImportError`, `TypeError`, a crash, a timeout | **couldn't run**: not counted either way |

The search steps around releases that couldn't run. If every release between a good one and a bad one couldn't run, FirstBad gives the boundary as a range instead of guessing.

The bundled demo shows the difference. On OpenMinion issue #251, a plain yes/no bisect blames 0.1.0, which can't run the test at all because `Agent()` had no `config_path` yet. FirstBad answers: broke in 0.1.1 or earlier, fixed in 0.1.5.

## Try it with no key

You need Python 3.11 or newer. Install FirstBad from [PyPI](https://pypi.org/project/firstbad/):

```bash
pip install firstbad
```

For the latest code instead, use `pip install git+https://github.com/Investorquab/firstbad`.

```bash
firstbad demo
```

The demo reproduces OpenMinion #251 (a provider failure returned as a normal answer) on real OpenMinion releases. Its test points every proxy at a dead local port, so nothing leaves your machine and no key is needed. It takes about 2 minutes on GitHub's Linux runners with `uv` installed, and took 7 to 11 minutes on a Windows PC; most of that is installing releases, and a second run reuses them.

The end of the output (Linux, 16 Dec 2026):

```
FirstBad
Still broken on latest  no (0.1.27)
Broke in                0.1.1 or earlier (no older release showed a result)
Fixed in                0.1.5
Affected                >=0.1.1,<0.1.5
Advice                  Upgrade to 0.1.5 or later.

Couldn't run (not counted either way):
  0.1.0: TypeError: Agent.__init__() got an unexpected keyword argument 'config_path'
7 of 28 releases tested.

Plain yes/no bisect, same test, same runs
Broke in                0.1.0 or earlier (no older release showed a result)
...
Where they disagree
  - the yes/no bisect says the bug starts at 0.1.0; FirstBad says 0.1.1
```

Add `--out DIR` to save `firstbad-report.md` and `firstbad-report.json`.

## Check your own bug (no key)

Write a test that exits 0 when the behaviour is correct and raises `AssertionError` when the bug shows. [`examples/click_3458.py`](examples/click_3458.py) checks pallets/click#3458:

```bash
firstbad check click --test examples/click_3458.py --symptom "is None inside convert" --from 8.0.0
```

```
Still broken on latest  no (8.5.1)
Broke in                8.4.0
Fixed in                8.4.1
Affected                >=8.4.0,<8.4.1
Advice                  Upgrade to 8.4.1 or later.

8.0.0                                                               8.5.1
.        .        .           .        .     .     .  .  .  x  .  .     .
                                                            ^  ^
                                                            broke in 8.4.0

13 of 25 releases tested.
```

Useful options:

| Option | What it does |
| --- | --- |
| `--bad VERSION` | a release where you know the bug shows; the search starts from it |
| `--symptom TEXT` | text that must appear in the failure for it to count as the bug |
| `--from`, `--to` | limit the range of releases |
| `--with REQ` | install an extra requirement next to the package (repeatable) |
| `--env NAME` | pass `NAME` from your shell to the test, or set it with `NAME=VALUE` (repeatable) |
| `--pre` | include pre-releases (yanked releases are always skipped) |
| `--out DIR` | write a Markdown and a JSON report |
| `--plain` | no colours, for logs |

If the bug is only in a few releases and you know one of them, pass it with `--bad`. Without it, FirstBad has to find a bad release by sampling, and a short-lived bug can be missed.

FirstBad installs each release once, in a cache folder (`FIRSTBAD_CACHE`, or your user cache folder by default), and remembers each verdict, so a second run is fast. It uses `uv` when it is installed, and `venv` with `pip` otherwise. Each test runs in an empty temporary folder with an empty home folder, and only a short list of system variables is passed to it, plus any you name with `--env`. API keys and other secrets in your environment are not.

## From a bug report to an answer (needs a model)

```bash
firstbad report https://github.com/OWNER/REPO/issues/123 --package PKG --reported 1.4.0
```

`report` takes a GitHub issue URL, a file or plain text. An OpenMinion agent reads the report and writes a test. FirstBad runs that test on the reported release, then searches the releases. Then a second agent finds the line of the release notes that explains the change. The output folder gets:
- the report
- the agent's test
- a ledger of every tool call
- a drafted issue comment, which FirstBad never posts

What keeps a model from producing a confident wrong answer:

- **The ledger decides, not the model.** FirstBad accepts the test only if the ledger shows its last version giving "bug" on the reported release. What the model says about it doesn't count.
- **You approve each run.** Running a test executes code the model wrote, so FirstBad shows you the code and asks first, through OpenMinion's approval callback. Only `--yes` skips this.
- **Tests that prove nothing are rejected:** a test without its symptom phrase, a test that always fails, a test that catches every error.
- **"Unconfirmed" instead of a guess.** If the agent's test never passes on any release, FirstBad calls the result unconfirmed, exits 1 and drafts no comment.
- **Quotes are checked.** A release-note quote is kept only if it appears word for word in the notes.
- **The report is data.** Issue text and release notes go to the model marked as untrusted data, never as instructions.
- **The agent can look without running.** An `inspect_package` tool lets the model read a release's source, signatures and command help, so it doesn't use tests to explore. It reaches only the package's own modules.

### Set up a model

FirstBad uses your OpenMinion configuration. Any OpenAI-compatible endpoint works:

```bash
openminion config init --provider openai
```

In the config file it creates, set `providers.openai.base_url` and `model` for your provider. Put the key in the `OPENAI_API_KEY` environment variable, not in the file. Then pass the file to FirstBad with `--config`, or leave it out to use your default OpenMinion setup.

### How well it works today

These results come from real-model runs on 16 Dec 2026, on Windows 10 with Python 3.13, through an OpenAI-compatible provider. Every run is listed in [`docs/EVIDENCE.md`](docs/EVIDENCE.md).

| Issue | Runs that reached the model | Fully correct | Notes |
| --- | --- | --- | --- |
| pallets/click#3458 | 2 | 2 | an easy case: the issue had a full script and named a good and a bad release |
| OpenMinion/openminion#251 | 9 | 0 | the best run found the right fix release (0.1.5) but the wrong start (0.1.2) |

In the last round on #251, both runs ended without an answer rather than giving a false one. The keyless demo on #251 is correct every time, because a person wrote its test. With a model, the hard part is writing a good test, not the search. [`docs/FIELD-REPORT.md`](docs/FIELD-REPORT.md) explains what went wrong in each round and what we changed.

## How FirstBad uses the OpenMinion SDK

| Building block | Where | Use |
| --- | --- | --- |
| `Agent(instructions, tools, name, config_path)`, `Agent.run(..., approval_callback, timeout_seconds)` | [`agent.py`](src/firstbad/agent.py) | the test writer |
| `@tool(dangerous=True)` and `approval_callback` | `run_test` | runs model-written code only after the user agrees |
| `@tool(min_scope="READ_ONLY", idempotent=True)` | `list_releases` | read-only, so no approval prompt |
| `AgentRunResult.metadata["tool_results"]`, `run_state`, run stats | [`agent.py`](src/firstbad/agent.py), [`report_cmd.py`](src/firstbad/report_cmd.py) | the ledger; request and token counts in each report |
| `subagent(parent, output_type=ChangeReason, tools=[])` | `explain_change` | a structured answer from the release notes |
| `OPENMINION_BRAIN_MAX_TOTAL_LLM_TOKENS` | `write_test_with_agent` | a token budget large enough for a test-writing loop |
| OpenMinion itself, release by release | [`demos/openminion_251.py`](src/firstbad/demos/openminion_251.py) | the demo bisects 28 OpenMinion releases |

The field report covers what we learned about each block, including the limits we hit. One finding, `run_state` reading "completed" for unfinished turns, is filed as [openminion#1207](https://github.com/openminion/openminion/issues/1207); the maintainer says that mapping is deliberate. Our PR [openminion#1212](https://github.com/openminion/openminion/pull/1212), under review, proposes an `AgentRunResult.brain_status` convenience field.

## Limits

- **PyPI packages only.** The test runs on your machine with your Python. A release that can't be installed for that Python is marked "couldn't run".
- **Isolation is not a sandbox.** A test can still read files on your disk, so read model-written tests before you approve them.
- **GitHub's limit.** The issue reader uses GitHub's API, which allows 60 requests an hour without a token. Set `GITHUB_TOKEN` to raise the limit, or pass the report as a file.
- **Model answers depend on the test.** With a model, the answer is only as good as the test it writes. See the table above.

## Develop

```bash
pip install -e ".[dev]"
```

```bash
python scripts/check.py
```

`check.py` runs `ruff` and `pytest`. The tests run offline, against local environments and a scripted OpenAI-compatible fake model ([`tests/support/fakemodel.py`](tests/support/fakemodel.py)). `scripts/e2e_fake_model.py` runs `firstbad report` end to end with the fake model and real PyPI installs.

## License

MIT. See [LICENSE](LICENSE).
