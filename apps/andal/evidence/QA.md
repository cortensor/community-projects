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
| high | "any edit breaks the chain" was too strong: a cut first line, an unhashed line inside the chain, a cut tail or a full rewrite went unnoticed | first `prev` must be empty; no unhashed line after the chain starts; `--check-anchors` requires every published head to still be in the chain | `test_ledger_chain_catches_a_cut_head_an_inserted_line_and_a_rewrite` |
| medium | `andal replay` took `api_key_env` and `kind` from the trace, so an untrusted trace could make it read a named secret | replay keeps only each upstream's `base_url` | `test_replay_ignores_secrets_and_kinds_named_in_an_untrusted_trace` |
| medium | A user config could not remove a default upstream; `portal/<typo>` went to OpenRouter | `"openrouter": null` removes it and its models; `<upstream>/<model>` goes to that upstream | `test_config_can_drop_a_default_upstream_and_prefixed_unknown_models_stay_on_their_upstream` |
| medium | The leaderboard table forced the whole site to zoom out on phones | tables scroll inside their own box | |
| low | Network errors came back as plain text | OpenAI-style error object | `test_network_errors_reach_the_client_as_openai_error_objects` |
| low | Non-object JSON body, non-JSON ledger line, deeply nested lint input, corrupt receipt tail, mistyped CLI paths raised tracebacks; `--chaos 2` was accepted; GET skipped the `Host` check; the key compare was not constant-time; no `robots.txt` | each handled | |

Every committed ledger passes `andal verify-ledger --check-anchors evidence/ANCHORS.md`, including the 38-line gemma4 head anchored on the first night, so those ledgers were only ever appended to.

Open: no overall deadline per call, and loose tool-name matching in promotion (both in the README's Known limits).
