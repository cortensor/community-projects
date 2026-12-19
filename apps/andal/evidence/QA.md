# QA pass, 2026-12-19

Run against tag `submission` (a935f6a) from a clean clone, then fixed in v0.2.3 (114 tests). Every fix has a test that fails on the old code.

## What passed

- 108 offline tests on a clean clone; all 14 subcommands run on the committed evidence; regenerated reports match the committed numbers.
- Live through a running gateway: OpenRouter in 1.2 s (streaming too); Portal oss-20b forced tool call in 42 s with a correct `submit_output`; a real OpenMinion bench (both arms) end to end.
- Load: 200 requests, 50 at once, upstream failing 20% with `router_capacity_full`: raw 77/100, Andal 100/100, ledger chain intact after 200 concurrent writes.
- Pre-commit hook catches the broken demo agent; CI runs the Action, a Docker build and a real OpenTelemetry Collector.
- Site: Lighthouse accessibility 100, best practices 96. 34 markdown files, 0 broken relative links, 51 external links all 200.
- Attacks refused: DNS-rebinding `Host`, cross-site form posts, browser `Origin`, wrong or missing bearer key, oversized or negative `Content-Length`, malformed chunking, model-name injection, JSON embedded in prose, validator replies with nested/fullwidth/zero-width tricks, a malicious project under `andal lint` (parsed, never run).

## What was found, and fixed in v0.2.3

| Severity | Finding | Fix | Test |
|---|---|---|---|
| high | An upstream key with a trailing CR/LF made httpx raise an error that quoted the key; it reached the client and the ledger | strip keys; redact keys from error text | `test_upstream_key_is_stripped_and_never_echoed_in_errors` |
| high | The body was read before the auth check, with no socket timeout: 12 idle connections took the gateway from 31 to 415 MiB | refuse on headers; drain at most 64 KiB; 60 s client timeout | `test_handler_refuses_on_headers_before_reading_a_body` |
| high | "any edit breaks the chain" was too strong: a cut first line, an unhashed line inside the chain, a cut tail or a full rewrite went unnoticed | first `prev` must be empty; no unhashed line after the chain starts; `--check-anchors` requires every published head to still be in the chain | `test_ledger_chain_catches_inserted_forged_and_rewritten_lines` |
| medium | `andal replay` took `api_key_env` and `kind` from the trace, so an untrusted trace could make it read a named secret | replay keeps only each upstream's `base_url` | `test_replay_ignores_secrets_and_kinds_named_in_an_untrusted_trace` |
| medium | A user config could not remove a default upstream; `portal/<typo>` went to OpenRouter | `"openrouter": null` removes it and its models; `<upstream>/<model>` goes to that upstream (replaced in v0.2.4, below) | `test_config_can_drop_a_default_upstream_and_typoed_aliases_are_refused` |
| medium | The leaderboard table forced the whole site to zoom out on phones | tables scroll inside their own box | |
| low | Network errors came back as plain text | OpenAI-style error object | `test_network_errors_reach_the_client_as_openai_error_objects` |
| low | Non-object JSON body, non-JSON ledger line, deeply nested lint input, corrupt receipt tail, mistyped CLI paths raised tracebacks; `--chaos 2` was accepted; GET skipped the `Host` check; the key compare was not constant-time; no `robots.txt` | each handled | |

Every committed ledger passes `andal verify-ledger --check-anchors evidence/ANCHORS.md`, including the 38-line gemma4 head anchored on the first night, so those ledgers were only ever appended to.


## Second pass: v0.2.3, fixed in v0.2.4 and v0.2.5 (118 tests)

An independent reviewer, given the v0.2.3 diff and not our reasoning, tried to break each fix. It found two regressions we had introduced and several bypasses. Each was reproduced, and each fix has a test that fails on v0.2.3.

| Severity | Finding | Fix | Test |
|---|---|---|---|
| medium (regression) | `/health` needed the key, so `andal bench` and the overnight runner could not start against a keyed gateway | `/health` answers without the key; it carries no data | `test_health_needs_no_key_and_a_trickled_body_hits_the_total_deadline` |
| medium (regression) | A bench's ledger slice failed `verify-ledger` (its first line points into the longer gateway ledger); reproduced live on a real bench | a chain may start part-way and the CLI says so; anchors, counted from the start, catch a cut head | `test_a_bench_slice_of_a_longer_ledger_verifies` |
| medium | 20 fabricated unhashed lines in front of a ledger passed as "legacy" and moved `andal card` from 1/2 to 21/22 | any unhashed line in a hash-chained ledger is a problem | `test_ledger_chain_catches_inserted_forged_and_rewritten_lines` |
| medium | `--check-anchors` silently checked nothing when the path was spelled differently from ANCHORS.md | paths compared resolved, from the working directory and from the repository root; a note when no anchor is published | |
| low-medium | `<upstream>/<model>` routing stripped `openrouter/auto` to `auto` and let a client use any model on another upstream's key | reverted: unknown ids go to the first upstream unchanged; a name starting with another upstream is refused with 404 | `test_config_can_drop_a_default_upstream_and_typoed_aliases_are_refused` |
| low | Keys escaped as `\/` or containing a line break slipped past redaction; a BOM in a key file dropped the connection; the Anthropic path was not redacted | escaped forms redacted; BOM stripped; a key a header cannot carry is refused before sending; Anthropic errors redacted | `test_escaped_and_malformed_keys_never_reach_the_client` |
| low | The 60 s timeout was per read: one byte every few seconds held a connection | the whole body must arrive within 60 s | (as above) |
| low | A hostile trace could turn on `chaos_slow`, set huge retries, or crash `replay_dir` | replay takes only bounded retry/timeout settings; a malformed trace is skipped | `test_replay_ignores_secrets_and_kinds_named_in_an_untrusted_trace` |
| low (v0.2.5, from an automated security review of the v0.2.4 commit) | Per-model profiles in a trace (`max_retries`, `consensus_samples`, `hedge_after_seconds`) override the global knobs, so they escaped the replay bounds | per-model profiles get the same bounds; the test captures the config the replay really uses | (as above) |
| low | `"gemma4": null` then `doctor --apply`, every upstream null, or a model given as a string crashed | each handled | `test_odd_configs_load_and_doctor_keeps_a_removed_model_removed` |

Checked end to end after the fix: a real OpenMinion bench against a keyed gateway on Portal, its ledger slice verifying; the forged ledger above failing with exit code 1; anchors found from another directory by absolute path; the evidence replays still byte-identical (37/37, 2/2).

Still open, in the README's Known limits: no overall deadline per call; headers are not time-bounded and each connection gets a thread (put a reverse proxy in front before exposing the gateway); loose tool-name matching in promotion; the key-echo check ignores keys under 8 characters.
