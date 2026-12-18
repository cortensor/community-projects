# runbook-router bench

- generated: 2026-12-13T14:20:15+00:00
- backend: **openminion-agent**
- selector k=2, capsule max_chars=6000, policy guard=on

| condition | skills | items | route_hit | cite_hit | silent_wrong | abstain_ok | over_refusal | hallucinated | p50_ms |
|---|---|---|---|---|---|---|---|---|---|
| s3 | 3 | 9 | 5/5 | 1/5 | 0/9 | 4/4 | 4/5 | 0/9 | 1006 |

`cite_hit` counts answerable items that produced a valid target citation;
`abstain_ok` counts refusal items refused with the missing subject named;
`silent_wrong` counts items answered with a citation that is not the target.

- **s3**: passed 5/9, route_hit_all 5/5, coverage mean 0.2, policy refusals 4, downgraded 0

## Failure cases - s3

- **Q02** (answer_single) status=insufficient_runbook routed=['rb-01-payment-webhook-500', 'rb-03-deploy-rollback'] cited=[] reasons=[]
  - missing: ["the model reply could not be used (schema_error: [{'type': 'json_invalid', 'loc': (), 'msg': 'Invalid JSON: expected value at line 1 column 2', 'input': '[act] closure judgment unavailable; turn marked unverified and stopped. Inspect the closure judge before retrying; earlier tool side effects may exist.', 'ctx': {'error': 'expected value at line 1 column 2'}, 'url': 'https://errors.pydantic.dev/2.14/v/json_invalid'}])"]
  - reply: `openminion: [act] closure judgment unavailable; turn marked unverified and stopped. Inspect the closure judge before retrying; earlier tool side effects may exist.`

- **Q04** (answer_single) status=insufficient_runbook routed=['rb-03-deploy-rollback', 'rb-01-payment-webhook-500'] cited=[] reasons=[]
  - missing: ["the model reply could not be used (schema_error: [{'type': 'json_invalid', 'loc': (), 'msg': 'Invalid JSON: expected value at line 1 column 2', 'input': '[act] closure judgment unavailable; turn marked unverified and stopped. Inspect the closure judge before retrying; earlier tool side effects may exist.', 'ctx': {'error': 'expected value at line 1 column 2'}, 'url': 'https://errors.pydantic.dev/2.14/v/json_invalid'}])"]
  - reply: `openminion: [act] closure judgment unavailable; turn marked unverified and stopped. Inspect the closure judge before retrying; earlier tool side effects may exist.`

- **Q05** (answer_single) status=insufficient_runbook routed=['rb-03-deploy-rollback', 'rb-01-payment-webhook-500'] cited=[] reasons=[]
  - missing: ["the model reply could not be used (schema_error: [{'type': 'json_invalid', 'loc': (), 'msg': 'Invalid JSON: expected value at line 1 column 2', 'input': '[act] closure judgment unavailable; turn marked unverified and stopped. Inspect the closure judge before retrying; earlier tool side effects may exist.', 'ctx': {'error': 'expected value at line 1 column 2'}, 'url': 'https://errors.pydantic.dev/2.14/v/json_invalid'}])"]
  - reply: `openminion: [act] closure judgment unavailable; turn marked unverified and stopped. Inspect the closure judge before retrying; earlier tool side effects may exist.`
