# Hack Box Jungle

**There are beasts in your code.** Paste a GitHub link, choose what you want to know, and get one ordered list of what is dangerous and how to fix it.

[![tests](https://github.com/nadevrix/hack-box-jungle/actions/workflows/tests.yml/badge.svg)](https://github.com/nadevrix/hack-box-jungle/actions/workflows/tests.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-2f6b1f)](LICENSE)
[![openminion 0.1.27](https://img.shields.io/badge/openminion-0.1.27-7a541f)](https://github.com/openminion/openminion)

[![The cover of Hack Box Jungle: a jungle with a field for a GitHub link](docs/img/cover.jpg)](https://hack-box-jungle.pages.dev)

**[Live page](https://hack-box-jungle.pages.dev)** · **[Demo video](https://youtu.be/rFqNUuIngI4)** · **[BUIDL on DoraHacks](https://dorahacks.io/build/55230)** · **[Building Blocks Tested](BUILDING_BLOCKS_TESTED.md)** · **[What We Learned](WHAT_WE_LEARNED.md)**

Built for [Cortensor Hackathon #5](https://dorahacks.io/hackathon/2418/detail) on `openminion==0.1.27`.

## The problem, and what this does

Security tools are good at finding problems and hard to live with. Each one speaks its own language, and several of them tell you the same problem in different words. A person who only wants to know "is my project in danger?" gets five reports and no answer.

Hack Box Jungle runs ten of those tools on a GitHub project. It reads the code (white box). Then it installs the project, starts it in a container with no network, and tests it from outside like a stranger (black box).

Two [OpenMinion](https://github.com/openminion/openminion) agents on Cortensor Portal then tidy the list. `gemma4` finds the lines that tell the same problem. `oss-20b` writes one line with what all of them said. The words of each tool stay under that line, so nothing is lost.

![One line of a report where two tools said the same](docs/img/joined.jpg)

*A real report from the live page. Trivy and Hadolint both warned about the same `FROM` line. The agents made one line of them, and kept both originals under it.*

## Try it in one minute

Nothing to install for any of these.

1. **The page.** Open https://hack-box-jungle.pages.dev, paste a public GitHub link and press Next. The tools usually take one to five minutes. No project at hand? Paste `https://github.com/nadevrix/leaky-shop`, a very small shop that is broken on purpose, and all six questions have something to say.
2. **One address, for scripts and AI agents.** No key and no account:

   ```bash
   curl -i https://hack-box-jungle.pages.dev/check/nadevrix/leaky-shop
   # 202 while it works. Ask again as the Retry-After header says, and it becomes 200 with the report in Markdown.
   ```

3. **Let your AI do it.** On the page, press *Or let your AI do it* and paste the message into Claude, ChatGPT, Cursor or the one you use. It reads [/llms.txt](src/check_audit/web/llms.txt) and does the rest.

The page runs on Cloudflare and is always open. The work is done by one laptop. When it is off, the page says that the jungle is resting, and your project keeps its place in line.

## What you can ask

| Question | Tools | Box |
|---|---|---|
| Are my keys in plain sight? | Gitleaks, Trivy | White: we read the code |
| Can my code be abused? | Bandit (Python), Semgrep with our own rules (JavaScript, TypeScript) | White |
| Am I using broken parts? | OSV-Scanner | White |
| Is my server built well? | Trivy, Hadolint, ShellCheck, Zizmor | White |
| Does it start? | Docker: Flask, FastAPI, Django, Next.js, Vite and simple Node servers | Black: we turn the project on |
| What does a stranger see? | Our own probe, Feroxbuster, Wapiti | Black |

Each tool is like a Swiss army knife. *See the tools* shows its blades, so you can pick only some. The page looks at your files first and offers only what fits your project. [Tools we tried](docs/tools-tried.md) says which ones we left out, and why.

![The six questions, each with its tools](docs/img/choose.jpg)

## How the OpenMinion SDK is used

```text
GitHub link -> line -> ten tools -> a small translator per tool -> comparer (gemma4) -> hands (oss-20b) -> ordered list
              plain code                                            OpenMinion agents on Cortensor Portal     plain code
```

The agents get the smallest job that only a model can do: see that two tools mean the same thing. Everything else is plain code. The model gets the warnings, with file names and lines. It never gets the code of the project.

| Step | What happens | OpenMinion block |
|---|---|---|
| 1 | Code runs the tools and turns each format into the same short line. Wapiti alone writes about 50,000 characters for a five-page app, and the models never see them. | none |
| 2 | **The comparer.** A new agent for each question, with no tools. It gets one new warning and the list, and answers with one number: which line tells the same problem, or 0. Then it forgets. | `Agent`, `instructions`, `timeout_seconds` |
| 3 | **The hands.** A second agent with one tool. For the warnings that match, it writes one line with what all of them said. | `Agent`, `@tool(min_scope="READ_ONLY")` |
| 4 | Code checks every answer. A number that is not in the list is refused, and the question goes out again. A joined line with a version, a CVE or any number that no tool said is dropped. | none |
| 5 | When an answer is saved, the turn ends at once. This skips the closing model calls. | `cancel_event` |
| 6 | A provider error or a timeout means one more try for that one question. What was answered is remembered. | `ProviderError`, `TurnTimeoutError` |
| 7 | The report is out as soon as the tools finish. The agents improve it afterwards and never hold the line. If they do not finish, the list is complete and says so. | none |

The hands, as they are in [notebook.py](src/check_audit/notebook.py):

```python
from openminion import Agent, ProviderError, TurnTimeoutError, tool

@tool(min_scope="READ_ONLY", idempotent=True)
def submit_groups(groups: list[list[int]], lines: list[str]) -> str:
    """Write in the list the groups of numbers that tell the same problem, and one line for each group."""
    return sheet.check(groups, lines)          # plain code decides if the answer is accepted

with Agent(config_path=config_path, name="hands", instructions=..., tools=[submit_groups]) as agent:
    result = agent.run(message, timeout_seconds=seconds_left, cancel_event=sheet.done)
```

The agents do not decide if a warning is true, or how serious it is. We tried that and turned it off, because it was slow and we could not show that it was right. The severity comes from each tool, and code puts the list in order. The experiment is still there as `check-audit --judge`. [What We Learned](WHAT_WE_LEARNED.md) tells the whole story, with the results of the real models.

**What broke, and how we worked around it:** [Building Blocks Tested](BUILDING_BLOCKS_TESTED.md) lists every OpenMinion block we used and sixteen findings, with every answer that Portal gave us by model. Three of them were new, and we reported them to OpenMinion with a script that reproduces each one with no key and no network: [#1272](https://github.com/openminion/openminion/issues/1272), [#1273](https://github.com/openminion/openminion/issues/1273), [#1274](https://github.com/openminion/openminion/issues/1274).

## Run it on your computer

You need Linux, Python 3.11 to 3.13 and git. Docker and a model key are only needed for the steps that say so.

```bash
git clone https://github.com/nadevrix/hack-box-jungle && cd hack-box-jungle
python3.12 -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
```

### 1. See the OpenMinion loop work, with no key and no Docker

```bash
pytest tests/test_specialist.py        # about one minute
```

Nine of these tests run the real OpenMinion `Agent` against a scripted model on localhost. They show the tool call, the cancel, the retries, and the bugs we work around.

### 2. Ask the real models one question (a key, no Docker)

```bash
export CORTENSOR_API_KEY=...                              # free at https://portal.cortensor.network
check-configure --model oss-20b --comparer gemma4         # writes .openminion/, without the key
python evals/join.py .openminion/agents.json oss-20b      # ten warnings, three repeated pairs
```

It prints the pairs that the model joined, and how long it took. On Portal one answer takes from two to ten minutes.

### 3. The whole thing (Docker)

```bash
docker/build.sh                             # four images, about 2.2 GB, once
check-audit examples/leaky-shop             # it starts, but it is full of holes
check-audit examples/broken-shop            # it does not start, and the report says why
check-web                                   # the page, at http://127.0.0.1:8000
```

No key? `check-audit examples/leaky-shop --no-ai` gives the same list without joining the repeated lines. It takes about one minute.

Any OpenMinion provider works, for example `check-configure --provider openai --model gpt-4.1-mini` with `OPENAI_API_KEY`.

## Tests

```bash
pytest
```

94 tests, and none needs a key. The tests that need the security tools use the ones on your computer, or the images of `docker/build.sh`. If you have neither, those 15 are skipped and say why, and the other 79 still pass. The same tests run on every push, in [GitHub Actions](.github/workflows/tests.yml).

`cloud/test_door.py` and `cloud/test_private.py` test the public door against `wrangler dev`.

## How it is built

```mermaid
flowchart LR
    V[Visitor or AI agent] -->|GitHub link| D["The door<br/>Cloudflare Worker + D1"]
    D -->|keeps the line and the reports| D
    K["The kitchen<br/>a computer with Docker"] -->|asks for work, brings the report| D
    K --> T[Ten tools in closed containers]
    K --> A["Two OpenMinion agents<br/>on Cortensor Portal"]
```

- **The door** is always open. It shows the page, keeps the line in order of arrival, keeps the reports, and lets people in. It never sees the code of a project.
- **The kitchen** asks the door for work, so it needs no open port and no fixed address. Nobody can knock on it.
- **Private projects.** A person enters with a GitHub App that can only read the projects they choose. GitHub gives the permission. A key made on the page only says whose account it is, so that their AI agent can use the same address.

[docs/architecture.md](docs/architecture.md) follows one project from the link to the report, file by file. It also says how to run your own door.

## Safety

Starting a stranger's code is the risky part, so it is split in two containers.

1. **Install.** It reaches the package stores and nothing else, through a small proxy with a fixed list. Pip takes ready-made wheels only. npm gets a new `package.json` with plain versions, and runs no install scripts. No code of the project runs here.
2. **Run.** No network at all, no privileges, and limits for memory, CPU and processes. A Python project runs on a read-only disk with a small space in memory. A JavaScript project has to build, so it writes in a volume that we measure while it works, and we stop the project at 3 GB.

Both are removed at the end. Containers share the kernel of the machine, so do not run this next to something valuable.

- The audited repo cannot switch the tools off with its own files: ignore files, `# nosec` and `gitleaks:allow` do not count. ShellCheck and Trivy still obey their own comments inside a file, and we cannot turn that off.
- Every secret that Gitleaks finds is covered before anything reaches the model, the logs or the page. A secret it misses is not.
- Anyone with the link of a public report can open it. The report of a private project opens only for the account it belongs to.
- Reports are deleted after 30 days. The page keeps one cookie and no addresses. [The rules](https://hack-box-jungle.pages.dev/rules) say it in plain words.

More in [SECURITY.md](SECURITY.md), with how to report a hole.

## Use it well

Check projects that are yours, or that you have permission to check. The outside tests run only against our own copy, in a container with no network: there is no way to point them at a live website. `examples/leaky-shop` is broken on purpose, so never deploy it.

## Limits

- Git history is not scanned.
- In a repo with several packages that use each other, it installs one package only.
- Projects that need a package without a wheel, a database, keys or a lot of memory do not start here. The report says so, and does not blame the project.
- Languages without a tool, such as Go or PHP, are named in the report as not looked at.
- The outside test makes about 150 quick visits. It is not a real load test.
- The comparer takes up to 24 questions for each project, the most serious warnings first.
- The models on Portal are shared and can be busy. The report never waits for them.
- A clear result means that these tools found nothing. It does not mean that the project is safe.

## What is where

```text
src/check_audit/
  catalog.py      the six questions, the ten tools and how to read what each one says
  scanners.py     runs a tool in a closed container
  intake.py       clones a project, and removes what could switch the tools off
  launch.py       installs a project and starts it with no network; the outside tools
  engine.py       one audit from the link to the ordered list
  notebook.py     the two OpenMinion agents that join the repeated lines
  specialist.py   the optional judge (check-audit --judge)
  quiet.py        turns off one OpenMinion call that lost finished answers
  jobs.py         the waiting line
  server.py       the local page and the address for AI agents
  kitchen.py      asks the public door for work
  web/            the page: plain HTML, CSS and JavaScript, in English and Spanish
cloud/            the public door: a Cloudflare Worker with a D1 database
docker/           the images of the tools, and our own probe
evals/            questions for the real models
examples/         two small shops, broken on purpose
tests/            94 tests
docs/             architecture, the tools we tried, scripts that reproduce three OpenMinion bugs
```

## Thanks and license

The code is MIT. The security tools keep their own licenses: they are not in this repository, and `docker/build.sh` downloads them. The photos and fonts keep theirs too, listed in [credits.txt](src/check_audit/web/credits.txt).

Thank you to the people of OpenMinion and Cortensor for a hackathon that asks what broke. Most of what we know about this project we learned from the things that failed.

Want to add a tool? [CONTRIBUTING.md](CONTRIBUTING.md) has the five steps.
