# How it is built

This page follows one project from the link to the report, and says which file does each step.

## One audit

```mermaid
sequenceDiagram
    participant P as Person or AI agent
    participant D as The door (Cloudflare)
    participant K as The kitchen (a computer with Docker)
    participant M as Cortensor Portal
    P->>D: a GitHub link and the questions
    D-->>P: a place in line
    K->>D: is there work?
    D-->>K: the next project
    K->>K: clone, run the tools, start the project, test it from outside
    K->>D: the report, as soon as the tools finish
    P->>D: read the report
    K->>M: which lines tell the same problem? (gemma4)
    K->>M: write one line for each group (oss-20b)
    K->>D: the same report, with the repeated lines joined
```

1. **Intake** (`intake.py`). The link must be a GitHub project and nothing else. Git clones it with hooks off and with a size limit. Then we remove what could switch the tools off: links that point out of the project, ignore files, and tool settings that the project brought along.
2. **Secrets first** (`scanners.py`, `engine.py`). Gitleaks always runs first. Its list of secret values is used to cover them everywhere else: in the findings of the other tools, in the logs, and in what the model gets. If Gitleaks fails, the AI step is skipped.
3. **The tools** (`catalog.py`). Each question is a *pack*. Each tool is a *goal*, with its command and a small function that turns its own format into a `Finding`. Each thing a tool can look for is a *blade*, so a person can pick only some. Every tool runs in a throwaway container: read-only, no network, no privileges.
4. **Start it** (`launch.py`). From the names and the text of the files, code decides how to start the project. One container installs it, through a proxy that only reaches the package stores. A second container runs it with no network at all.
5. **Look from outside** (`docker/probe.py`, `launch.py`). Our probe, Feroxbuster and Wapiti join the network of that second container, where `127.0.0.1` is the only place there is.
6. **One list** (`notebook.py`). `pile()` puts the same rule in the same file on one line. Then the two agents join what different tools said about the same problem. Code checks every answer.
7. **Order** (`engine.py`). The severity that each tool gave decides the order. No model changes it.
8. **The report** (`report.py`, `web/app.js`). The same data becomes a page for a person and Markdown for an AI agent.

## The two agents

`notebook.py` holds both. They are built again for every question, so a model never carries anything from one project to the next.

| | The comparer | The hands |
|---|---|---|
| Model on Portal | `gemma4` | `oss-20b` |
| Gets | one new warning, and the list so far | the groups, and their warnings |
| Answers | one number, as text | one call to `submit_groups(groups, lines)` |
| Tools | none | one, `READ_ONLY` |
| If it does not answer | the report keeps its repeated lines, and the line tries again later, up to eight times | the same |

Code asks only the questions that can make sense: two warnings in the same file, or a page and the code behind it. A missing browser header is never compared with a line of code.

With only one model configured, the hands do both jobs, 25 lines at a time.

## The door and the kitchen

The public page has two halves, so that the part that is always on never touches a stranger's code.

- **The door** (`cloud/src/door.js`) is a Cloudflare Worker with a D1 database. It serves the page, keeps the line and the reports, and answers the address for AI agents. The limits are part of the `INSERT`, so two requests at the same time cannot pass them.
- **The kitchen** (`kitchen.py`) runs on a computer with Docker. Every few seconds it asks the door for the next project. It needs no open port. If it is off, projects wait.
- **Private projects** (`cloud/src/github.js`, `cloud/src/vault.js`). A person enters with the device flow of a GitHub App that can only read. The door keeps the token encrypted, and gives it to the kitchen only for the one project in its hands.

The same Python code also runs without the door: `check-web` is the page and the line on one computer, and `check-audit` is one audit in the terminal.

## Run your own door

1. Create a D1 database and put its id in `cloud/wrangler.jsonc`. Load `cloud/schema.sql`.
2. Set two secrets with `wrangler secret put`: `KITCHEN_KEY` (any long random text) and `VAULT_KEY` (32 random bytes in base64).
3. `wrangler deploy` inside `cloud/`.
4. On the computer with Docker: `DOOR_URL=https://your-door KITCHEN_KEY=... check-kitchen`.

`cloud/short` is a Cloudflare Pages project that only gives the door a shorter address.

## Add a tool

See [CONTRIBUTING.md](../CONTRIBUTING.md).
