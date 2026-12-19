# Upstream reports for openminion/openminion

Nothing has been filed yet. Every row below is a draft on disk; no issue, PR or comment has been posted.

All drafts were reproduced on openminion 0.1.27 (PyPI wheel, Python 3.12.16, macOS 26.2 arm64). For U1 to U7 the source files involved are byte-identical on `dev` at `fb0095b2`; the #777 measurement was made on the wheel only. Drafts are in `docs/upstream/`, repro scripts in `docs/upstream/repro/`. Run a repro from the project root with `uv run python docs/upstream/repro/<file>`.

| Id | Title | Type | Draft | Repro | Canary | Status |
| --- | --- | --- | --- | --- | --- | --- |
| U1 | a2a: `job_start` returns the existing task when an idempotency key is reused with different params or a different `from_agent` | bug | `U1-job-start-key-reuse.md` | `u1_job_key_reuse.py` | `test_b4_job_key_reuse_ignores_arguments_and_sender` | drafted, not filed |
| U2 | a2a: a running job gets no heartbeat, so a second runtime on the same store fails it as `STALE_JOB` and its result is discarded | bug | `U2-running-job-no-heartbeat.md` | `u2_no_heartbeat.py` | `test_b5_read_only_cli_fails_a_live_job_and_discards_its_result` | drafted, not filed |
| U3 | a2actl: read-only commands (`agents list`, `errors`, `trace`, `job status`) run stale-job recovery and fail another process's running job | bug | `U3-readonly-cli-runs-recovery.md` | `u3_readonly_cli_recovery.py` | `test_b5_read_only_cli_fails_a_live_job_and_discards_its_result` | drafted, not filed |
| U4 | a2a: a failed job is final for its idempotency key (handler error, or `STALE_JOB` after a crash); is that intended, and can the docs say so? | question | `U4-failed-job-key-is-final.md` | `u4_failed_job_key_is_final.py` | `test_b1_failed_job_is_permanent_for_its_key`, `test_b2_killed_job_is_never_resumed` | drafted, not filed |
| U5 | a2a: jobs accepted by `job_start` but still queued when the process dies are never run after a restart (the envelope is not persisted) | enhancement | `U5-queued-jobs-lost-on-restart.md` | `u5_queued_jobs_lost.py` | `test_b3_queued_jobs_lost_on_kill` | drafted, not filed |
| U6 | a2a: no read-only message type; reading state from another agent needs a `call` with a fresh idempotency key, and each read leaves a stored row | enhancement | `U6-no-read-only-message-type.md` | `u6_reads_leave_rows.py` | `test_u6_a_read_needs_a_key_and_a_key_used_again_returns_the_old_answer`, `test_u6_every_read_leaves_a_stored_row_that_nothing_removes` | drafted, not filed |
| U7 | `Agent(output_type=Model)` sends no schema to the model. Duplicate of upstream #853; drafted as a comment there, not a new issue | question (comment) | `U7-output-type-schema-not-sent.md` | `u7_output_type_schema_not_sent.py` | `test_output_type_schema_is_never_sent_to_the_model` | drafted, not filed |
| U8 | storage: agents whose first run overlaps in one process fail with `Alembic upgrade failed`, a module's upgrade can run with another module's scripts, and the process can be killed by SIGBUS. The draft also reports what one lock around the migrations cures and what it leaves. Related to upstream #1125 (a snapshot at every first run), which does not cover it | bug | `U8-concurrent-agent-start.md` | `u8_concurrent_agent_start.py` | `test_u8_agents_first_running_at_the_same_moment_break_each_other`, `test_u8_every_agents_first_run_leaves_two_database_snapshots` | drafted |
| #777 | Evidence for existing issue #777: model requests per plain-answer turn, counted on the wire | enhancement (comment) | `issue-777-evidence.md` | `issue777_requests_per_turn.py` | `test_requests_per_turn_depend_on_how_the_model_replies` | drafted, not filed |
| #1219 | Evidence for existing issue #1219, from the live Portal: `oss-20b` wrote the `respond` arguments as text in five of six plan replies. Through `Agent.run` the turn then pays for a second request, a typed turn checks the envelope, and a type whose fields all have defaults validates it as an empty value | question (comment) | `issue-1219-evidence.md` | `issue1219_respond_arguments_as_text.py` | `test_respond_arguments_written_as_text_come_back_as_the_whole_answer`, `test_a_typed_turn_checks_the_envelope_and_not_the_answer_inside_it`, `test_a_type_whose_fields_all_have_defaults_takes_the_envelope_for_an_empty_value` | drafted, not filed |

Canaries for U1 to U5 are in `tests/canaries/test_a2a_jobs.py`, for U6 in `tests/canaries/test_a2a_reads.py`. Canaries for U7 and #777 are in `tests/integration/test_stub_agent.py`. The canary for U8 is in `tests/canaries/test_agent_start.py`, and the ones for #1219 in `tests/canaries/test_answer_envelope.py`.

## Seen live, not drafted

Two more things the live runs showed are already upstream, and we have a record but no draft for them ([docs/results/live-portal.md](docs/results/live-portal.md), [docs/results/live-groq.md](docs/results/live-groq.md)):

- The freshness classification request failed 10 times in 10 on the Portal's `oss-20b` with HTTP 502: nine times `Model tool arguments do not match the advertised schema.` and once `Model response did not contain the required tool call.` The first, captured by hand, carries the code `model_tool_contract_violation`; that reply and a forced tool call that did work are in `docs/results/live-portal/probe/`. #718 reports the same request refused by Groq, #635 its cost, and #1277 asked for a setting to skip it.
- A request refused as too large (HTTP 413) is sent nine times under the Groq preset: `test_a_request_refused_as_too_large_is_sent_nine_times`. Our search on 2026-12-19 did not look for an existing report of this one.

## Before filing

- Upstream duplicates, searched 2026-12-18: none for U1 to U6. U7 is already reported as #853. For U8, #1125 (open) reports the snapshot taken at every agent's first run; nothing reports two agents starting together. For U8 the four source files involved are byte-identical on `dev` at `fb0095b2`; their sha256 are in the draft's notes.
- Suggested order: U8 first (it can kill a process and leave a home unusable), then U1 and U2, then U3 (it links to U2), then U4. U5 and U6 are design changes and wait for the answer to U4.
- The #777 numbers depend on how the stub model replies. Four requests for a one-line message and three for a two-word message happen only when the model ignores both the entry contract and the classifier schema. With conforming replies the counts are two and one. The draft explains this.
- Each draft separates the text to post from our own notes with two horizontal rules. Post only what is between them.
- Re-read the upstream thread before posting a comment on #853, #777 or #1219; all three are active. On #1219 the maintainer has declined reading bare arguments as a call, and the brain is on hold, so that comment brings evidence and a documentation note only.
