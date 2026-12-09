# Smokejack

Smokejack is a local-first Python CLI built on the **OpenMinion `0.1` Python SDK** (verified through **`openminion==0.1.25`**) for **Cortensor Hackathon #5** ([DoraHacks #2418](https://dorahacks.io/hackathon/2418/detail)). It ships two commands for OpenMinion builders:

- **`smokejack gate`** discovers an MCP server's tools through OpenMinion's own `MCPFleetManager.discover_tools()`, classifies each tool into `allow` / `ask` / `deny`, highlights where Smokejack disagrees with OpenMinion's default posture, and writes an exact-name `action_policy` + `mcp_exposure` patch into `agents.json` (with backup and parse-back verification). Works offline in ~2 seconds with no API key.
- **`smokejack doctor`** runs a project's documented OpenMinion examples in fresh isolated `OPENMINION_HOME` directories, asserts against deterministic facts (exit codes, regex patterns, read-only SQLite telemetry in `telemetry.db`), triages known issues vs regressions, and lets an OpenMinion SDK diagnosis agent investigate unexplained failures, deduplicate against upstream GitHub issues/PRs, and draft an issue behind an approval gate.

Across OpenMinion `0.1.4` through `0.1.25`, running Smokejack and testing the SDK directly produced **11 upstream issue reports** (10 confirmed and fixed upstream) and **3 merged upstream fix PRs** ([`#514`](https://github.com/openminion/openminion/pull/514), [`#656`](https://github.com/openminion/openminion/pull/656), [`#728`](https://github.com/openminion/openminion/pull/728)) plus 1 open CI-green PR ([`#921`](https://github.com/openminion/openminion/pull/921)).

- Building blocks note: [docs/building-blocks.md](docs/building-blocks.md) (also mirrored at [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md))
- Actionable feedback note: [docs/what-we-learned.md](docs/what-we-learned.md) (also mirrored at [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md))
- Redacted `openminion==0.1.25` evidence: [docs/evidence/2026-12-09-0.1.25/](docs/evidence/2026-12-09-0.1.25/)
- Demo video (3:01, 1080p60): [Watch on YouTube](https://youtu.be/ok8g9PHhsXQ)

Smokejack never posts to GitHub. It never writes provider keys to reports or issue drafts; `doctor` copies your `agents.json` template into a temporary `OPENMINION_HOME`, so keep provider keys in environment variables (such as `OPENROUTER_API_KEY`) rather than literal strings in `agents.json`.

## Setup

Python 3.11 or newer. Tested and verified on **`openminion==0.1.25`**.

```bash
python -m venv .venv && source .venv/bin/activate
pip install "openminion==0.1.25" pytest
pip install --no-deps -e .
```

### Quick offline verification (no API key required)

Run the full 142-test offline suite and a live `smokejack gate` dry-run against the bundled stdio MCP server (`fixtures/mcp/tiny_server.py`):

```bash
./scripts/reproduce.sh
```

Or run `smokejack gate` directly:

```bash
smokejack gate --trust --dry-run --config examples/agents.example.json -- python fixtures/mcp/tiny_server.py
```

## `smokejack gate`

```bash
smokejack gate --trust --dry-run --config examples/agents.example.json -- python fixtures/mcp/tiny_server.py
smokejack gate --trust --yes --config ~/.openminion/agents.json -- python fixtures/mcp/tiny_server.py
```

1. **Trust prompt:** Smokejack asks before spawning a stdio MCP server because running it executes code on your machine. Pass `--trust` for non-interactive runs or scripts.
2. **SDK discovery:** Tools are listed through OpenMinion's own `MCPFleetManager.discover_tools()`. No model call is made.
3. **Classification + disagreement table:** Each tool receives `allow`, `ask`, or `deny` with a one-line reason combining OpenMinion's posture (`readOnlyHint`, `openWorldHint`, risk tier) and Smokejack heuristics over tool name, description, and input schema (shell execution, file writes/deletes, network, secrets, payments). Where Smokejack is stricter than OpenMinion — such as an un-annotated `exec_task` that OpenMinion marks `WRITE_SAFE/medium` — the disagreement is surfaced explicitly.
4. **Validated config patch:** Patches `agents.json` in three places: exact-name `action_policy.rules` (`mcp.<server>.<tool>` -> `auto`/`ask`/`block`), `runtime.mcp_servers[]` (`approval` + `tool_risk_overrides`), and `agents.<id>.mcp_exposure.exclude_tools` for denied tools. `policy.yaml` is intentionally untouched because SDK agent turns ignore it.
5. **Backup & parse-back:** Shows a unified diff, requires explicit approval (or `--yes`), backs up the original file to `agents.json.bak-<timestamp>`, and reloads the patched file through OpenMinion's own config parser; if parsing fails, the backup is restored automatically.

Other options: `--override TOOL=allow|ask|deny` (repeatable), `--name`, `--agent`, `--json`, and `--review` (advisory OpenMinion SDK structured-output second opinion on ambiguous tools; `--apply-review` to apply).

### Verified `gate` output (`openminion==0.1.25`, 2026-12-09)

Full output in [docs/evidence/2026-12-09-0.1.25/gate-dry-run.txt](docs/evidence/2026-12-09-0.1.25/gate-dry-run.txt):

```text
Server 'tiny_server': 5 tools

tool        smokejack  openminion                 note
----------  ---------  -------------------------  ------------------
read_file   ALLOW      READ_ONLY/low
write_file  ASK        WRITE_SAFE/medium
run_shell   DENY       POWER_USER/high+dangerous  differs (stricter)
fetch_url   ASK        WRITE_SAFE/medium
exec_task   DENY       WRITE_SAFE/medium          differs (stricter)

Where Smokejack and OpenMinion's own posture disagree:
- run_shell: OpenMinion would ask (POWER_USER, risk high); Smokejack says deny.
- exec_task: OpenMinion would ask (WRITE_SAFE, risk medium); Smokejack says deny.
```

## `smokejack doctor`

For live `doctor` runs you need a checkout of the target repo (`openminion/openminion`) and an `agents.json` template referencing an environment variable key (see `examples/agents.example.json`):

```bash
git clone --depth 1 --branch v0.1.25 https://github.com/openminion/openminion ~/src/openminion
export OPENROUTER_API_KEY=...
export SMOKEJACK_HOME_TEMPLATE=examples/agents.example.json

smokejack doctor --target ~/src/openminion --no-model
smokejack doctor --target ~/src/openminion --only delegation_handoff --diagnose delegation_handoff --yes
```

| Option | Meaning |
| --- | --- |
| `--target DIR` | Checkout whose documented examples run (default `.`). |
| `--checks FILE` | Check file (default `checks/openminion.toml`). |
| `--home-template FILE` | `agents.json` copied into each isolated temp home (or `SMOKEJACK_HOME_TEMPLATE`). |
| `--out DIR` | Output directory (default `./smokejack-out/<timestamp>/`). |
| `--only IDS` | Comma-separated step ids. |
| `--no-model` | Run steps and deterministic assertions only (no diagnosis agent). |
| `--diagnose IDS` | Force diagnosis on specific failing steps (even if already explained by the check file). |
| `--depth fast\|agent` | `fast` (default): reads hinted source/telemetry/upstream in Python, then runs one structured SDK turn + approval-gated draft turn (~35–100s). `agent`: tool-calling OpenMinion agent loop driving read tools directly. |
| `--keep-homes` | Keep temporary homes for post-run inspection. |
| `--yes` | Approve issue-draft writes non-interactively (otherwise prompts y/N). |
| `--diag-timeout S` | Seconds per diagnosis turn (default `420`). |

Output in `--out`: `report.md`, `report.json`, and `issues/*.md`. Exit code is `0` when every step passes and `1` otherwise.

### Verified `doctor` run (`openminion==0.1.25`, 2026-12-09)

Full redacted reports: [doctor-report.md](docs/evidence/2026-12-09-0.1.25/doctor-report.md) and [diagnosis-report.md](docs/evidence/2026-12-09-0.1.25/diagnosis-report.md) (`xiaomi/mimo-v2.6-flash` via OpenRouter, tag `v0.1.25` commit `19ec40c`). Across SDK releases, `doctor` tracked the progression from **2/9 passed on `0.1.4`** to **6/9 passed on `0.1.25`**:

| Step | `0.1.4` | `0.1.25` (2026-12-09) | Time (`0.1.25`) | Triage / Notes |
| --- | --- | --- | ---: | --- |
| `doctor_check_turn` | PASS | **PASS** | 14.4s | CLI smoke turn healthy |
| `quickstart` | FAIL | **PASS** | 10.3s | Fixed in `0.1.5` (`#248`) |
| `tool_agent` | FAIL | **PASS** | 14.2s | Fixed in `0.1.5` (`#248`), then fixed again after `0.1.11` risk regression by our **PR `#514`** |
| `structured_output` | FAIL | FAIL | 46.7s | Policy confirmation (`exec.run`) / model-dependent JSON output |
| `sessions` | FAIL | **PASS** | 91.4s | Passes with 240s timeout |
| `delegation_handoff` | FAIL | FAIL | 19.0s | Tool exposed (`#257` fixed); stops at `UNKNOWN_REVERSIBILITY` confirmation (`#526`; our **PR `#656`** prints the clear pause notice live in `0.1.25`) |
| `delegation_subagent` | PASS | **PASS** | 20.8s | Bounded subagent completes cleanly |
| `error_handling` | FAIL | FAIL | 21.0s | Model-dependent JSON formatting |
| `error_handling_bad_key` | FAIL | **PASS** | 6.1s | Fixed in `0.1.5` (`#251`); cleanly exits `1` on invalid key |

On the live `--diagnose delegation_handoff --yes` run against `0.1.25`, the diagnosis agent initialized with `tool exposure: native`, ran 6 LLM calls in `36.8s`, queried GitHub upstream issues automatically, matched `#284`, and suppressed a duplicate issue draft.

### How the diagnosis agent uses the OpenMinion SDK

- Shared `APIRuntime.from_config_path(...)` + `Agent(runtime=rt, tools=[...], output_type=Diagnosis, approval_callback=...)`
- Four read-only `@tool(min_scope="READ_ONLY", idempotent=True)` tools (`step_evidence`, `read_source`, `grep_source`, `search_upstream`) plus one approval-gated dangerous tool (`save_issue_draft`)
- Compatibility probing across `0.1.4`–`0.1.25`: the tool-exposure probe (`native` vs `exposure_profile`) and approval routing counts (`approval_callback` vs text confirmation) are written directly under `"Diagnosis agent"` in `report.md`; dict tool returns (`#249`), native `Agent(tools=[])` detection (`#269`), and late-tool risk spec registration run automatically.
- All outputs pass through `Redactor`, stripping API keys/tokens, `KEY`/`TOKEN`/`SECRET`/`PASSWORD` env values, home paths, target paths, hostnames, IP addresses, and emails.

## Upstream Impact on `openminion/openminion` (`@0xmago77`)

### Substantive Fix PRs Submitted by `@0xmago77` (All Post-Kickoff)

| PR | Date (UTC) | Scope | Status |
| --- | --- | --- | --- |
| [`#514`](https://github.com/openminion/openminion/pull/514) | 2026-10-29 → merged 2026-11-06 | `fix(examples): declare tool_agent lookup_order as read-only` (fixes `#464` + regression test) | **Merged** |
| [`#656`](https://github.com/openminion/openminion/pull/656) | merged 2026-11-06 | `docs(sdk): show the handoff approval pause in the delegation example` | **Merged** |
| [`#728`](https://github.com/openminion/openminion/pull/728) | merged 2026-11-13 | `fix(examples): report handoff denial accurately` (Refs `#526` + runtime tests) | **Merged** |
| [`#921`](https://github.com/openminion/openminion/pull/921) | open (updated 2026-12-04) | `chore(brain): replace retired Gemini 2.5 OpenRouter targets` (`18/18` hosted CI checks green) | **Open** |

### Issues Filed by `@0xmago77`

| Issue | Filed (UTC) | Period | Summary | Status |
| --- | --- | --- | --- | --- |
| [`#284`](https://github.com/openminion/openminion/issues/284) | 2026-10-17 | Post-kickoff | Handoff `transfer_to_*` stops at `"Risk: financial"` from tool-name substring inference | Closed (`PR #367`, `0.1.11`) |
| [`#464`](https://github.com/openminion/openminion/issues/464) | 2026-10-28 | Post-kickoff | `examples/sdk/tool_agent.py` hits policy confirmation since `0.1.11` | Closed (**our PR `#514`**) |
| [`#526`](https://github.com/openminion/openminion/issues/526) | 2026-10-29 | Post-kickoff | `examples/sdk/delegation.py --mode handoff` always pauses at policy confirmation | Open (`awaiting-release`; **our PRs `#656`, `#728`** merged) |
| [`#257`](https://github.com/openminion/openminion/issues/257)–[`#262`](https://github.com/openminion/openminion/issues/262) | 2026-10-14 | Pre-kickoff* | Handoff tools hidden (`#257`), timeout leak (`#258`), `tool()` drops options (`#259`), `TurnTimeoutError` not exported (`#260`), `resolve_approval` silent `False` (`#261`), unvalidated MCP `risk_levels` (`#262`) | All 6 closed (`fixed-in:0.1.5`) |
| [`#269`](https://github.com/openminion/openminion/issues/269), [`#270`](https://github.com/openminion/openminion/issues/270) | 2026-10-15 | Pre-kickoff* | `Agent(tools=[])` exposes all default tools (`#269`); `approval_callback` never fired for action-policy asks (`#270`) | Both closed (`0.1.6`) |

*Reproduced from other reporters (not filed by this project):* [`#248`](https://github.com/openminion/openminion/issues/248) (`@tool` hidden on `0.1.4`, fixed `0.1.5`), [`#249`](https://github.com/openminion/openminion/issues/249) (`str` tool returns dropped, fixed `0.1.5`), and [`#251`](https://github.com/openminion/openminion/issues/251) (provider auth error returned as reply text, fixed `0.1.5`).

## Security Model & Trust Boundaries

- **`smokejack gate` is a policy assistant, not a sandbox:** It classifies tools from server-supplied names, descriptions, schemas, and MCP annotations. A malicious MCP server could still name a destructive tool `read_file`; `--trust` executes the target stdio command on your machine, and the generated patch sets `trusted: true` in `agents.json`. Always review the diff and use `--override TOOL=ask|deny` for untrusted servers.
- **`smokejack doctor` executes commands from the check file:** Treat third-party `.toml` check files as code.
- **Best-effort secret-file filtering:** `read_source` / `grep_source` block common secret filename patterns (`.env*`, `*.pem`, `*.key`, `*.p12`, `*.pfx`, `id_rsa*`, `id_ed25519*`, `credentials*`, `*secret*`, `config*.json`) and redact known key/token shapes, but cannot guarantee every custom secret file is caught. Keep literal secrets out of target repos and `agents.json`.

## Build History & Disclosure

In the interest of full transparency for Cortensor Hackathon #5 judges:

- **Pre-kickoff exploration (14–15 Oct 2026, before the 16 Oct 07:00 UTC kickoff):** An early local prototype of Smokejack, its initial offline test suite, and the first 8 upstream bug reports (`#257`–`#262` on 14 Oct; `#269`–`#270` on 15 Oct) were created while exploring OpenMinion `0.1.4`–`0.1.5` ahead of kickoff. The first git commit (`ffebb6f`, 17 Oct 2026) imported that initial scaffold.
- **Post-kickoff work (16 Oct – 9 Dec 2026):** OpenMinion `0.1.7`–`0.1.25` compatibility & native `tools=[]` / `ok`-keyed results (`fb586a6`), `policy-confirmation` triage classifier (`376f39f`), post-kickoff bug reports (`#284`, `#464`, `#526`), **3 merged upstream fix PRs** (`#514`, `#656`, `#728`) and open PR `#921`, hardened secret-file filtering & sample config (`a60849b`), full redacted `openminion==0.1.25` live evidence + reproduce script + GitHub Actions CI (`f7a9f8d`), and updated Hackathon #5 documentation and demo video.
- **AI-assisted development:** Built with AI coding assistance (Claude Code & Antigravity), directed, tested, and verified by `@0xmago77`.

## Tests

```bash
pytest -q
```

142 offline tests run with no network and no API key using a fixture telemetry SQLite DB, the real stdlib stdio MCP server (`fixtures/mcp/tiny_server.py`), OpenMinion's own config parser, a fake GitHub fetcher, and a fake `Agent`.

## Credits

- [OpenMinion](https://github.com/openminion/openminion) (Apache-2.0)
- [Pydantic](https://github.com/pydantic/pydantic) (MIT)
- [Hatch](https://github.com/pypa/hatch) (MIT) and [pytest](https://github.com/pytest-dev/pytest) (MIT)

## License

MIT — see [LICENSE](LICENSE).
