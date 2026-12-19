# Outlast M4 (long_brief, lean profiles, findings report, live runs) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A real five-turn OpenMinion agent job that runs both as a plain script and as an Outlast job against the same provider, with every model request counted on the wire, so "does waiting and checkpointing help on Cortensor" gets a measured answer for each provider.

**Architecture:** A counting relay on 127.0.0.1 sits between OpenMinion and the model provider (the stub, Groq, or Cortensor Portal) and records one line per request: which run it belongs to, what kind of request it is, the status, the time it took. It stores no text and no key. `examples/long_brief` defines the five turns once and runs them two ways: `one_shot` (five turns in a row; the first failure ends it) and `durable` (an Outlast workflow in a local job store with a worker). A runner does both for each of 20 topics, appends one result line per brief, and builds its report from the result lines, the relay's log and the job store's events. `outlast report` prints the job-store part for any store.

**Tech Stack:** Python 3.12, uv, `openminion==0.1.27`, SQLite, httpx (declared as a dependency from this plan on: the code imports it directly), pytest, ruff.

**Spec:** [docs/superpowers/specs/2026-12-18-outlast-design.md](../specs/2026-12-18-outlast-design.md), sections 7, 12 (first bullet), 13 (row M4), 14 and 15. Earlier plan: [2026-12-18-outlast-core.md](2026-12-18-outlast-core.md).

## Global Constraints

- Everything in the M0–M3 plan's Global Constraints holds, with one change the owner made on 2026-12-18: commits are pushed to the owner's private repository as work proceeds. Nothing is posted to anyone else's repository or to DoraHacks without the owner's go-ahead.
- Keys are read from the environment only (`CORTENSOR_API_KEY`, `GROQ_API_KEY`, loaded from a gitignored `.env`). A key never appears in a file the code writes, in an event, in a log line or on a command line.
- Each provider profile lives in its own `OPENMINION_HOME` under the run's folder (upstream #1209: provider setup overwrites the global `providers.openai`). `~/.openminion` is never touched.
- The relay binds 127.0.0.1, and stores per request only: arrival time, run label, request kind, HTTP status or error class, seconds, byte counts. No bodies, no headers.
- Offline results are labelled "offline, stub model"; live results "live, <provider>, <date>". No table mixes the two. A provider that could not be run is listed as "not run" with the reason; nothing is simulated in its place.
- Tests that need a key or the network are marked `live` and never run by default.
- Budgets stay attempt counts: no wall-clock deadline on a job.

## Review Focus

What the spec implies but does not spell out, most likely first. Each has a test in the task named.

1. **A key ends up on disk** (in the relay log, a result line, the report, an event, or somewhere inside the OpenMinion home): after a run, no file under the run folder contains the key. Task 5.
2. **The run is interrupted** (Ctrl-C, closed laptop, killed process): running the same command again continues; no topic is run twice in a mode, and the durable job that was in flight goes on from its last finished turn. Task 5.
3. **The provider rate-limits** (429 on a free key): counted apart from 5xx in the report, and the durable job waits and finishes instead of using up its budget in seconds. Task 5.
4. **A reply that is 200 but useless** (empty body, prose around the JSON, a schema the model never follows; finding B7): the one-shot run ends with the cause named; the durable run retries, switches to the fallback reader from the third validation failure, and the report counts fallbacks. Task 3.
5. **A turn that hangs**: `Agent.run(timeout_seconds=…)` ends it; the relay records a request with no response; the durable job tries again. Task 3.
6. **A streamed reply**: the relay passes bytes on as they arrive, so a client's read timeout sees the same gaps it would see without the relay. Task 1.

## File Structure

```text
examples/__init__.py
examples/long_brief/
  __init__.py
  topics.py       20 fixed topics
  brief.py        prompts, output types, the five turns, the one-shot runner, the Outlast workflow
  profiles.py     provider profiles and their isolated OpenMinion homes, lean switches
  competent.py    a stub-model script that plays a model answering all five turns properly
  run.py          the measurement: both modes per topic, results.jsonl, report
  __main__.py     command line
  README.md
outlast/testing/relay.py     counting relay
outlast/report.py            summary of a job store's events
outlast/__main__.py          `python -m outlast report <store.db>`
tests/integration/test_relay.py
tests/unit/test_report_store.py
tests/examples/__init__.py  test_brief.py  test_profiles.py  test_run.py
tests/live/test_live_providers.py   (marker `live`)
docs/runbooks/live-long-brief.md
docs/results/long-brief-offline.md  (and long-brief-groq.md, long-brief-portal.md once run)
```

---

### Task 1: Counting relay

**Files:** Create `outlast/testing/relay.py`, `tests/integration/test_relay.py`. Modify `pyproject.toml` (add `httpx>=0.27` to `dependencies`; run `uv lock`).

**Interfaces — Consumes:** `outlast.testing.stub_model.StubModel`, `request_kind`.

**Interfaces — Produces:**

```python
@dataclass(frozen=True)
class Seen:
    at: float            # time.time() when the request arrived
    label: str           # relay.label at arrival
    kind: str            # request_kind(body) for a chat request, else "other"
    status: int | None   # upstream HTTP status; None when no response came
    error: str | None    # exception class name when no response came, else None
    seconds: float       # until the last byte was passed on, or until it failed
    bytes_in: int
    bytes_out: int

class Relay:             # context manager; a thread; 127.0.0.1 only
    def __init__(self, upstream: str, *, log_path: Path | None = None, port: int = 0, timeout: float = 900.0)
    url: str             # "http://127.0.0.1:<port><path of upstream>": the same path on both sides
    label: str           # set by the caller; copied into each Seen
    seen: list[Seen]     # also appended to log_path, one JSON object per line
```

Request headers are passed on except `Host` and hop-by-hop headers; the response's status, content type and body are passed back, the body as it arrives. When the upstream gives no response the client gets `502` with `{"error": {"type": "relay", "message": "<error class>"}}`.

- [ ] **Step 1: tests, in `tests/integration/test_relay.py`**
  - `test_a_request_and_its_reply_pass_through_unchanged`: stub scripted to reply `{"word": "hi"}`; POST through the relay returns the same status and JSON as a direct POST; one `Seen` with `status == 200`, `kind == "entry"`, `label == "t1"` (set before the call), `seconds > 0`.
  - `test_an_upstream_error_status_is_passed_back_and_recorded`: stub replies 502 → client gets 502; `seen[-1].status == 502 and seen[-1].error is None`.
  - `test_no_upstream_is_a_502_from_the_relay_and_recorded_as_no_response`: upstream is a closed port → client gets 502 whose JSON has `error.type == "relay"`; `seen[-1].status is None and seen[-1].error == "ConnectError"`.
  - `test_a_streamed_reply_is_passed_on_as_it_arrives`: a tiny upstream in the test writes `b"one"`, waits 0.5 s, writes `b"two"`; the client, reading the stream, has `b"one"` less than 0.3 s after sending.
  - `test_nothing_secret_is_kept`: send `Authorization: Bearer sk-test-SECRET123` and a body containing `PRIVATE-TEXT-456`; neither string is in the log file's bytes nor in `repr(relay.seen)`.
  - `test_a_real_agent_turn_works_through_the_relay`: an isolated home made with `make_home(root, base_url=relay.url)`; `Agent(...).run("say hi")` succeeds; `[s.kind for s in relay.seen] == [request_kind(r) for r in stub.requests]`.
- [ ] **Step 2:** `uv run pytest tests/integration/test_relay.py -q`. Expected: fails, `No module named 'outlast.testing.relay'`.
- [ ] **Step 3:** implement `Relay` with `http.server.ThreadingHTTPServer` and one shared `httpx.Client`; forward with `client.stream(...)` and write the reply with chunked transfer encoding (`protocol_version = "HTTP/1.1"`).
- [ ] **Step 4:** the same command. Expected: 6 passed. `uv run ruff check .` clean.
- [ ] **Step 5:** commit `feat(testing): counting relay between OpenMinion and a model provider`.

### Task 2: Provider profiles

**Files:** Create `examples/__init__.py`, `examples/long_brief/__init__.py`, `examples/long_brief/profiles.py`, `tests/examples/__init__.py`, `tests/examples/test_profiles.py`.

**Interfaces — Consumes:** `Relay`, `StubModel`, `outlast.testing.om_home._cli`.

**Interfaces — Produces:**

```python
class MissingKey(Exception): ...          # str(exc) names the environment variable

@dataclass(frozen=True)
class Profile:
    name: str             # "stub" | "groq" | "portal" | "portal-gemma4"
    preset: str           # value for `openminion setup --provider`
    model: str
    upstream: str | None  # the provider's base URL; None for the stub (given at run time)
    key_env: str | None   # where the key is read from; None for the stub
    turn_timeout: float   # seconds, for Agent.run(timeout_seconds=…)
    label: str            # "offline, stub model" | "live, Groq" | "live, Cortensor Portal"

PROFILES: dict[str, Profile]
LEAN: dict                # the settings merged into agents.json when lean; grows in Task 6

def build_home(profile: Profile, root: Path, *, base_url: str, lean: bool = True) -> dict[str, str]
    # `openminion setup --provider <preset> --model <model> --no-chat` in an isolated home
    # under root (no provider request is made), then the default connection's base URL is
    # set to base_url (the relay) and LEAN is merged in when lean.
    # Returns the environment to run under. Raises MissingKey when key_env is unset.
```

Values:

| name | preset | model | upstream | key_env | turn_timeout |
|---|---|---|---|---|---|
| `stub` | `custom-openai-compatible` | `stub-1` | (run time) | none | 60 |
| `groq` | `groq` | `openai/gpt-oss-20b` | `https://api.groq.com/openai/v1` | `GROQ_API_KEY` | 180 |
| `portal` | `cortensor-portal` | `oss-20b` | `https://api.cortensor.app/v1` | `CORTENSOR_API_KEY` | 900 |
| `portal-gemma4` | `cortensor-portal` | `gemma4` | `https://api.cortensor.app/v1` | `CORTENSOR_API_KEY` | 900 |

What was found by building homes with each preset and reading `agents.json` (2026-12-18, no network):

- The base URL lives in `agents.<default_agent>.model_connections.<id>.provider_config_overrides.base_url` and again in `providers.<block>.base_url`, where `<block>` is the agent's `provider` (`groq` for the Groq preset; `openai` for the Portal preset, which is how upstream #1209 comes about). `build_home` sets both.
- Each preset brings its own request timeout: 120 s for Groq, 480 s for the Portal. They are kept: the profile measures the SDK as it ships.
- The key is not written by setup (`api_key` is empty; `api_key_env` names the variable).

What was measured at the stub with the `custom-openai-compatible` preset, and is pinned here for every preset:

- `Agent.run(timeout_seconds=…)` is what ends a slow turn (`TurnTimeoutError`). `runtime.brain_turn_timeout_seconds` does not: set to 1, a turn of three 3-second requests still finished. So the spec's plan to raise `brain_turn_timeout_seconds` and `chat_turn_timeout_seconds` for the Portal is replaced by `turn_timeout`: 900 s leaves room for a 480 s request and one more.
- A request that reaches the provider's request timeout is sent again by OpenMinion: with the timeout at 2 s and a stub answering after 4 s, one turn put 9 requests on the wire in 23 s before raising `ProviderError`.

- [ ] **Step 1: tests, in `tests/examples/test_profiles.py`** (each wires the profile to the stub through a relay, with a made-up key in the environment)
  - `test_each_profile_builds_an_isolated_home_that_talks_through_the_relay[stub|groq|portal|portal-gemma4]`: `build_home` returns an env whose `OPENMINION_HOME` is under `root`; one `Agent(...).run("say hi")` under that env succeeds; every request arrived at the relay (`len(relay.seen) == len(stub.requests) >= 1`) and carries the profile's model (`stub.requests[0]["model"] == profile.model`).
  - `test_the_users_own_openminion_home_is_untouched`: `~/.openminion` has the same mtime (or is still absent) after `build_home` and a turn.
  - `test_a_missing_key_is_named_and_nothing_is_set_up`: `GROQ_API_KEY` unset → `MissingKey` whose text contains `GROQ_API_KEY`; `root` is empty.
  - `test_the_key_is_not_written_into_the_home`: after `build_home` and one turn with `GROQ_API_KEY=sk-test-SECRET123`, no file under `root` contains `SECRET123`.
  - `test_each_preset_keeps_its_own_request_timeout` (marker `canary`): the default connection's `timeout_seconds` is 120 for `groq` and 480 for `portal`. If this fails OpenMinion changed a preset: look at `turn_timeout` again.
  - `test_the_timeout_given_to_run_is_what_ends_a_slow_turn` (marker `canary`): home with `runtime.brain_turn_timeout_seconds = 1`, stub delay 2 s: `Agent.run(timeout_seconds=30)` succeeds; with `timeout_seconds=1` it raises `TurnTimeoutError`.
  - `test_requests_on_the_wire_when_every_request_times_out[stub|groq|portal]` (marker `canary`): request timeout set to 1 s in the built home, stub delay 2 s, `Agent.run(timeout_seconds=120)` raises `ProviderError`; `len(relay.seen)` is asserted per preset with the number seen on the first run (9 for `custom-openai-compatible` in the probe). The numbers go into the results page.
- [ ] **Step 2:** run them. Expected: fail, no module `examples.long_brief.profiles`.
- [ ] **Step 3:** implement. No OpenMinion attribute whose name starts with `_`.
- [ ] **Step 4:** run them. Expected: 12 passed.
- [ ] **Step 5:** commit `feat(long_brief): provider profiles in isolated OpenMinion homes`.

### Task 3: The five turns, as a script and as an Outlast workflow

**Files:** Create `examples/long_brief/topics.py`, `examples/long_brief/brief.py`, `examples/long_brief/competent.py`, `tests/examples/test_brief.py`.

**Interfaces — Consumes:** `outlast.workflow.workflow/step/Registry`, `ctx.agent_turn(agent_factory, message, fallback_factory=…, timeout_seconds=…, session_id=…)`, `ctx.effect`, `outlast.errors`.

**Interfaces — Produces:**

```python
# topics.py
TOPICS: tuple[str, ...]            # 20 short briefing topics, fixed

# brief.py
METHOD = "long_brief"
STEPS = ("plan", "section_1", "section_2", "section_3", "check")
class Plan(BaseModel):  title: str; sections: list[str]        # exactly three headings
class Check(BaseModel): verdict: Literal["pass", "revise"]; notes: str
BRIEFS_SQL: str                    # CREATE TABLE IF NOT EXISTS briefs (job_key TEXT PRIMARY KEY, title, body, verdict, saved_at)

def message_for(step: str, topic: str, done: dict) -> str
def agent_for(step: str, *, session_id: str, fallback: bool = False) -> Callable[[], Agent]
def run_one_shot(topic: str, *, key: str, timeout: float) -> dict
    # {"ok": bool, "turns_done": int, "error_type": str | None, "seconds": float, "brief": dict | None}
def register(registry: Registry, *, timeout: float) -> None
    # workflow METHOD: the five STEPS (kind="model", one agent turn each), then `save`
    # (one local effect: the brief's row in `briefs`)

# competent.py
def competent(fail_rate: float = 0.0, seed: int = 0, *, through_respond: bool = False) -> Script
    # a stub script that answers each of the five turns properly (valid Plan and Check
    # JSON, text for sections) and OpenMinion's own requests validly; each request fails
    # with HTTP 502 with probability fail_rate, decided by seed and the request's number.
    # through_respond: answer through OpenMinion's respond(answer, freshness) call
    # instead of plain text (the reply shape that costs the fewest requests, finding B6)
```

Both forms call the same `agent_for` and `message_for`, so the only difference between them is what surrounds the turns. Each attempt of a turn uses a session id of its own (`<key>-<step>-<n>`): a turn that is tried again starts clean, and the message carries what the turn needs from earlier ones. `plan` and `check` are typed (`output_type`); because OpenMinion does not send the schema to the model (finding B7) their instructions spell the JSON out, and their fallback agent is untyped and read with `extract_json`. The one-shot form has no retries of its own: a provider error, a timeout or a reply that fails validation ends it, and `error_type` says which.

- [ ] **Step 1: tests, in `tests/examples/test_brief.py`** (stub + isolated home from the shared fixtures)
  - `test_one_shot_writes_a_brief_in_five_turns`: `competent()`; `run_one_shot(TOPICS[0], key="b1", timeout=60)` → `ok`, `turns_done == 5`, `brief["title"]`, three section texts, `verdict == "pass"`; exactly five `entry` requests reached the stub.
  - `test_one_shot_ends_at_the_first_failed_turn`: script fails every request of the third turn → `ok is False`, `turns_done == 2`, `error_type == "ProviderError"`.
  - `test_the_workflow_finishes_and_saves_the_brief_once`: in-process `JobStore` + `Worker` (the `bench` pattern of `tests/unit/test_worker.py`); job reaches `DONE`; one row in `briefs`; five `agent_turn` events with `ok`.
  - `test_the_workflow_picks_up_after_failed_turns_without_repeating_finished_ones`: script fails the first two tries of `section_2` → job `DONE`; `entry` requests carrying the `plan` prompt: exactly 1; `steps.attempts` for `section_2` is 3.
  - `test_a_reply_wrapped_in_prose_is_read_by_the_fallback_from_the_third_failure`: the `plan` reply is always `Here is the plan: {...json...} Hope it helps` → one-shot: `ok is False`, `error_type == "AgentOutputValidationError"`; workflow: `DONE`, and the `plan` step's last `agent_turn` event has `used_fallback`. If OpenMinion already reads JSON out of prose, the stub instead answers the typed agent with wrong field names and the fallback agent correctly (it tells them apart by the instructions in the request), and the ledger says so.
  - `test_a_turn_that_hangs_is_ended_and_tried_again`: first `section_1` request delayed past the timeout (`timeout=2`, delay 5) → one-shot: `error_type == "TurnTimeoutError"`; workflow: `DONE` with `section_1` attempts 2.
  - `test_an_empty_reply_is_a_failed_turn_not_a_crash`: one `200` with an empty body, then normal → workflow `DONE`; the worker thread is alive.
- [ ] **Step 2:** run them. Expected: fail, no module `examples.long_brief.brief`.
- [ ] **Step 3:** implement the three modules. Prompts are short and say exactly what to return.
- [ ] **Step 4:** run them. Expected: 7 passed. If an expected `error_type` differs from the class OpenMinion really raises, the test takes the real name and the ledger records it.
- [ ] **Step 5:** commit `feat(long_brief): five agent turns, as a script and as a durable job`.

### Task 4: `outlast report`

**Files:** Create `outlast/report.py`, `outlast/__main__.py`, `tests/unit/test_report_store.py`.

**Interfaces — Produces:**

```python
def summarize(store_path: Path) -> dict     # opens the file read-only; safe while a worker has it open
def summarize_outbox(outbox_path: Path) -> dict   # the sender's side: what happened over A2A
def render(summary: dict, outbox: dict | None = None) -> str     # Markdown
# python -m outlast report <store.db> [--outbox <outbox.db>] [--json]
#     exit 0; exit 2 with a message if a file is not what it should be
```

`summarize` returns: `jobs` (state → count); `steps` (name → `runs`, `attempts_total`, `attempts_max`, `failed` by error type); `turns` (`attempted`, `ok`, `success_rate`, `fallback_used`, `errors` by type, `seconds` as p50/p95/max by nearest rank); `seconds_to_done` (p50/p95/max over finished jobs, from the `accepted` event to the `done` event, on the store's clock); `turns_not_repeated` (for every failed attempt of a step: the number of that job's turns that had already succeeded; summed: what starting again from the top would have run once more); `dead` (error type → count). `summarize_outbox` returns: `rows` (state → count); `resubmitted` (rows whose submit needed more than one key, that is, an answer to the first never came); `polls_total`; `rows_with_failures`; `seconds_to_settle` (p50/p95/max, created to last update, settled rows only); `unreachable_now` (whether the worker is currently marked unreachable).

- [ ] **Step 1: tests, in `tests/unit/test_report_store.py`**, on a store filled by the real in-process worker with a three-step flow whose second step fails twice with `Transient` and whose steps record `agent_turn` events through `ctx.event`:
  - `test_summary_counts_jobs_steps_attempts_and_failures`: `jobs == {"DONE": 1}`; step 2 `attempts_total == 3`, `failed == {"Transient": 2}`.
  - `test_turn_success_rate_and_spread`: 5 `agent_turn` events (3 ok with seconds 1, 2, 9; 2 failed `ProviderError`) → `attempted == 5`, `ok == 3`, `success_rate == 0.6`, `seconds == {"n": 3, "p50": 2, "p95": 9, "max": 9}`, `errors == {"ProviderError": 2}`.
  - `test_turns_not_repeated_counts_what_a_restart_from_the_top_would_redo`: step 2 failed twice after step 1's turn had succeeded → `turns_not_repeated == 2`.
  - `test_render_shows_the_numbers`, `test_the_command_prints_and_a_wrong_file_is_refused` (exit 2, message on stderr), `test_summarize_does_not_write_to_the_store` (the file's bytes are unchanged).
  - `test_outbox_summary_counts_rows_resubmits_and_polls`: an outbox with three rows driven by the real deliverer against a scripted client (one `DONE` at the first submit, one `DONE` after a lost first answer, one `CONFLICT`) → `rows == {"DONE": 2, "CONFLICT": 1}`, `resubmitted == 1`, `polls_total` equals the client's count of status calls.
- [ ] **Step 2:** run. Expected: fail, no module `outlast.report`.
- [ ] **Step 3:** implement. `summarize` reads only the `jobs`, `steps` and `events` tables.
- [ ] **Step 4:** run. Expected: 7 passed.
- [ ] **Step 5:** commit `feat: outlast report, a summary of a job store's events and of an outbox`.

### Task 5: The measurement

**Files:** Create `examples/long_brief/run.py`, `examples/long_brief/__main__.py`, `tests/examples/test_run.py`. Modify `Makefile` (targets below).

**Interfaces — Consumes:** Tasks 1–4.

**Interfaces — Produces:**

```python
def run(profile: Profile, *, runs: int, out: Path, upstream: str | None = None, lean: bool = True,
        stub_fail_rate: float = 0.0, seed: int = 1, clock_speed: float = 1.0, budget: int = 60) -> dict
def build_report(out: Path) -> dict
def render(report: dict) -> str
# python -m examples.long_brief --provider stub|groq|portal|portal-gemma4 --runs 20 [--out DIR]
#     [--stub-fail-rate R --seed N --clock-speed S]  (stub only)   [--no-lean]  [--preflight]
# exit 0; exit 2 when the key is missing (the message names the variable) or the model is not offered
```

Run folder: `home/` (the OpenMinion home), `relay.jsonl`, `results.jsonl`, `jobs.db`, `report.json`, `report.md`. For topic *i* (key `brief-<i>`), in this order: the one-shot run, then the durable job (submitted through `JobService.submit`, worker pool 1, waited for until `DONE`, `DEAD` or `REJECTED`). Before each, `relay.label` is set to `<mode>:<key>`. After each, one line is appended to `results.jsonl`: `key, mode, ok, seconds, turns_done, error_type, state, attempts`. A (key, mode) already in `results.jsonl` is not run again; the durable job's own key makes a rerun pick up the stored job.

`build_report` gives, per mode: briefs, completed, completion rate, seconds to finish (p50, p95; only when `clock_speed == 1`), model requests (from the relay, by label), requests per completed brief, share of requests that failed (status 429 / other 4xx / 5xx / no response, each on its own), request seconds (p50, p95), requests by kind, turns attempted and succeeded; for the durable mode also `outlast.report.summarize(jobs.db)`. The header carries `profile.label`, the model, the date, OpenMinion's version, lean on or off, and a line saying the requests passed through a local relay.

`--preflight` asks the provider for its model list through the relay and exits 2 if `profile.model` is not in it.

- [ ] **Step 1: tests, in `tests/examples/test_run.py`** (marker `slow`)
  - `test_both_modes_finish_every_brief_when_nothing_fails`: stub, 3 runs → 3 of 3 in each mode; the two modes made the same number of requests; 3 rows in `briefs`; `report.md` starts with a line containing `offline, stub model`.
  - `test_with_a_failing_provider_the_durable_mode_finishes_what_one_shot_does_not`: stub, 6 runs, `stub_fail_rate=0.5`, `seed=1`, `clock_speed=600` → durable 6 of 6; one-shot fewer than 6; `turns_not_repeated > 0`. The exact one-shot count for this seed is pinned once seen and the ledger notes it.
  - `test_rate_limits_are_counted_apart_and_waited_out`: script answers the first 4 requests with 429 → the durable brief is `DONE`; the report's failed requests show `429: 4` and `5xx: 0`.
  - `test_an_interrupted_run_continues_where_it_stopped`: the command in a subprocess with 3 runs and a stub that holds `brief-2`'s `section_2`; `SIGKILL` then; run the same command again → `results.jsonl` has 6 lines, each (key, mode) once; for `brief-2`, `plan` and `section_1` have one `step_done` event each.
  - `test_no_file_of_a_run_holds_the_key`: profile `groq` wired to the stub, `GROQ_API_KEY=sk-test-SECRET123`, 1 run → no file under `out` contains `SECRET123` (every file read as bytes).
  - `test_a_missing_key_stops_the_command_before_anything_is_sent`: `--provider groq` with the variable unset → exit 2, stderr names `GROQ_API_KEY`, the stub saw no request.
  - `test_preflight_refuses_a_model_the_provider_does_not_offer`: stub lists `["other"]` → exit 2, message names the model.
- [ ] **Step 2:** run. Expected: fail, no module `examples.long_brief.run`.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run. Expected: 7 passed.
- [ ] **Step 5:** `Makefile`: `brief-offline` (`uv run python -m examples.long_brief --provider stub --runs 20 --stub-fail-rate 0.54 --seed 1 --clock-speed 600`; 0.54 is the share of Portal requests that failed in the week to 2026-12-17) and `brief-control` (the same with `--stub-fail-rate 0`). Commit `feat(long_brief): the measurement, resumable, with its report`.

### Task 6: Lean profile, measured

**Files:** Modify `examples/long_brief/profiles.py` (`LEAN`), `tests/examples/test_profiles.py`. Create `docs/results/long-brief-offline.md`.

- [ ] **Step 1:** look for the switches. Known to work: `brain.auto_fact_extraction.enabled = false` (one request fewer for a message of 8 characters or more). To find out, by reading the installed package's config schema and by counting at the stub: whether the freshness classifier request and the repair request that follows a classifier reply which fails its schema can be switched off or only avoided (the classifier is skipped when the model answers through the `respond` call); whether memory capture has a switch of its own.
- [ ] **Step 2: test** `test_requests_per_turn_default_against_lean`, parametrised over two stub models (one that answers through `respond`, one that answers in plain text): the requests one `section` turn and one `plan` turn cost under `lean=False` and under `lean=True`, asserted as a table of exact numbers taken from the first run, with `lean < default` in every row where a switch exists. Run it first with `LEAN` as it is (it must fail to show the numbers), then put in the switches found.
- [ ] **Step 3:** run `make brief-control` and `make brief-offline`; write `docs/results/long-brief-offline.md` from the two `report.md` files plus the requests-per-turn table, labelled "offline, stub model". What could not be switched off is said there in one sentence each.
- [ ] **Step 4:** `uv run pytest -m "slow or not slow"`. Expected: all pass. Commit `feat(long_brief): lean profile measured at the stub; offline results`.

### Task 7: Runbook and live tests

**Files:** Create `docs/runbooks/live-long-brief.md`, `tests/live/__init__.py`, `tests/live/test_live_providers.py`, `examples/long_brief/README.md`.

- [ ] **Step 1: tests** (marker `live`; each skips with the reason when its key is unset): `test_one_turn_on_<provider>_reaches_the_provider_through_the_relay` for `groq`, `portal`, `portal-gemma4`: after one `Agent.run`, `relay.seen` holds at least one request, and the turn either succeeded or failed with a provider error (both are valid outcomes; the test records which).
- [ ] **Step 2:** the runbook: where each key comes from, the `.env` lines, the commands (`--preflight`, then `--runs 20` per provider), how long to expect, how to continue an interrupted run, what gets written where, and that no key is written anywhere. The README says what the example shows and how to run it offline.
- [ ] **Step 3:** `uv run pytest -m live -q` with no keys set. Expected: 3 skipped. Commit `docs(long_brief): runbook for the live runs; live smoke tests`.

### Task 8: Live runs (needs the owner's keys)

Blocked until `GROQ_API_KEY` and `CORTENSOR_API_KEY` are in a local `.env`. Without them this task is left open and the results page says "not run: no key" for each provider.

- [ ] **Step 1:** `--preflight` for each profile. If a model id is not offered, take the id the provider lists for the same model, change `PROFILES`, and record a ruling.
- [ ] **Step 2:** `uv run python -m examples.long_brief --provider groq --runs 20`, then `portal`, then `portal-gemma4` if the key has access to it.
- [ ] **Step 3:** write `docs/results/long-brief-groq.md` and `docs/results/long-brief-portal.md` from the reports, each labelled live with its date, and one paragraph on what the numbers say: turn success rate, requests per turn, and whether 60 attempts per model step is the right default for what was measured (a change is a ruling).
- [ ] **Step 4:** commit `docs(results): long_brief on Groq and Cortensor Portal, live`.
