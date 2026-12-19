.PHONY: run test benchmark fixtures

export PYTHONPATH := .

run:
	python3 -m uvicorn dryundo.server:app --host 0.0.0.0 --port $${PORT:-8000}

test:
	python3 -m pytest

benchmark:
	python3 scripts/benchmark.py

fixtures:
	python3 scripts/build_fixtures.py
