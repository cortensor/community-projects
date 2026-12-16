# Installation

## Requirements

- Python 3.11 or newer.
- `pipx`, `uv`, or `pip`.

## Install the released SDK

Create an environment and install the release this project was built against:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install "openminion==0.1.25"
```

For a reproducible project, put the same version in `requirements.txt`:

```text
openminion==0.1.25
```

## Verify the expected API

```bash
python -c "from openminion import Agent, ProviderError, TurnTimeoutError, tool; from openminion.api import RuntimeTurnHandle, TurnResponse; print('SDK 0.1.25 ready')"
```

If a documented public import is missing, check `openminion version` and
confirm the active environment is running 0.1.25. If `Agent` rejects
`session_id`, `thread_id`, `config_path`, or a decorated function, reinstall
`openminion==0.1.25` in the active virtual environment.

## Install from source

Use a source install only when contributing to OpenMinion or testing
unreleased changes:

```bash
git clone https://github.com/OpenMinion/openminion.git
cd openminion
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```
