# ShipCheck — will your hackathon submission survive judging?

Built for **Cortensor Hackathon #5** with the OpenMinion 0.1 Python SDK
(`openminion==0.1.25`).

Most hackathon entries do not lose on code quality. They lose on a missing
demo link, a README with no run instructions, a leaked API key in a public
repo, or a deadline nobody counted down. ShipCheck is a small agent that
audits exactly those things before you submit and returns a **GO / NO-GO
verdict with a score out of 100** plus the single most important fix.

## Run

```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
openminion setup --no-chat        # pick a real provider (Portal/Ollama/…)
openminion doctor --check-turn
python app.py                     # audit this repo
python app.py ./sample-broken-repo  # audit the intentionally broken sample
python -m pytest test_app.py -q   # tool logic tests, no model needed
```

Deterministic audit without a model (CI / quick check — not a model run):

```bash
SHIPCHECK_TOOLS_ONLY=1 python app.py ./sample-broken-repo
```

### No Portal key? Tiny local model path (what we demoed)

```bash
pip install llama-cpp-python   # CPU wheel
# Qwen2.5-0.5B-Instruct Q4_K_M GGUF (~0.5 GB) from Hugging Face,
# served behind a minimal Ollama-compatible shim on 127.0.0.1:11434
openminion config init --provider ollama   # model qwen2.5:0.5b
no_proxy=127.0.0.1,localhost python app.py .
```

Honest limit: with a 0.5B judge the turn ends "closure judgment
unavailable" after the forced tools execute; the deterministic verdict
above is the reproducible output. A Portal/bigger model closes cleanly.

## How it works

- The model must call two read-only tools (`forced_tools`):
  `audit_submission(repo_path)` and `deadline_status()`.
- Every check, score, secret pattern, and date calculation runs in plain
  Python, so the verdict is reproducible and unit-testable. The model only
  narrates the result and picks the top fix — it cannot invent a score.
- Checks: README exists / explains the project / has run instructions /
  links a demo, tests present, no leaked secrets (API keys, tokens,
  private keys, seed phrases, hardcoded credentials), `.gitignore`,
  dependency manifest. A leaked secret forces NO-GO regardless of score.

## Demo

1–5 minute demo video: [`docs/demo/shipcheck-demo.mp4`](docs/demo/shipcheck-demo.mp4)
(110 seconds, voice-over + burned captions — audit of `sample-broken-repo`
returning NO-GO 15/100, then this repo returning GO 100/100, plus the real
model-backed run with provider + model labeled on screen.)

## Building Blocks Tested

- Tools: `@tool(min_scope="READ_ONLY", idempotent=True)` functions passed
  via `tools=[...]`, forced with `forced_tools=[...]`.
- Sessions: explicit `session_id="shipcheck-demo"`.
- Errors: `ProviderError` / `TurnTimeoutError` handled at the boundary.
- Timeout: per-run `timeout_seconds=120`.
- Cleanup: `Agent` used as a context manager.
- Provider discovery: `openminion setup --list-providers --json`
  (cortensor-portal / ollama / gemini / groq / …).

## What We Learned

- `forced_tools` is the right lever for an audit agent: the model cannot
  answer from memory or vibes, it must run the checks first.
- Keeping scoring in deterministic Python tools (model only narrates)
  makes the verdict reproducible and testable without a model — the same
  audit gives the same score in CI and in the demo.
- A secret leak should override the score: one leaked key in a public
  repo is an instant NO-GO even if everything else is perfect.
- The `echo` provider is useful wiring proof, but easy to mistake for a
  real run; the demo must label provider + model explicitly.
- Rough edge: on a small machine, a first local run is dominated by model
  provisioning (weights download / RAM), not SDK code. A documented
  tiny-model local path would help participants without Portal access.
