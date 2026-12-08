# `doctor --check-turn` sends 9 provider requests in under 4 seconds when the provider returns 503

OpenMinion 0.1.25, Windows 11, Python 3.14.3, installed with pip in a venv. Provider preset `gemini` (OpenAI-compatible).

## Steps

Self-contained script, no real provider and no key: https://github.com/run58669-maker/repro-check/blob/main/repro/provider_503.py

It does this:

1. Starts a local HTTP stub that answers every POST with `503` and a JSON error body.
2. In an empty temporary directory, runs `openminion setup --provider gemini --model stub-model --no-chat` and points `base_url` in `.openminion/agents.json` at the stub.
3. Runs `openminion doctor --check-turn` once and records the time of each request the stub receives.

```
python repro/provider_503.py 503
python repro/provider_503.py 429 20
```

## Expected

A bounded number of requests with a growing delay between them. The provider README describes `--check-provider` as "one bounded, potentially billable validation request"; I expected `--check-turn` to behave in the same spirit, or the retry count to be documented.

## Actual

With 503:

```
stub status: 503
provider requests: 9
seconds after the first request: [0.0, 0.3, 0.9, 1.3, 1.6, 2.2, 2.7, 3.0, 3.6]
doctor ran for 12.7 s, exit code 1
summary: doctor.normalization.summary status=fail ok=False fail=1 warn=3 checks=27
```

Nine requests, 0.3 to 0.6 seconds apart. The delay does not grow.

With 429 and `Retry-After: 20` the same command sends one request:

```
stub status: 429, Retry-After: 20
provider requests: 1
doctor ran for 10.0 s, exit code 1
```

I first saw this against the real Gemini endpoint on 2026-12-03: nine `POST .../v1beta/openai/chat/completions` log lines between 18:16:48 and 18:17:13 JST, eight `503 Service Unavailable` and then one `429 Too Many Requests`. The burst of retries on 503 was followed by a rate-limit response.

## Notes

Nine may be three attempts in each of two nested retry layers; I have not traced which layers. Related but different: #717 (Retry-After ignored on 429).
