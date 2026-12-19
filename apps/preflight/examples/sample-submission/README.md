# Digest Minion

Digest Minion reads a short list of links from a text file and asks an OpenMinion agent to write a five-bullet digest.

## Install

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run

```bash
python main.py samples/links.txt
```

## OpenMinion SDK workflow

The single `Agent` turn receives the `read_links` tool. The model calls the tool, then writes the digest as plain text.
OpenMinion keeps the session id `digest-minion` so a second run can continue the same session.
