# Building Blocks Tested
- **Python SDK facade** (`Agent`, `@tool`, `forced_tools`, `session_id`): works as documented on 0.1.25 / Python 3.12.
- **Echo provider** (`config init --provider echo`): config+storage wiring verified in ~20s cold start. Rough edge: with echo, `forced_tools` does not actually invoke the tool — output is just the echoed prompt, which can mislead a first-time builder into thinking tool routing is broken. A warning line would help.
- **Provider presets** (`setup --list-providers`): Groq/OpenRouter/Cerebras/Cortensor Portal presets present with env-var credential names. Rough edge: no preset for OpenAI-compatible custom base URL in the list output (flag exists: `--base-url`), hard to discover.
- **Install**: `pip install openminion==0.1.25` took ~100s in a fresh venv (large dep tree); no progress hint in docs.
- **Errors**: `ProviderError.code/message` surface is clean; `doctor --check-turn` is the right pre-flight.
