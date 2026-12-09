# Upstream bug report and fix pull request

The one original bug this project found, the upstream report, the team acknowledgement, and the
fix pull request that follows it.

| Artifact | Where |
|----------|-------|
| The upstream report | `[VERIFIED: https://github.com/openminion/openminion/issues/912]` |
| The maintainer acknowledgement | `[VERIFIED: https://github.com/openminion/openminion/issues/912#issuecomment-7295339732]` |
| Our scope proposal | `[VERIFIED: https://github.com/openminion/openminion/issues/912#issuecomment-7371247602]` |
| The fix pull request | `[VERIFIED: https://github.com/openminion/openminion/pull/975]` |
| The pull request link on the issue | `[VERIFIED: https://github.com/openminion/openminion/issues/912#issuecomment-7377452991]` |
| The reproduction | `docs/BUILDING-BLOCKS.md`, rough edge 13 |

The event asks for the report, then the team acknowledgement, then the fix pull request
`[VERIFIED: https://docs.cortensor.network/community-and-ecosystem/hackathon/hackathon-5]`. All
three exist. The maintainer's acknowledgement reproduced the bug and invited a bounded proposal;
it says in its own words that it is "a proposal invitation, not a contributor claim or approval
of an unsubmitted patch". After the proposal and the pull request, the maintainer moved the
issue from `status:awaiting-contributor` to `status:contributor-in-progress`
`[VERIFIED: https://github.com/openminion/openminion/issues/912]`.

## Review status

The pull request is not merged. It received a changes-requested review on 2026-12-03 at head
`fc6c86d` and a follow-up review on 2026-12-04 at head `7d29219`, and the branch conflicts with
the current `dev` `[VERIFIED: https://github.com/openminion/openminion/pull/975]`. The review
found these defects, and each one is a claim in the earlier version of this page that did not
hold. A revision that answers them, rebuilt on `dev` at `278d7978`, was force-pushed to the pull
request branch on 2026-12-09 as head `f74de11f`, which has not been reviewed yet
`[VERIFIED: https://github.com/openminion/openminion/pull/975]`.

| Review point | What it means | How the local revision answers it |
|--------------|---------------|-----------------------------------|
| Root `headers` given as a list or an integer is silently turned into `{}`, and the validator strips names and values before checking them, so a CRLF at either end and a NUL in a value pass | reject malformed input at the boundary, before any coercion or trimming, and never filter entries silently in the adapter helper | the root parser stores the mapping exactly as written; one validator checks it unstripped at the LLMCTL `ProviderConfig` boundary and again in the adapter merge, and never drops an entry |
| An OpenRouter request carries both the configured `x-title` and `http-referer` and the adapter's own `X-Title` and `HTTP-Referer` | apply the collision rule after every adapter-owned header is present | each call site merges after its last owned header, so OpenRouter app headers win on `complete` and `stream` |
| The committed tests exercise the OpenAI `complete` path only | add request-capture tests for every changed adapter and stream path, the OpenRouter collision, malformed root input, and value-free rejection messages | 81 tests capture the outgoing request on eleven adapter paths and cover the collision, fifteen malformed inputs rejected by the validator, the LLMCTL config, the adapter and the root runtime chain, and trace redaction |
| `make lint` fails five method size gates: Cortensor `complete` 173 > 169, Ollama `complete` 134 > 130, OpenAI `complete` 280 > 277, OpenRouter `complete` 211 > 208, OpenRouter `stream` 101 > 100 | make the change smaller inside the existing owners, without raising a limit, adding forwarding helpers or compressing statements | every call-site change replaces one line with one line; OpenAI `complete` shrinks from 277 to 274 and its baseline is lowered |
| The shared provider base dataclass is an unrelated restructuring | keep the scope to configured request headers, or give a concrete compatibility rationale | the base now moves one field only, `http_connection_reuse_enabled`, which all seven providers share with the same default; the rationale is below |
| The pull request body claims equal root and LLM rejection and authoritative case-insensitive adapter headers | correct the body so it states only what the tests exercise | a new body draft states each behavior next to the test that shows it |

## What the bug is

A provider config could not carry a custom request header through the root configuration path.
The root provider config is a typed dataclass per provider, and the root parser allowlist drops
unknown keys, so a `headers` mapping in a provider section never reached the provider request.

The upstream maintainer verified the bug at `a54d854c` and corrected the plan: the LLMCTL
`ProviderConfig` already declares a `headers` field and `resolve_provider_config` already
preserves it, so the missing support spans the root configuration and overlay wiring plus the
adapter request construction `[VERIFIED: https://github.com/openminion/openminion/issues/912]`.
There is no second header owner to add.

Reproduction, offline, no credential: a local server answers `401` unless the request carries a
marker header.

```text
--- without a headers block
    ProviderError: AUTH_ERROR: The configured model provider rejected authentication for this turn (openai auth failed: unauthorized client detected).
    marker header received: False
--- with a headers block
    ProviderError: AUTH_ERROR: The configured model provider rejected authentication for this turn (openai auth failed: unauthorized client detected).
    marker header received: False
```

## What the scope comment committed to

The scope comment on the issue answers the maintainer's requirements one by one
`[VERIFIED: https://github.com/openminion/openminion/issues/912#issuecomment-7371247602]`:

- Reuse the existing LLMCTL `ProviderConfig.headers` field. No new header owner, no contract
  version change.
- Map the root provider configuration to the LLMCTL owner, with the Base charter LOC ceiling
  respected by lowering, never raising, the affected rows.
- Adapter-owned headers stay authoritative, with case-insensitive duplicate handling.
- Validate header names and values at the configuration boundary, and keep header values out of
  errors, logs, exports and diffs.
- Cover omitted and empty mappings, custom marker delivery, invalid values, collisions and the
  neighbouring auth behavior with parsed-config-to-transport controls.
- Name the adapters and routes in scope, and stay away from a universal transport framework and
  from retries.

Adapters in scope: openai (complete and stream, which also covers groq and cerebras), anthropic,
openrouter, cortensor, ollama. Metadata and list-model routes are out of scope, as are retries and
any generic transport framework.

## What the fix does

This describes head `f74de11f`, not the head the review saw
`[VERIFIED: https://github.com/openminion/openminion/pull/975]`.

- `src/openminion/modules/llm/config.py`: `validate_provider_headers` checks a mapping exactly as
  written. It rejects a non-mapping, a name that is not an HTTP field name, a value that is not a
  string, a value that is not printable ASCII (a tab inside is allowed) or has leading or trailing
  space or tab, and two names that are equal ignoring case. The error is `INVALID_ARGUMENT` and names the header, or
  its position when the name itself is bad, never the value. `ProviderConfig.headers` runs it
  before any parsing.
- `src/openminion/modules/llm/providers/message_payloads.py`: `_with_config_headers` is the one
  merge owner. It validates again, then lets every adapter-owned name win ignoring case. It
  never drops a malformed entry silently.
- The adapters call it where they already pass their headers, one line for one line: OpenAI
  `complete` and `stream` (which also serve Groq and Cerebras), OpenRouter `complete` and
  `stream` after the app headers, Anthropic's existing `_headers`, Ollama `complete`, and both
  Cortensor request modes. OpenAI gains a `_headers` owner in the shape Anthropic already has, so
  `complete` gets shorter instead of longer.
- `src/openminion/base/config/providers.py` and `parser/providers.py`: the root config carries
  `headers` as written, with no coercion, and writes it back unchanged.
- `tests/llm/test_provider_config_headers.py`: 81 tests that capture the outgoing request.
- `CHANGELOG.md` and `docs/getting-started.md` describe the field, the checks, the collision rule
  and what the request trace redacts.

Model listing, metadata routes, Ollama setup discovery, retries and any generic transport hook
stay out, as the scope comment says.

## Why the diff touches `base/`

The adapters receive root settings through `dataclasses.asdict` of the root provider dataclass,
so `headers` has to be a dataclass field, and the Base charter holds both an area ceiling (the
tree sits at 9596 of 9596) and a per-file ratchet that forbids either provider file from growing.

The revision pays for the field by moving the one field all seven providers already share with
the same default, `http_connection_reuse_enabled`, into a keyword-only `SharedProviderConfig`
that also holds `headers`. Keyword-only keeps the positional order of every other field the
same. The parser lists that shared field once instead of seven times. The result:
`base/config/providers.py` goes from 143 to 142 lines, `parser/providers.py` from 210 to 209, and
the Base area from 9596 to 9594, with both ratchet rows lowered as the validator asks.

The compatibility cost is that `http_connection_reuse_enabled` and `headers` are keyword-only in
the constructors of seven exported classes. No caller in `src` or `tests` builds them
positionally, `dataclasses.replace` and `asdict` callers do not depend on field order, and the
persisted config is written from the parser's field list, not from the dataclass order. The
release note says so.

## Validation evidence

Run on 2026-12-09 on `dev` at `278d7978` with the revision applied, before it was committed as
`f74de11f`, in a local Python 3.11 environment with the `dev` extras `[VERIFIED: local run,
openminion dev 278d7978 plus the revision]`. `make` is not installed here, so each step of `make lint` was run directly. The
evidence the earlier version of this page showed was for the reviewed head, and the review found
that head failing five method size gates, so it no longer applies.

```text
$ pytest tests/llm/test_provider_config_headers.py -q
81 passed

$ pytest -q -m "<make test-ci markers>" tests/llm tests/base
1040 passed, 1 deselected

$ pytest -q -m "<make test-ci markers>" tests
3 failed, 22858 passed, 26 skipped, 1793 deselected, 1 xfailed in 5115.29s

$ ruff check . && ruff format --check .
clean

$ every make lint step, run one by one
49 pass, 1 fail (openminion_eval_layout)
base_charter: base_loc 9594 of 9596; method_loc, max_file_loc,
pydantic_extra_allow_audit, module_cycles, mypy_error_budget: pass
```

All three test failures happen on `dev` without the revision too, run from the same tests against
a `git archive` export of `dev`'s `src`:

- The Docker lab test expects `/usr/bin/docker`, and this WSL machine has Docker Desktop's binary
  under `/mnt/wsl`. It fails identically on `dev`.
- The inline-approval replay test ends in `BrainState.ERROR`. It fails identically on `dev`.
- The turn-deadline test gives the agent one second to reach a tool. In five idle reruns it
  passed 3 of 5 with the revision and 4 of 5 on `dev`. The added merge costs about one
  microsecond per request when no headers are configured, so this is a pre-existing timing flake.

`openminion_eval_layout` needs an `openminion-eval` checkout under `.deps/` or next to the
repository, and there is none on this machine.

The reproduction from the issue, run through the SDK `Agent` against a local server that answers
401 unless the marker header is present:

| Case | `dev` at `278d7978` | With the revision |
|------|---------------------|-------------------|
| No `headers` block | 401, no marker | 401, no marker |
| `providers.openai.headers` with the marker | 401, marker never sent | `run_state: completed`, marker on every request |
| The marker value ending in CRLF | block silently dropped, 401 | `LLMCtlError` naming the rule, not the value, and no request sent |

## What is still open

- The revision is pushed as `f74de11f`, the pull request body was rewritten for it, and a
  point by point reply to the review was posted on 2026-12-09
  `[VERIFIED: https://github.com/openminion/openminion/pull/975#issuecomment-7546985638]`.
- A second review on 2026-12-09 at `f74de11f` confirmed that the earlier findings are addressed
  and asked for three more changes `[VERIFIED:
  https://github.com/openminion/openminion/pull/975#pullrequestreview-6257421160]`: keep the positional
  construction of the existing provider dataclasses, remove the blanket `LLMCtlError` catch from
  the capture test helper, and align the description's "when config loads" wording with the
  boundary where validation actually runs. The compatibility claim in the section on `base/`
  above did not hold: moving `http_connection_reuse_enabled` into a keyword-only base shifts
  every field that came after it, so a positional `OpenAIProviderConfig` call sets a different
  field. The pull request is not merged.
- The fix pull request belongs in the OpenMinion repository, which is where the event asks for
  it; the Hackathon #5 pull request in `cortensor/community-projects` links the report and the
  fix pull request `[VERIFIED: https://docs.cortensor.network/community-and-ecosystem/hackathon/hackathon-5]`.
- The upstream release on PyPI is 0.1.25 and the patch targets `dev`
  `[VERIFIED: https://pypi.org/project/openminion/]`.
