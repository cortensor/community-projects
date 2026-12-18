# SDK Workflow

1. `pip install -r requirements.txt` (openminion==0.1.25)
2. `openminion setup --no-chat` — pick a real provider
   (cortensor-portal / ollama / gemini / groq / …).
   Discover providers: `openminion setup --list-providers --json`.
3. `openminion doctor --check-turn`
4. `python app.py [repo_path]` — Agent with two READ_ONLY tools,
   `forced_tools=["audit_submission", "deadline_status"]`,
   explicit `session_id`, `timeout_seconds=120`, context-manager cleanup,
   `ProviderError`/`TurnTimeoutError` handled at the boundary.
5. Tests without a model: `python -m pytest test_app.py -q`.
   Deterministic audit only: `SHIPCHECK_TOOLS_ONLY=1 python app.py <path>`
   (labeled tools-only; not a model-backed run).
