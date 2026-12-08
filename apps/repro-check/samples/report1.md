# doctor --check-turn retries a 503 nine times in 30 seconds

OpenMinion 0.1.25, Windows 11, Python 3.14.3, installed with pip in a venv.

## Steps

1. `openminion setup --provider gemini --model gemini-3.6-flash --no-chat`
2. `openminion doctor --check-turn` while the provider is returning 503 for that model.

## What happened

The log shows nine `POST https://generativelanguage.googleapis.com/v1beta/openai/chat/completions` lines between 18:16:48 and 18:17:13: eight `503 Service Unavailable` and one `429 Too Many Requests`. Then:

```
doctor.normalization.summary status=fail ok=False fail=1 warn=3 checks=27
doctor.normalization.negative failed_findings=[{'id': 'agent.turn_smoke', 'finding_id': 'agent.turn_smoke'}]
```
