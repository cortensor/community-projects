# Status

- **State:** active, v0.1.0 (Cortensor Hackathon #5 submission)
- **SDK:** `openminion==0.1.26` (Python 3.11+, tested on 3.13.15, Windows 11)
- **Offline checks:** `uv run pytest -v` → 7 passed; `uv run ruff check src tests` → All checks passed
- **Live run:** `uv run cortensor-guard --repo . --endpoint http://127.0.0.1:11434/api/tags --timeout 240 --save-report` → exit 0, schema-valid `PreflightVerdict` (`READY`), report written to `.cortensor-guard/preflight-report.md`
- **Known limitations:** small local models (3B) sometimes omit one of the three checks from the final JSON or write a free-form report; see "What We Learned" in `README.md`.
