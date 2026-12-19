.PHONY: demo test test-all canaries chaos chaos-smoke brief-smoke brief-offline accuracy-offline lint fmt

demo:            ## the application end to end, no keys: two services over A2A, a stand-in model that fails half its requests, the office killed with SIGKILL in the middle (about 30 s)
	uv run python -m examples.farmhand demo

test:            ## fast tests (no subprocess suites)
	uv run pytest -m "not slow and not live"

test-all:        ## everything that needs no keys
	uv run pytest -m "not live"

canaries:        ## do the upstream bugs still reproduce on the pinned OpenMinion?
	uv run pytest -m canary

chaos:           ## the benchmark: 1,000 jobs x 3 seeds x 4 arms over a replayed week, on a simulated clock (offline, about 85 min)
	uv run python -m outlast.chaos --jobs 1000 --seeds 1,2,3 --steps 3 --provider replay --clock-speed 300 --parallel 4

chaos-smoke:     ## the same, small: 40 jobs, one seed (offline, about a minute)
	uv run python -m outlast.chaos --jobs 40 --seeds 1 --hours 2 --settle-hours 2 --provider fixed:0.5 --parallel 4

brief-smoke:     ## a five-turn agent job three ways (plain script, restart loop, Outlast job), 3 briefs, 30% of requests failing (offline, under a minute)
	uv run python -m examples.long_brief --provider stub-portal --runs 3 --fail flat:0.3 --budget 12

brief-offline:   ## the same over 40 briefs against a replay of Cortensor's public Portal week (offline, about 40 min)
	uv run python -m examples.long_brief --provider stub-portal --runs 40 --fail replay

accuracy-offline: ## the reading-accuracy measurement against the stand-in reader: checks the harness, says nothing about a real model (offline, about 30 s)
	uv run python -m examples.farmhand accuracy --provider stub-portal

lint:
	uv run ruff check .

fmt:
	uv run ruff format .
