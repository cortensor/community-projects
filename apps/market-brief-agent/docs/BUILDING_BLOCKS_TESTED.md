# Building Blocks Tested

What we actually exercised in OpenMinion 0.1.24 (Python 3.12.3, Linux),
and the rough edges we hit. Each item includes how to reproduce it.

## 1. OpenRouter provider preset + free model override

Tested: `openminion config init --provider openrouter` writes a full
`agents.json` with `providers.openrouter` (base URL
`https://openrouter.ai/api/v1`, credential from `OPENROUTER_API_KEY`)
and an `openminion` agent profile using that provider. Setting
`providers.openrouter.model` to
`baidu/ernie-5.5-flash-preview:free` and passing the same model id as
`Agent(model=...)` routes every turn through the free model. Verified
in the provider response: `"model":
"baidu/ernie-5.5-flash-preview:free", "provider": "Baidu"`.

Rough edge: the generated config defaults the OpenRouter model to
`openai/gpt-4.1-mini`, which is a paid model. Anyone who runs
`config init` and forgets to change it will burn credits on the first
turn. The setup flow never warns that the default is paid.

## 2. httpx crashes on bracketed IPv6 entries in `no_proxy`

Reproduce: in a shell where `no_proxy` contains `[::1]` (the default
on this machine), run any agent turn that calls a hosted provider.

```
httpx.InvalidURL: Invalid port: ':1]'
```

The runtime wraps it as `ProviderError: ... failed before it could
return a decision (InvalidURL: Invalid port: ':1]')`. Root cause:
httpx parses every `no_proxy` entry as a URL pattern, and bracketed
IPv6 literals like `[::1]` split into a bogus port. The same request
made with urllib works fine, so this is specific to the httpx path.

Workaround (in `run.py`): strip entries starting with `[` from
`no_proxy`/`NO_PROXY` before launching the agent. Plain hosts and
IPv4 entries are kept. Suggested fix: sanitize `no_proxy` entries
when the HTTP client is built, or ignore entries that fail to parse
instead of failing the whole turn.

## 3. Freshness verifier rejects undated tool evidence

Reproduce: ask a time-sensitive question ("What is the price of BTC
right now?") with a tool that returns a JSON string, or a dict
without a date key. The runtime replaces the model's answer with:

> I couldn't provide a grounded current finance answer because
> Missing exact-date evidence for an exact-date freshness answer.

Root cause is in `modules/brain/runtime/verification/policy.py`
(`verify_freshness_answer`). It requires the tool results in
`action_result.outputs` to contain, somewhere in the structure, one of
these exact keys: `current_datetime`, `date`, `evidence_date`,
`observed_at`, `published_at`, `query_time`, `retrieved_at`, `utc`.

Two things tripped us up:

- Our first timestamp key was `as_of_utc`. It reads naturally, but
  it is not in the allowed set, so the check still failed.
- Returning a JSON **string** from a tool also fails the check, even
  when the string contains a valid date key. The checker walks dicts
  and lists, not strings. Returning a **dict** from the tool fixed
  it.

Workaround: tools return dicts with a `retrieved_at` ISO timestamp.
Suggested fix: document the allowed date keys (and the dict-not-string
requirement) in the tool authoring guide. A short note in the
`@tool` docs would have saved two debug rounds.

## 4. `/simple/price` sometimes omits the 24h change

Reproduce: call CoinGecko `/simple/price` with
`include_24h_change=true` repeatedly. Most calls return
`usd_24h_change`; occasionally the field is absent (or null) for the
same coin minutes apart.

Workaround: when the change is missing, `get_coin_price` falls back
to `/coins/markets` for that coin, which always carries
`price_change_percentage_24h`. This is a CoinGecko API quirk, not an
SDK issue, but it matters for any finance agent built on the free
endpoint.

## 5. Memory extractor runs at the start of every turn

Observed, not a bug: the runtime runs its automatic memory extractor
before the first tool call of each turn. It adds a few seconds to
every turn (our turns took 18–27s end to end, most of it model and
extractor time, not tool time). For a short demo this is fine. For a
latency-sensitive agent, a way to skip extraction on read-only turns
would help.

## 6. Tool result handling

Tested: `@tool(min_scope="READ_ONLY", idempotent=True)` tools run
without a confirmation prompt under the default action policy, as
documented. Tool stdout/stderr logging from inside a tool (we print
one `[tool]` line per call) shows up in the terminal, which made the
demo easy to follow. Returning a dict from a tool works and the model
receives it as structured content.
