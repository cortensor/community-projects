PY ?= python

.PHONY: install test demo demo-offline doctor clean

install:
	$(PY) -m pip install -e ".[dev]"

test:
	$(PY) -m pytest -q

# Real model-backed demo on pinned openminion issues (needs provider key env).
demo:
	$(PY) -m reprominion demo

# Offline, no-provider sanity path: deterministic unit tests only.
test-offline:
	$(PY) -m pytest -q -m "not integration"

doctor:
	openminion doctor --check-turn --json

clean:
	rm -rf out out-test .pytest_cache
