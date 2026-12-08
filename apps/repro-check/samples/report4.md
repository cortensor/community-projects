# `setup --provider ... --no-chat` writes `./.openminion/agents.json`; getting-started.md says `~/.openminion/agents.json`

OpenMinion 0.1.25, Windows 11, Python 3.14.3, installed with pip in a venv. `OPENMINION_HOME` is not set and `~/.openminion` does not exist.

## Steps

Self-contained script, no provider request and no real key: https://github.com/run58669-maker/repro-check/blob/main/repro/setup_config_path.py

1. Create an empty directory and `cd` into it.
2. Run `openminion setup --provider gemini --model stub-model --no-chat` with any value in `GEMINI_API_KEY`. No `--config`, no `--home-root`.
3. Look for `agents.json` in the current directory and in the home directory.

## Expected

The file at `~/.openminion/agents.json`. docs/getting-started.md (last updated 2026-11-21) says about setup: "On the default root it writes `~/.openminion/agents.json`; `--home-root` or `--config` changes that canonical path."

## Actual

The file is written under the current directory, and nothing is written under the home directory:

```
exit code: 0
OPENMINION_HOME set: no; --config given: no; --home-root given: no
Configuration saved at <cwd>\.openminion\agents.json (provider: Gemini)
<cwd>/.openminion/agents.json exists: True
~/.openminion/agents.json existed before: False | exists after: False
```

## Notes

The same document says that `openminion mcp ...` commands and the Python SDK use `./.openminion/agents.json` as a project-scoped default. If the non-interactive `setup --provider` form is meant to be project-scoped too, the sentence quoted above needs that exception. If it is not, the command writes to the wrong place. I have not checked which one is intended.
