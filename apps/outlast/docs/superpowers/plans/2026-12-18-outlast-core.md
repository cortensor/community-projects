# Outlast Core (M0–M3) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the Outlast library (durable jobs over OpenMinion A2A) and its offline failure-injection benchmark, proven by tests on stock `openminion==0.1.27`.

**Architecture:** The worker keeps a durable job store (SQLite) and runs workflows step by step with checkpoints; the sender keeps a durable outbox and a deliverer that submits, polls and reconciles. OpenMinion A2A carries messages between them: direct calls for submit, status and cancel; A2A jobs only for an optional live view. A benchmark runs two stock-A2A baselines and Outlast under the same seeded faults and classifies every job with an independent oracle.

**Tech Stack:** Python 3.12, uv, `openminion==0.1.27`, SQLite (stdlib `sqlite3`), httpx, pytest, pytest-timeout, Hypothesis, ruff.

**Spec:** [docs/superpowers/specs/2026-12-18-outlast-design.md](../specs/2026-12-18-outlast-design.md). This plan covers milestones M0–M3 (spec sections 5, 6, 9, 11 and the M0–M3 rows of section 13). Later plans cover M4, M5–M8 and M9.

## Global Constraints

- Python 3.12; `openminion==0.1.27` pinned exactly; `uv.lock` committed with the code.
- Stock SDK only: no fork, no monkeypatching, no OpenMinion attribute whose name starts with `_`.
- Every import of `openminion.modules.a2a` lives in `outlast/a2a_adapter.py`. Exempt: `tests/canaries/` and `outlast/chaos/baseline.py`, which exist to exercise stock A2A (my call). A test enforces this.
- Job store and outbox: SQLite, WAL, `synchronous=FULL`.
- The `events` table never stores message text, tokens or keys: only kinds, names, counts, timings, ids and error class names.
- A2A server binds `127.0.0.1` by default and always requires a token.
- Defaults: model steps 60 attempts; code steps 5; backoff 5 s doubling to a 300 s cap with full jitter; worker pool 2; watch at most 120 s; status polls 5 s → 300 s, and 600 s for parked or dead jobs; unreachable alert after 7,200 s.
- Budgets are attempt counts. No wall-clock job deadline anywhere.
- One worker process per store, enforced by an exclusive OS lock (`fcntl.flock`; macOS and Linux).
- Secrets: `.env` is gitignored; `.env.example` holds names only.
- No claim in docs without a test or logged run behind it; simulated and live results are labelled.
- Nothing is pushed or posted to GitHub or DoraHacks without the owner's go-ahead. Commits are local and held until the owner says yes; until then each task ends at "tests pass".
- Tests never sleep for real minutes: all waits go through `outlast.clock.Clock`, sped up with `OUTLAST_CLOCK_SPEED`.

## Review Focus

Failure modes the spec implies but does not spell out, most likely first. Each has a test in the task named.

1. **Non-ASCII input** (Pidgin text, `₦`, emoji): the sender and the worker must compute the same `input_sha256`, or every such message becomes a false `CONFLICT`. Task 6 and Task 12.
2. **Unknown workflow method on the worker** (the field service is deployed before the office is updated): the job is stored, goes `DEAD` with a clear reason, and runs after the workflow is registered and the job requeued. It is never dropped. Task 8.
3. **Step output that is not JSON** (a pydantic model, a `datetime`, a `set`): pydantic models are dumped automatically; anything else fails the step with an error naming the step; the worker thread survives. Task 7.
4. **`SIGTERM` mid-step** (`docker stop`, a redeploy, Ctrl-C): the process stops claiming, exits within the grace period, and the job finishes after restart. Task 10.
5. **Wall clock jumps backwards** (NTP correction, wake from sleep): a job whose due time lies further ahead than any backoff could put it is run, not left waiting. Task 8.
6. **Input the transport will never accept** (oversize): refused at `outbox.submit` with a clear error instead of retrying forever. Task 13.

## File Structure

```text
pyproject.toml  uv.lock  Makefile  .gitignore  .env.example
outlast/
  __init__.py        public names
  clock.py           Clock (scalable time)
  backoff.py         Backoff (full jitter)
  errors.py          Reject, Transient, error types, classify()
  hashing.py         canonical_json, input_sha256
  store.py           JobStore: schema, accept, transitions, approvals, events
  workflow.py        workflow, step, Registry, Context
  agent_turn.py      run one OpenMinion turn, record it, classify its error
  worker.py          Worker: lock, recovery, claim loop, step execution
  service.py         JobService: submit/status/cancel/watch handlers (no A2A imports)
  a2a_adapter.py     A2AWorkerEndpoint, A2AClient (the only A2A importer)
  outbox.py          Outbox (sender side)
  deliverer.py       Deliverer loop, Client protocol
  testing/
    stub_model.py    scriptable OpenAI-compatible server
    om_home.py       isolated OPENMINION_HOME
    crash.py         crash points for kill tests
    procs.py         spawn/kill/suspend helpers for subprocess tests
  chaos/
    workload.py      the benchmark job and its ledger
    oracle.py        ground truth and classification
    flaky_provider.py  failure/latency proxy, fixed rate or replay
    partition.py     TCP proxy that drops or stalls
    faults.py        killer, suspender, bystander, schedule from a seed
    baseline.py      stock-A2A sender and worker (arms 1 and 2)
    outlast_arm.py   Outlast sender and worker processes
    runner.py        runs arms on one schedule, writes report
    __main__.py      CLI
tests/
  conftest.py
  canaries/  unit/  integration/  chaos/
docs/upstream/U1…U6.md   UPSTREAM.md
```

---

## M0: skeleton, stub, canaries, upstream drafts

### Task 1: Project skeleton and pins

**Files:** Create `pyproject.toml`, `Makefile`, `.gitignore`, `.env.example`, `outlast/__init__.py`, `tests/conftest.py`, `tests/unit/test_pins.py`.

**Interfaces — Produces:** package `outlast` with `__version__ = "0.1.0"`; pytest markers `slow`, `canary`, `live`; `make test` (fast), `make test-all`, `make lint`.

- [ ] Write `tests/unit/test_pins.py`: `importlib.metadata.version("openminion") == "0.1.27"`; `sys.version_info[:2] == (3, 12)`; `outlast.__version__ == "0.1.0"`.
- [ ] `pyproject.toml`: `requires-python = "==3.12.*"`; dependency `openminion==0.1.27`; dev group `pytest`, `pytest-timeout`, `hypothesis`, `ruff`; pytest `timeout = 120`, markers registered, `live` deselected by default.
- [ ] `.gitignore`: `.env`, `.venv/`, `runs/`, `*.db`, `*.db-wal`, `*.db-shm`, `*.lock` (not `uv.lock`), `__pycache__/`, `.pytest_cache/`, `.hypothesis/`.
- [ ] `.env.example`: `CORTENSOR_API_KEY=`, `GROQ_API_KEY=`, `OUTLAST_A2A_TOKEN=`, `OFFICE_URL=`, `STAFF_BOT_TOKEN=`, `OWNER_BOT_TOKEN=`, `OWNER_CHAT_ID=`, `STAFF_CHAT_IDS=` (names only).
- [ ] `uv sync`; run `uv run pytest tests/unit/test_pins.py -v`. Expected: 3 passed.

### Task 2: Stub model server and isolated OpenMinion home

**Files:** Create `outlast/testing/stub_model.py`, `outlast/testing/om_home.py`, `tests/integration/test_stub_agent.py`.

**Interfaces — Produces:**

```python
class StubModel:                      # context manager; runs in a thread
    def __init__(self, port: int = 0, script: Callable[[dict], StubReply] | None = None)
    url: str                          # "http://127.0.0.1:<port>/v1"
    requests: list[dict]              # every request body received, in order
    def reset(self) -> None
@dataclass
class StubReply:
    status: int = 200                 # 200, 429, 500, 502 …
    content: str | None = None        # assistant text
    tool_arguments: dict | None = None  # reply through the forced tool call
    delay: float = 0.0                # seconds, real time
def python -m outlast.testing.stub_model --port N   # standalone, prints "port <n>"

def make_home(root: Path, *, base_url: str, model: str = "stub-1") -> dict[str, str]
    # runs `openminion setup --provider custom-openai-compatible …` in root;
    # returns env vars to apply (OPENMINION_HOME, OPENAI_COMPATIBLE_API_KEY)
```

The default script answers any request so that a typed `Agent.run` succeeds: when the request forces a tool (`tool_choice`), reply with that tool call and arguments that satisfy the tool's JSON schema (minimal value per type); otherwise reply with text `"ok"`.

- [ ] Test `test_trivial_typed_turn_offline`: with `make_home` + `StubModel`, `Agent(instructions=…, output_type=Echo).run("hi")` returns an `Echo`; no request left 127.0.0.1.
- [ ] Test `test_requests_per_trivial_turn_is_four` (marker `canary`): `len(stub.requests) == 4` for one trivial typed turn (finding B6). Record the purposes seen.
- [ ] Test `test_scripted_failure_raises_provider_error`: script returns 502 for every request → `Agent.run` raises `ProviderError`.
- [ ] Test `test_user_global_config_untouched`: `~/.openminion` mtime is unchanged by `make_home` and a turn.
- [ ] Implement; run `uv run pytest tests/integration/test_stub_agent.py -v`. Expected: 4 passed.

### Task 3: Upstream canaries B1–B5

**Files:** Create `tests/canaries/a2a_probe_server.py` (from `research/a2a-job-repro/office.py`, port passed in, prints `port <n>`), `tests/canaries/test_a2a_jobs.py`, `outlast/testing/procs.py`.

**Interfaces — Produces:** `procs.spawn(args, env=None) -> Proc` with `.port` (read from the child's first stdout line), `.kill()` (`SIGKILL`), `.suspend()`, `.resume()`, `.terminate()`, `.wait_exit(timeout)`; all children are killed at test teardown.

Each canary asserts the bug **still reproduces**, with a failure message naming the Outlast workaround that could be removed.

- [ ] `test_b1_failed_job_is_permanent_for_its_key`: handler raises once; after restart with a healthy handler, `job_start` with the same key returns the same task id, state `FAILED`, and the handler did not run again.
- [ ] `test_b2_killed_job_is_never_resumed`: `SIGKILL` mid-job, restart with stale limit 3 s → `FAILED` with code `STALE_JOB`; one `START`, no `COMMIT` in the effects log.
- [ ] `test_b3_queued_jobs_lost_on_kill`: 12 jobs, 8 workers, `SIGKILL`, restart → 12 `FAILED`; exactly 8 handlers started.
- [ ] `test_b4_job_key_reuse_ignores_arguments_and_sender`: same key with different params, then a different `from_agent` → same task id and the first result both times; a `call` with changed params raises `IDEMPOTENCY_CONFLICT`.
- [ ] `test_b5_second_runtime_fails_live_job`: healthy 8 s job, stale limit 3 s; `a2actl --config … agents list` exits 0 → job `FAILED STALE_JOB`; the handler later logs `COMMIT`; final `result_inline is None`.
- [ ] Run `uv run pytest tests/canaries -v -m canary`. Expected: 5 passed (plus the B6 canary from Task 2).

### Task 4: Upstream drafts

**Files:** Create `docs/upstream/U1-job-key-reuse.md` … `U6-read-only-status.md`, `docs/upstream/issue-777-evidence.md`, `UPSTREAM.md`.

Each draft: title, version (`0.1.27`, `dev` `fb0095b2`), a self-contained offline repro script under 40 lines, expected vs actual, impact, proposed fix, and the canary that tracks it. `UPSTREAM.md` is the index with a status column (all "drafted, not filed").

- [ ] Write the six drafts and the #777 evidence note from spec section 11 and the canaries.
- [ ] Run each draft's repro script once from a clean venv; paste the real output into the draft.
- [ ] Nothing is filed. Filing waits for the owner.

---

## M1: durable jobs in one process

### Task 5: Clock, backoff, errors, hashing

**Files:** Create `outlast/clock.py`, `outlast/backoff.py`, `outlast/errors.py`, `outlast/hashing.py`, `tests/unit/test_basics.py`.

**Interfaces — Produces:**

```python
class Clock:
    def __init__(self, speed: float | None = None)   # default float(env OUTLAST_CLOCK_SPEED or 1)
    def now(self) -> float        # EPOCH0 + (time.time() - EPOCH0) * speed, EPOCH0 = 1_700_000_000.0
    def sleep(self, seconds: float) -> None          # real sleep of seconds / speed
    def real(self, seconds: float) -> float          # seconds / speed, for Event.wait timeouts

@dataclass(frozen=True)
class Backoff:
    base: float = 5.0
    cap: float = 300.0
    def delay(self, failures: int, rng: random.Random) -> float
        # uniform(0, min(cap, base * 2 ** (failures - 1))), failures >= 1

class Reject(Exception):   reason: str          # step says: invalid input, final
class Transient(Exception)                      # step says: retry me
class OutlastError(Exception)
class InputConflict(OutlastError)               # same key, different input or sender
class InputTooLarge(OutlastError)
class WorkerAlreadyRunning(OutlastError)
class InvalidTransition(OutlastError)
class UnknownJob(OutlastError)
def classify(exc: BaseException) -> Literal["reject", "transient", "validation", "other"]

def canonical_json(value: Any) -> str
    # json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
def input_sha256(method: str, input: dict) -> str
    # sha256(canonical_json({"input": input, "method": method}).encode("utf-8")).hexdigest()
```

`classify`: `Reject` → reject. `Transient`, `ConnectionError`, `TimeoutError`, and any class named `ProviderError` or `TurnTimeoutError` in the MRO → transient. A class named `AgentOutputValidationError` in the MRO → validation. Else other. Matching by name keeps the core importable without OpenMinion; Task 9 pins it against the real classes. Treating stdlib connection and timeout errors as transient is my call.

- [ ] Tests: clock with speed 600 advances 600 s per real second and two `Clock(600)` objects agree within 1 s; `Backoff().delay` stays within `[0, min(300, 5·2^(n−1))]` for n = 1…12 and reaches the cap; `classify` table above; `input_sha256("m", {"t": "₦4,800 🐔 don die"})` is equal for two key orders and differs when the method differs; `canonical_json` rejects `NaN`.
- [ ] Implement; run `uv run pytest tests/unit/test_basics.py -v`.

### Task 6: Job store

**Files:** Create `outlast/store.py`, `tests/unit/test_store.py`.

**Interfaces — Consumes:** Task 5. **Produces:**

```python
STATES = ACCEPTED, RUNNING, RETRY_WAIT, WAITING_APPROVAL, DONE, REJECTED, CANCELLED, DEAD
FINAL = {DONE, REJECTED, CANCELLED}

class JobStore:
    def __init__(self, path: str | Path, *, clock: Clock | None = None)
    path: Path
    def close(self) -> None
    def connection(self) -> sqlite3.Connection         # this thread's connection (app tables share the file)
    def accept(self, job_key: str, sender: str, method: str, input: dict) -> Accepted
        # Accepted(created: bool, conflict: bool, job: Job). Same key + same hash + same sender → created False.
        # Same key, different hash or sender → conflict True, nothing changed.
    def get(self, job_key: str) -> Job | None
    def list_jobs(self, states: Iterable[str] | None = None, limit: int = 100) -> list[Job]
    def cancel(self, job_key: str) -> Job              # non-final → CANCELLED; final → unchanged
    def requeue(self, job_key: str) -> Job             # DEAD → ACCEPTED, resets attempts of unfinished steps
    def decide(self, approval_id: str, approved: bool, decided_by: str) -> Job
        # approved → job due now (stays WAITING_APPROVAL until a worker claims it); denied → REJECTED
    def pending_approvals(self) -> list[Approval]
    def steps(self, job_key: str) -> list[StepRow]
    def events(self, job_key: str | None = None, after_id: int = 0, limit: int = 1000) -> list[Event]
    def snapshot(self, job_key: str) -> dict | None    # wire form, see Task 11
    def wait_change(self, job_key: str, seen_updated_at: float, timeout_real: float) -> Job | None
        # blocks (same process) until the job row changes or the timeout passes
    # used by Worker only:
    def claim_due(self, owner: str, limit: int, lease_seconds: float, far_future: float) -> list[str]
    def void_foreign_leases(self, owner: str) -> list[str]
    def heartbeat(self, owner: str, lease_seconds: float) -> None
    def tx(self) -> ContextManager[sqlite3.Connection]  # BEGIN IMMEDIATE … COMMIT/ROLLBACK
```

Schema per spec 5.1, plus my additions: `steps.validation_failures`, `steps.other_failures`, `jobs.version` (bumped on every change; feeds `wait_change`), `PRAGMA user_version = 1`. `job_key`: non-empty `str`, at most 200 characters, no control characters, else `ValueError`. Transitions outside the table in spec 5.1 raise `InvalidTransition`. Every transition appends an `events` row (`kind`, `job_key`, `step`, `attempt`, `data_json` with scalars only).

`claim_due` takes jobs where state is `ACCEPTED` or `RETRY_WAIT` and `next_run_at <= now`, or `WAITING_APPROVAL` with `next_run_at` set and `<= now`; and (Review Focus 5) any of those whose `next_run_at > now + far_future`.

- [ ] Tests, one per row of the spec's transition table (allowed) and one per disallowed pair (e.g. `DONE → RUNNING`, `REJECTED → ACCEPTED`, `CANCELLED → ACCEPTED`).
- [ ] `test_accept_is_idempotent_and_detects_conflict`: same input twice → one row, `created` True then False; different input → `conflict`; different sender → `conflict`; stored input unchanged.
- [ ] `test_accept_non_ascii_hash_matches_sender_side` (Review Focus 1): `store.accept(...).job.input_sha256 == input_sha256(method, input)` for `{"text": "12 birds die for pen 3 ₦4,800 🐔"}`.
- [ ] `test_requeue_resets_only_unfinished_steps`; `test_cancel_from_each_non_final_state`; `test_decide_denied_rejects`, `test_decide_twice_is_noop`.
- [ ] `test_claim_due_far_future_is_claimed` (Review Focus 5).
- [ ] `test_pragmas`: `journal_mode == "wal"`, `synchronous == 2`.
- [ ] `test_events_have_no_input_text`: accept a job whose input holds `"MARKER-9f3"`; no `events` row contains it.
- [ ] Implement; run `uv run pytest tests/unit/test_store.py -v`.

### Task 7: Workflows, steps and the step context

**Files:** Create `outlast/workflow.py`, `tests/unit/test_workflow.py`.

**Interfaces — Consumes:** Tasks 5–6. **Produces:**

```python
def workflow(name: str, *, registry: Registry | None = None)   # class decorator
def step(fn=None, *, kind: Literal["code", "model"] = "code", max_attempts: int | None = None,
         on_exhausted: Literal["dead", "skip"] = "dead", backoff: Backoff | None = None)
    # max_attempts default: 60 for kind="model", 5 for kind="code"
class Registry:
    def get(self, name: str) -> WorkflowSpec | None      # WorkflowSpec(name, steps: list[StepSpec])
DEFAULT_REGISTRY: Registry

class Context:
    job_key: str; sender: str; method: str; input: dict
    step: str; attempt: int; validation_failures: int
    outputs: Mapping[str, Any]            # committed outputs of earlier steps, by step name
    def effect(self, effect_key: str, fn: Callable[[Any], Any], *, external: bool = False) -> Any
    def wait_for_approval(self, digest: str, prompt: dict) -> None
    def agent_turn(self, agent_factory, message, **kw) -> TurnResult      # Task 9
    def event(self, kind: str, **data) -> None
    def progress(self, fraction: float, note: str = "") -> None
```

Decisions:

- Steps are the functions decorated with `@step` in the class body, in definition order, called as `fn(ctx)`. The job's result is the last step's output.
- Step output is stored as JSON. A pydantic model is converted with `model_dump(mode="json")`; anything else that `canonical_json` refuses raises `TypeError("step '<name>' returned …")`, which counts as an "other" failure (Review Focus 3).
- `effect(key, fn)` (local): if a receipt exists, return it. Otherwise open the step's commit transaction now (`BEGIN IMMEDIATE`), call `fn(conn)`, store the receipt; the worker commits that same transaction together with the step's output. Call it last in a step: the write lock is held from here to the step's commit.
- `effect(key, fn, external=True)`: if a receipt exists, return it. Otherwise call `fn(effect_key)` and store the receipt at once in its own transaction (at-least-once).
- `wait_for_approval(digest, prompt)`: approved decision for this job and digest → return. Otherwise record a pending approval (id `"<job_key>#<digest>"`) and raise the internal park signal. A park does not use an attempt.
- `event` accepts numbers, booleans, `None`, and strings up to 120 characters; longer strings raise `ValueError`.

- [ ] Tests: registration order; default attempts 60 and 5; duplicate workflow name raises; `outputs` is read-only.
- [ ] `test_output_pydantic_is_dumped`, `test_output_datetime_fails_with_step_name` (Review Focus 3).
- [ ] `test_local_effect_runs_once_and_returns_receipt`, `test_local_effect_rolls_back_when_step_raises_after_it`, `test_external_effect_receipt_survives_step_failure`.
- [ ] `test_wait_for_approval_parks_then_returns_after_approve`.
- [ ] Implement with a minimal in-test step runner; run `uv run pytest tests/unit/test_workflow.py -v`.

### Task 8: Worker

**Files:** Create `outlast/worker.py`, `tests/unit/test_worker.py`.

**Interfaces — Consumes:** Tasks 5–7. **Produces:**

```python
class Worker:
    def __init__(self, store: JobStore, registry: Registry | None = None, *, pool_size: int = 2,
                 backoff: Backoff = Backoff(), poll_interval: float = 0.5, lease_seconds: float = 60.0,
                 grace_seconds: float = 30.0, seed: int | None = None)
    instance_id: str                 # fresh uuid4 hex per Worker object
    def start(self) -> None          # lock (else WorkerAlreadyRunning) → void foreign leases → threads
    def stop(self, grace_seconds: float | None = None) -> None
    def run_forever(self) -> None    # start, wait for SIGTERM/SIGINT, stop
    def wake(self) -> None
```

Step execution, in order: increment the step's `attempts` and mark it started (one transaction) → run `fn(ctx)` → commit output and advance the cursor with `WHERE state='RUNNING' AND lease_owner=?`; zero rows changed means the job was cancelled, so roll back and discard. On an exception apply spec 5.2:

| Class | Effect |
|---|---|
| park signal | give the attempt back; `WAITING_APPROVAL` |
| `reject` | `REJECTED` with the reason |
| `transient`, `validation` | attempts left → `RETRY_WAIT`, due `now + backoff.delay(failures)`; none left → exhaustion rule |
| `other` | `other_failures += 1`; at 5 → `DEAD`; else as transient |

Exhaustion rule `skip` commits `{"skipped": true}` and continues. A job whose method has no registered workflow goes `DEAD` with error `no workflow registered for method '<m>'` (Review Focus 2). On start, a job found `RUNNING` under another instance id has its in-flight attempt treated as a transient failure (`WorkerLost`) and is due at once.

- [ ] `test_runs_steps_in_order_and_stores_result`; `test_committed_step_not_rerun_after_restart` (count calls).
- [ ] `test_transient_retries_then_succeeds`; `test_exhausted_dead`; `test_exhausted_skip_continues_with_marker`.
- [ ] `test_five_other_failures_go_dead_even_with_attempts_left`; `test_reject_is_final`.
- [ ] `test_park_uses_no_attempt_and_resumes_on_approve`; `test_deny_rejects`.
- [ ] `test_cancel_during_step_discards_output_and_local_effect`.
- [ ] `test_unknown_method_dead_then_requeue_runs` (Review Focus 2).
- [ ] `test_second_worker_refused` (`WorkerAlreadyRunning`); `test_lock_released_on_stop`.
- [ ] `test_foreign_lease_requeued_on_start` (insert a `RUNNING` row with another owner).
- [ ] `test_pool_runs_two_jobs_at_once_not_three`.
- [ ] Implement; run `uv run pytest tests/unit/test_worker.py -v`.

### Task 9: Agent turns

**Files:** Create `outlast/agent_turn.py`, `tests/integration/test_agent_turn.py`.

**Interfaces — Consumes:** Tasks 2, 7. **Produces:**

```python
@dataclass
class TurnResult:
    output: Any; text: str; session_id: str | None; run_id: str | None; thread_id: str | None
    seconds: float; used_fallback: bool

Context.agent_turn(agent_factory: Callable[[], Agent], message: str, *,
                   fallback_factory: Callable[[], Agent] | None = None,
                   parse_fallback: Callable[[str], Any] | None = None,
                   timeout_seconds: float | None = None, session_id: str | None = None) -> TurnResult
```

The factory's agent is used as a context manager. From the third validation failure of the step (`ctx.validation_failures >= 2`), when a fallback is given, the fallback agent runs and `parse_fallback(text)` produces the output; a parse error raises `AgentOutputValidationError`-class failure again. Every turn writes one `events` row `agent_turn` with `ok`, `error_type`, `seconds`, `used_fallback` and the three ids, and stores the ids on the step row.

- [ ] `test_real_errors_classify` : `classify(ProviderError(...)) == "transient"`, `TurnTimeoutError` → transient, `AgentOutputValidationError` → validation, built from the real `openminion` classes.
- [ ] `test_turn_ok_records_ids_and_event` (stub).
- [ ] `test_provider_502_retries_then_done` (stub fails twice, then succeeds; job `DONE`, step attempts 3).
- [ ] `test_third_validation_failure_uses_fallback` (stub returns schema-violating output; fallback returns plain JSON).
- [ ] Implement; run `uv run pytest tests/integration/test_agent_turn.py -v`.

### Task 10: Crash, suspend and property tests

**Files:** Create `outlast/testing/crash.py`, `tests/integration/worker_proc.py` (a worker process with a test workflow that appends to a ledger table through `ctx.effect`), `tests/integration/test_crash.py`, `tests/unit/test_properties.py`.

**Interfaces — Produces:** `crash.point(name: str) -> None`: when env `OUTLAST_CRASH_AT == name` and the hit count reaches `OUTLAST_CRASH_HIT` (default 1), `os.kill(os.getpid(), SIGKILL)`. Points placed in the worker: `step.started`, `step.fn_returned`, `effect.applied`, `step.before_commit`, `step.committed`, `job.before_final`. `crash.POINTS` lists them.

- [ ] `test_kill_at_every_point_ends_with_one_ledger_row` (parametrised over `crash.POINTS`; marker `slow`): start, die at the point, restart without the hook → job `DONE`, exactly one ledger row, each committed step's function ran once after its commit.
- [ ] `test_sigstop_sigcont_resumes` (marker `slow`): suspend 3 s mid-step; after resume the job is `DONE` once.
- [ ] `test_sigterm_exits_within_grace_and_job_finishes_after_restart` (Review Focus 4).
- [ ] `test_backoff_due_while_stopped_runs_on_start`: a `RETRY_WAIT` job whose due time passed while the worker was down runs at once.
- [ ] Hypothesis `test_effect_at_most_once_and_exactly_once_after_faults_stop`: random lists of (submit key k with input i | fail step s of job k transiently | crash-restart the in-process worker at a random point | cancel | approve) → every key has at most one ledger row at all times; after faults stop and the worker drains, every non-cancelled, non-rejected key has exactly one; no job is in a state outside `STATES`.
- [ ] Run `uv run pytest tests/integration/test_crash.py tests/unit/test_properties.py -v`.

---

## M2: A2A binding

### Task 11: Wire protocol and worker-side service

**Files:** Create `outlast/service.py`, `tests/unit/test_service.py`.

**Interfaces — Consumes:** Tasks 6, 8. **Produces:**

```python
class JobService:
    def __init__(self, store: JobStore, worker: Worker | None = None)
    def submit(self, params: dict, from_agent: str) -> dict
    def status(self, params: dict, from_agent: str) -> dict
    def cancel(self, params: dict, from_agent: str) -> dict
    def watch(self, params: dict, from_agent: str, cancel_event: threading.Event, max_seconds: float = 120.0) -> dict
```

Requests: submit `{job_key, method, input, input_sha256}`; status, cancel, watch `{job_key, input_sha256}`. The sender is the envelope's `from_agent`.

Every reply is a dict and no method raises:

```text
{"state": <job state> | "UNKNOWN" | "CONFLICT" | "ERROR",
 "job_key", "input_sha256", "sender",          # as stored on the worker; absent for UNKNOWN
 "step", "cursor", "attempts", "result", "error", "updated_at",
 "retryable": bool, "error_type": str}          # ERROR only
```

- submit: recompute the hash from `method` and `input`; if it differs from the `input_sha256` sent → `ERROR`, not retryable (`hash_mismatch`). Otherwise `store.accept`; a conflict → `CONFLICT` carrying the stored hash and sender, with no result or error payload.
- status, cancel, watch for a key held by another sender or with another hash → `CONFLICT`, same rule. Unknown key → `UNKNOWN`.
- watch: return at once unless the job is `RUNNING`; while `RUNNING`, block on `store.wait_change` until it leaves `RUNNING`, `max_seconds` pass, `cancel_event` is set, or a newer watch for the same job starts.
- Any internal exception → `{"state": "ERROR", "retryable": true, "error_type": <class name>}`.

- [ ] Tests: submit new / same again / different input / different sender; hash mismatch; status unknown; status by another sender has no `result`; cancel; watch returns at once for `RETRY_WAIT`, returns when the job leaves `RUNNING`, returns at `max_seconds`, older watch returns when a newer one starts; store failure → `ERROR` reply, not an exception.
- [ ] Implement; run `uv run pytest tests/unit/test_service.py -v`.

### Task 12: A2A adapter

**Files:** Create `outlast/a2a_adapter.py`, `tests/integration/test_a2a_adapter.py`, `tests/unit/test_import_isolation.py`.

**Interfaces — Consumes:** Task 11. **Produces:**

```python
class Unreachable(Exception)       # no response received (connect error, timeout, dropped)

class A2AWorkerEndpoint:
    def __init__(self, service: JobService, *, agent_id: str, a2a_db: str | Path, token: str,
                 host: str = "127.0.0.1", port: int = 18790,
                 watch_max_seconds: float = 120.0, heartbeat_interval: float = 5.0)
    port: int                       # real port (port=0 picks a free one)
    def start(self) -> None; def stop(self) -> None

class A2AClient:                    # satisfies deliverer.Client
    def __init__(self, base_url: str, token: str, *, from_agent: str, to_agent: str, timeout_ms: int = 30_000)
    def call(self, method: str, a2a_key: str, params: dict) -> dict
        # method in {"outlast.submit","outlast.status","outlast.cancel"}; returns the service reply.
        # A2A answered with an error or a non-success result → {"state": "ERROR", "retryable": True,
        #   "error_type": <A2A code>}; IDEMPOTENCY_CONFLICT → {"state": "A2A_KEY_CONFLICT"}.
        # No response → raises Unreachable.
    def watch_start(self, a2a_key: str, params: dict) -> str         # task id
    def watch_poll(self, task_id: str) -> WatchView                  # (done, failed, step, progress, reply)
```

Notes from reading 0.1.27: a call's reply is `Envelope.params = {"ok", "status", "cached", "data"}` with the handler's dict in `data`; a handler exception is cached as `FAILED` under its key; a replay while the first attempt is unfinished returns `IN_PROGRESS`, and `OUTCOME_UNKNOWN` once the slot is older than 300 s. A transport failure surfaces as `A2AError` whose `__cause__` is an `httpx.HTTPError`; that maps to `Unreachable`.

The A2A state store is its own SQLite file (`a2a_db`), separate from the job store. The heartbeat keeper thread calls `runtime.list_jobs({"states": ["PENDING","RUNNING"], "limit": 500})` and, for each of this endpoint's open watches, `runtime.state_store.update_job(task_id, {"heartbeat_at", "updated_at", "current_step", "progress"})`.

- [ ] `test_submit_status_cancel_over_http` (endpoint in-process on a free port, real `HTTPTransport`).
- [ ] `test_non_ascii_input_round_trips_without_conflict` (Review Focus 1).
- [ ] `test_wrong_token_is_error_not_unreachable`; `test_dead_port_is_unreachable`.
- [ ] `test_same_a2a_key_replay_runs_handler_once` (count `store.accept` calls through events).
- [ ] `test_b4_conflict_detected_through_outlast`: same job key with different input from the same sender, and the same key from another `from_agent` → the second caller never receives the first job's result.
- [ ] `test_import_isolation`: no file under `outlast/` other than `a2a_adapter.py` and `chaos/baseline.py` contains `openminion.modules.a2a`; no file under `outlast/` matches `openminion[\w.]*\._[a-z]` or `\._[a-z]\w*` on an OpenMinion object (grep for `runtime\._|transport\._|state_store\._`).
- [ ] Implement; run both test files.

### Task 13: Outbox and deliverer

**Files:** Create `outlast/outbox.py`, `outlast/deliverer.py`, `tests/unit/test_outbox.py`, `tests/unit/test_deliverer.py` (against a fake `Client`).

**Interfaces — Consumes:** Tasks 5, 12 (protocol only). **Produces:**

```python
OUTBOX_STATES = QUEUED, ACCEPTED, PARKED, DEAD, DONE, REJECTED, CANCELLED, CONFLICT, MISSING

class Outbox:
    def __init__(self, path: str | Path, *, sender: str, clock: Clock | None = None, max_input_bytes: int = 262_144)
    def submit(self, job_key: str, method: str, input: dict) -> bool   # True if new, False if identical;
        # InputConflict if the key holds different input; InputTooLarge over max_input_bytes
    def cancel(self, job_key: str) -> None
    def get(self, job_key: str) -> OutboxRow | None
    def list(self, states: Iterable[str] | None = None, limit: int = 100) -> list[OutboxRow]

class Client(Protocol):
    def call(self, method: str, a2a_key: str, params: dict) -> dict
    def watch_start(self, a2a_key: str, params: dict) -> str
    def watch_poll(self, task_id: str) -> WatchView

class Deliverer:
    def __init__(self, outbox: Outbox, client: Client, *, on_final=None, on_attention=None,
                 on_unreachable=None, on_progress=None, live_view: bool = False,
                 poll_backoff: Backoff = Backoff(5.0, 300.0), slow_poll: float = 600.0,
                 unreachable_after: float = 7200.0, tick_interval: float = 0.5, seed: int | None = None)
    def tick(self) -> int            # handle every due row once; returns rows handled
    def start(self) -> None; def stop(self) -> None; def run_forever(self) -> None
```

Rules:

- A2A keys: submit `"<job_key>~s<n>"`, cancel `"<job_key>~c<n>"`, status `"<job_key>~q<uuid4 hex>"`, watch `"<job_key>~w<uuid4 hex>"`. `n` starts at 1 and goes up by one each time a reply arrives that is not a usable job state (`ERROR`, `A2A_KEY_CONFLICT`). After `Unreachable` the same `n` is reused.
- Every reply's `job_key`, `input_sha256` and `sender` are compared with the row. A mismatch, or state `CONFLICT`, or `A2A_KEY_CONFLICT` confirmed by a status call → `CONFLICT`.
- Worker state → outbox state: `ACCEPTED`, `RUNNING`, `RETRY_WAIT` → `ACCEPTED`; `WAITING_APPROVAL` → `PARKED`; `DEAD` → `DEAD`; finals map to themselves. `UNKNOWN` while `QUEUED` → resubmit; `UNKNOWN` after acceptance → `MISSING` (my addition: the worker lost its store; the input is already cleared, so an operator must act).
- On first acceptance the row's `input_json` is set to `NULL`; `input_sha256` stays.
- Poll delay: `poll_backoff` grows per consecutive poll without a state change and resets on a change; `PARKED`, `DEAD` use `slow_poll`.
- `on_final(job_key, outcome)` once per final state and `on_attention(job_key, state)` on entering `PARKED`, `DEAD`, `CONFLICT`, `MISSING`: fired, then marked; a crash between the two fires it again (at-least-once). A callback that raises is retried on the next tick and never stops the loop.
- `on_unreachable(since)` fires once per outage after `unreachable_after`.
- `outbox.cancel` on a `QUEUED` row that was never sent → `CANCELLED` locally; otherwise an `outlast.cancel` call.

- [ ] Outbox tests: submit new/identical/different; oversize → `InputTooLarge` (Review Focus 6); input cleared at acceptance; survives reopen.
- [ ] Deliverer tests with a fake client: happy path to `DONE` with one `on_final`; `Unreachable` ×3 reuses `~s1` then succeeds; `ERROR` reply bumps to `~s2`; hash mismatch → `CONFLICT` + `on_attention`; parked → slow poll → done; dead → requeued on worker → back to `ACCEPTED` → done; `UNKNOWN` after acceptance → `MISSING`; callback raising is retried; unreachable alert fires once; poll delays follow 5 s → 300 s under a sped-up clock; a deliverer restarted on the same file continues without resubmitting accepted rows.
- [ ] Implement; run both test files.

### Task 14: Live view

**Files:** Modify `outlast/a2a_adapter.py`, `outlast/deliverer.py`; create `tests/integration/test_live_view.py`.

- [ ] `test_watch_reports_step_and_progress_while_running`.
- [ ] `test_bystander_does_not_kill_watch_or_job` (B5 through Outlast): A2A stale limit 3 s, a step that runs 8 s, `a2actl agents list` run against the endpoint's A2A store mid-step → the watch job stays `RUNNING` and the Outlast job ends `DONE` with one ledger row.
- [ ] `test_watch_failure_falls_back_to_status_poll`: the watch task is marked failed directly in the A2A store → the deliverer still reaches `DONE`.
- [ ] `test_open_watches_bounded_by_pool`: 20 accepted jobs, pool 2 → never more than 2 A2A jobs in `RUNNING`.
- [ ] `test_results_identical_with_view_off`.
- [ ] Implement the watch handler registration, keeper thread, and the deliverer's watch path; run the file.

### Task 15: Two-process resilience suite

**Files:** Create `tests/integration/office_proc.py` (worker + endpoint), `tests/integration/field_proc.py` (outbox + deliverer + a tiny control port to submit and read rows), `tests/integration/test_resilience.py` (marker `slow`), reuse `outlast/chaos/partition.py` from Task 17 if built first, else a minimal drop proxy here.

Each test ends by asserting the oracle condition "exactly one ledger row per job key with the submitted hash, and the outbox row is `DONE`", unless it says otherwise.

- [ ] `test_b1_transient_failure_then_recovery`.
- [ ] `test_b2_worker_killed_mid_job`.
- [ ] `test_b3_twelve_jobs_worker_killed_before_most_start`.
- [ ] `test_b4_duplicate_key_other_input_is_conflict_first_wins`.
- [ ] `test_b5_bystander_cli_during_long_job`.
- [ ] `test_duplicate_submit_three_times_one_row`.
- [ ] `test_sender_killed_between_submit_and_ack` (crash point in the deliverer) and `test_sender_killed_while_polling`.
- [ ] `test_partition_during_submit_and_during_poll`.
- [ ] `test_worker_suspended_ten_seconds`.
- [ ] `test_worker_down_at_submit_time_delivered_when_it_comes_up`.
- [ ] `test_worker_killed_inside_submit_handler` (the A2A slot stays `IN_PROGRESS`; the sender must still get the job accepted).
- [ ] Run `uv run pytest tests/integration/test_resilience.py -v -m slow`.

---

## M3: benchmark

### Task 16: Workload and oracle

**Files:** Create `outlast/chaos/workload.py`, `outlast/chaos/oracle.py`, `tests/chaos/test_oracle.py`.

**Interfaces — Produces:**

```python
def model_call(provider_url: str, prompt: str, timeout: float) -> str     # one POST /v1/chat/completions; raises Transient on failure
def run_one_shot(provider_url, input, *, steps: int, inner_retries: int) -> dict   # baseline handler body
@workflow("chaos.brief")  # steps s1…sK (kind="model") then commit (ctx.effect → ledger)
LEDGER_SQL  # ledger(id INTEGER PRIMARY KEY, business_key TEXT, input_sha256 TEXT, written_at REAL) — no UNIQUE, so duplicates are visible

class Oracle:
    def expect(self, business_key: str, input_sha256: str) -> None          # first submission wins
    def conflicting(self, business_key: str, input_sha256: str) -> None     # a later submission with other input
    def classify(self, ledger_rows, sender_view, still_trying: set[str]) -> dict[str, str]
```

Classes: `completed` (one row, right hash, sender says done); `duplicated` (more than one row); `wrong` (a row with another hash, or the sender was told a conflicting submission succeeded); `lost` (no row and nothing is still trying, or the sender believes it is done); `stuck` (no row, still trying at the end).

- [ ] Tests: one case per class, plus precedence `duplicated` > `wrong` > `completed`.

### Task 17: Fault injectors

**Files:** Create `outlast/chaos/flaky_provider.py`, `outlast/chaos/partition.py`, `outlast/chaos/faults.py`, `tests/chaos/test_injectors.py`.

**Interfaces — Produces:**

```python
class FlakyProvider:      # HTTP proxy in front of a StubModel
    def __init__(self, upstream_url, *, seed, fail_rate: float | None = None,
                 replay_path: Path | None = None, clock: Clock, port: int = 0)
    # replay: each simulated hour uses that hour's failed/total share and latency from the stats file
class Partition:          # TCP proxy; .drop() / .stall() / .heal()
    def __init__(self, target_host, target_port, port: int = 0)
@dataclass
class Schedule:           # built from a seed; identical for every arm
    events: list[Fault]   # (at_seconds, kind in {kill_worker, kill_sender, suspend_worker, partition, bystander}, duration)
    jobs: list[JobSpec]   # (at_seconds, business_key, input, kind in {normal, duplicate, conflicting})
def build_schedule(seed: int, *, jobs: int, duration: float, rates: FaultRates) -> Schedule
```

- [ ] Tests: fixed-rate proxy fails within ±5 points of the rate over 2,000 requests and is identical for one seed; replay mode reproduces the file's overall failure share within ±5 points; `Partition.drop` makes a client fail and `heal` restores it; `build_schedule` is deterministic per seed and contains each fault kind.

### Task 18: Arms

**Files:** Create `outlast/chaos/baseline.py`, `outlast/chaos/outlast_arm.py`, `tests/chaos/test_arms.py`.

Each arm is two processes started by the runner: a worker (`--role worker`) and a sender (`--role sender`), restartable on the same data directory.

- **Baseline 1, same-key retry.** Worker: `A2ARuntime` + `serve` with a job handler that runs `run_one_shot` and inserts the ledger row. Sender: a persisted to-do table; `job.start` with key = business key; poll `job.status`; on failure retry with the same key, up to 5 times, then record "gave up".
- **Baseline 2, fresh-key retry with its own duplicate guard.** Same, but each retry uses a new key (`<business_key>#<attempt>`), retries are unlimited, and the handler checks the ledger for the business key inside its insert transaction. This is the strongest hand-built version (my call).
- Both baselines: `inner_retries` equals OpenMinion's default provider retry count, read from the installed package at run time and recorded in the report. A2A `max_workers=8`.
- **Outlast.** Worker pool 8 (to match A2A's 8), `chaos.brief` workflow, live view on or off by flag.

- [ ] `test_each_arm_completes_ten_jobs_without_faults` (marker `slow`): all three arms reach 10 `completed`.
- [ ] `test_baseline_settings_recorded`.

### Task 19: Runner, report, acceptance run

**Files:** Create `outlast/chaos/runner.py`, `outlast/chaos/__main__.py`, `tests/chaos/test_runner_smoke.py`; modify `Makefile` (`chaos`, `chaos-smoke`).

**Interfaces — Produces:** `python -m outlast.chaos --jobs 1000 --seeds 1,2,3 --steps 3 --provider replay|fixed:0.5 --clock-speed 600 --out runs/chaos/<run-id>` writing `report.json` (per arm and seed: counts per class, model requests, wall time, settings, versions, schedule hash) and `report.md`.

The run has a fault phase and a settle phase with no kills, suspends or partitions. A job still unfinished at the end of the settle phase is `stuck`. Both phase lengths are recorded.

- [ ] `test_runner_smoke` (marker `slow`): 40 jobs, 1 seed, all arms → report has every arm; the Outlast arms show 0 `lost`, 0 `duplicated`, 0 `wrong`.
- [ ] Acceptance (M3 "done when"): `make chaos` with 1,000 jobs × seeds 1, 2, 3 → Outlast, view on and off: 0 lost, 0 duplicated, 0 wrong. Baseline numbers are reported exactly as measured. If Outlast shows any loss or duplicate, that is a bug to fix before M3 closes, not a number to explain away.
- [ ] Save the acceptance report under `runs/chaos/` and copy its summary table into `docs/results/chaos-offline.md`, labelled "simulation, offline stub provider".

---

## After M3

Dispatch one fresh reviewer over the whole tree with the spec and this plan, fix what it finds, then write the M4 plan (`long_brief`, lean profiles, `outlast report`, live runs).
