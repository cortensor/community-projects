.PHONY: setup doctor demo test live repros repro-portal clean

# Install the pinned OpenMinion and this starter into .venv, then write the project config.
setup:
	uv sync --extra dev
	uv run starter init

# First-run checks with fixes. No model is called.
doctor:
	uv run starter doctor

# The example agent on a real OpenMinion error (local profile).
demo:
	uv run starter explain "ValueError: Session 'cli-run' belongs to target 'api-user', not 'cli-user'"

# Offline tests: no model, no network.
test:
	uv run pytest

# Live tests against your local Ollama model.
live:
	uv run pytest -m live

# Re-check every upstream finding. Each script exits 0 when the problem still reproduces.
# repro_1 sends one GET and one empty POST to the public Cortensor router.
repros:
	@for f in repros/repro_*.py; do \
		case $$f in *portal*) echo "skipped         $$f (calls Portal: make repro-portal)"; continue;; esac; \
		if uv run python $$f > /dev/null 2>&1; then echo "reproduced      $$f"; else echo "NOT reproduced  $$f"; fi; \
	done

# Needs CORTENSOR_API_KEY in .env (free at portal.cortensor.network); sends 3 Portal requests.
repro-portal:
	uv run --env-file .env python repros/repro_10_portal_structured_502.py 3

clean:
	rm -rf .starter reports/drafts
