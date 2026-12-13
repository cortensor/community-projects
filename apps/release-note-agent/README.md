# Release note agent, built on the OpenMinion 0.1 SDK

A small agent that reads a git repository's recent commits and turns them into a
draft release note. It has two read-only tools for the facts and one write tool
for saving the note, and the write waits for a person to approve it.

Built for Cortensor Hackathon #5.

## What it does, in one sentence

It reads a repository's recent commits and writes a draft release note, and it
will not save the file until you approve the write.

## Who it is for

Anyone who ships often enough that release notes become a chore: a solo
developer tagging a small library, or a team that wants a first draft from the
commit log instead of a blank page. It is deliberately small, so it is also a
readable starting point for the OpenMinion SDK.

## What it uses from OpenMinion

- `@tool` decorated Python functions, with `min_scope="READ_ONLY"` for the two
  lookups and the default write classification plus `dangerous=True` for the save.
- The action policy and `approval_callback`: the save pauses, prints the exact
  path and body, and only runs when a person answers yes.
- A session id, so both turns share one conversation.
- `ProviderError` and `TurnTimeoutError` handling around the run.

## Install

Python 3.11 or newer.

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Configure a provider once. Two options:

```bash
# Hosted, what the demo used
export OPENROUTER_API_KEY=...
.venv/bin/openminion setup --provider openrouter --model meta/muse-ember-1.1:free --no-chat

# Local, the supported path for reproducing it offline
.venv/bin/openminion setup --provider ollama --model llama3.1 --no-chat
```

The key lives in an environment variable. It is never written to this
repository, the README or the demo video.

## Run

```bash
./run.sh /path/to/any/git/repo --out release-note.md
```

`run.sh` uses OpenRouter when `OPENROUTER_API_KEY` is set, and otherwise starts
a local Ollama server and uses that. Approve the write when it asks, or pass
`--yes` to approve automatically for a recording.

Example against this repository's own history:

```
[approval] save_release_note
  path: release-note.md
  body: - Added agent payments dashboard: paid API, indexer, dashboard, and testnet setup.
- Indexer verifies amount and payee from the chain and rejects mismatches; ...
  approve? [y/N]
```

Denying writes nothing and prints "Confirmation denied. The action was not run."

## Which model the demo ran on

The recorded demo ran on `meta/muse-ember-1.1:free` through OpenRouter's free
tier: no card, no credits, no paid tier. The local Ollama path is the supported
way to reproduce it, and it needs a machine with more memory than the 1.9 GB
sandbox this was developed in. See [findings/WHAT_WE_LEARNED.md](findings/WHAT_WE_LEARNED.md)
for the measurements.

## Demo video

`docs/demo/release-note-agent-demo.mp4`, 1 minute 41 seconds, silent. It shows
the entry layout and the command, then the approve path: the commits going in,
the draft coming out, the approval block with the path and body, and the file
written. Then the same command answered with n, which writes nothing.

Every frame is terminal output from a real run on 13 Dec 2026 against
`meta/muse-ember-1.1:free`. The frames are held long enough to read, so the
video runs slower than the run did; nothing else is staged, there is no
narration and no face.

## Layout

```
agents/release_note_agent.py   the agent, its three tools and the approval gate
run.sh                         one command: pick a provider, run the agent
requirements.txt               openminion 0.1.26
findings/BUILDING_BLOCKS_TESTED.md
findings/WHAT_WE_LEARNED.md
```

## Limits

- It reads commit subjects and changed files. It does not read diffs, so the
  note describes what changed at the level of commit messages.
- One provider call per tool step; no caching between runs.
- Tested on Linux only.
