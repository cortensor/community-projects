# Release Notes – Smokejack

## v0.1.0 update – 2026-12-09 (OpenMinion `0.1.25` & Hackathon #5 submission)

- Verified full compatibility with `openminion==0.1.25` (`142/142` offline pytest tests, offline `smokejack gate` dry-run, live 9-step `smokejack doctor` `6/9` pass, and live SDK diagnosis run).
- Committed redacted `0.1.25` live evidence (`docs/evidence/2026-12-09-0.1.25/`), `./scripts/reproduce.sh`, `examples/agents.example.json`, and GitHub Actions CI (`Python 3.11/3.12`).
- Hardened secret-file exclusion patterns in `read_source` / `grep_source` with unit test coverage.
- Documented all 11 upstream issues (`#257`–`#262`, `#269`–`#270`, `#284`, `#464`, `#526`), 3 merged upstream PRs (`#514`, `#656`, `#728`), open PR `#921`, Security Model, and Build History & Disclosure.

## v0.1.0 – 2026-10-17 to 2026-10-28

- Initial repository import (`ffebb6f`, 17 Oct): `smokejack doctor`, `smokejack gate`, `smokejack compare`, telemetry assertions, MCP stdio fixture, and offline test suite.
- `0.1.7` compatibility (`fb586a6`, 18 Oct): native `Agent(tools=[])` detection (`#269`) and `ok`-keyed tool results.
- Policy-confirmation triage (`376f39f`, 28 Oct): distinguish `UNKNOWN_REVERSIBILITY` policy prompts from hidden-tool regressions (`#248`), enabling clean diagnosis of `#464` and `#526`.
