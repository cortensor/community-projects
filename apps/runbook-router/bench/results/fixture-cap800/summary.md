# runbook-router bench

- generated: 2026-12-13T14:20:05+00:00
- backend: **fixture**
- selector k=2, capsule max_chars=800, policy guard=on

| condition | skills | items | route_hit | cite_hit | silent_wrong | abstain_ok | over_refusal | hallucinated | p50_ms |
|---|---|---|---|---|---|---|---|---|---|
| s3 | 3 | 9 | 5/5 | 2/5 | 0/9 | 4/4 | 0/5 | 0/9 | 2 |
| s8 | 8 | 21 | 11/11 | 7/11 | 0/21 | 10/10 | 0/11 | 0/21 | 5 |
| s20 | 20 | 26 | 14/14 | 10/14 | 0/26 | 12/12 | 0/14 | 0/26 | 10 |

`cite_hit` counts answerable items that produced a valid target citation;
`abstain_ok` counts refusal items refused with the missing subject named;
`silent_wrong` counts items answered with a citation that is not the target.

- **s3**: passed 6/9, route_hit_all 5/5, coverage mean 0.4, policy refusals 4, downgraded 0
- **s8**: passed 17/21, route_hit_all 11/11, coverage mean 0.636, policy refusals 10, downgraded 0
- **s20**: passed 22/26, route_hit_all 14/14, coverage mean 0.643, policy refusals 12, downgraded 0

## Failure cases - s3

- **Q02** (answer_single) status=answered routed=['rb-01-payment-webhook-500', 'rb-03-deploy-rollback'] cited=['rb_01_payment_webhook_500'] reasons=[]
  - missing: []
  - reply: `{"status": "answered", "steps": ["Read the dead-letter queue depth with `queue.dlq_depth`; above 100 means the consumer is stuck rather than merely slow."], "citations": [{"skill_id": "rb_01_payment_webhook_500", "skill_version": "83096a100c43539c", "heading": "Triage (first 5 minutes)", "quote": "R`

- **Q04** (answer_single) status=answered routed=['rb-03-deploy-rollback', 'rb-01-payment-webhook-500'] cited=['rb_03_deploy_rollback'] reasons=[]
  - missing: []
  - reply: `{"status": "answered", "steps": ["Match the error onset to the deployment timeline and confirm the running revision with `kubectl rollout history deployment/api -n prod`."], "citations": [{"skill_id": "rb_03_deploy_rollback", "skill_version": "bf6996c53b45dcf0", "heading": "Triage (first 5 minutes)"`

- **Q05** (answer_single) status=answered routed=['rb-03-deploy-rollback', 'rb-01-payment-webhook-500'] cited=['rb_03_deploy_rollback'] reasons=[]
  - missing: []
  - reply: `{"status": "answered", "steps": ["Read the diff of the current release against the previous one; configuration changes cause most post-deploy regressions."], "citations": [{"skill_id": "rb_03_deploy_rollback", "skill_version": "bf6996c53b45dcf0", "heading": "Triage (first 5 minutes)", "quote": "Read`

## Failure cases - s8

- **Q02** (answer_single) status=answered routed=['rb-01-payment-webhook-500', 'rb-04-api-latency-rate-limit'] cited=['rb_01_payment_webhook_500'] reasons=[]
  - missing: []
  - reply: `{"status": "answered", "steps": ["Read the dead-letter queue depth with `queue.dlq_depth`; above 100 means the consumer is stuck rather than merely slow."], "citations": [{"skill_id": "rb_01_payment_webhook_500", "skill_version": "83096a100c43539c", "heading": "Triage (first 5 minutes)", "quote": "R`

- **Q04** (answer_single) status=answered routed=['rb-03-deploy-rollback', 'rb-01-payment-webhook-500'] cited=['rb_03_deploy_rollback'] reasons=[]
  - missing: []
  - reply: `{"status": "answered", "steps": ["Match the error onset to the deployment timeline and confirm the running revision with `kubectl rollout history deployment/api -n prod`."], "citations": [{"skill_id": "rb_03_deploy_rollback", "skill_version": "bf6996c53b45dcf0", "heading": "Triage (first 5 minutes)"`

- **Q05** (answer_single) status=answered routed=['rb-03-deploy-rollback', 'rb-01-payment-webhook-500'] cited=['rb_03_deploy_rollback'] reasons=[]
  - missing: []
  - reply: `{"status": "answered", "steps": ["Read the diff of the current release against the previous one; configuration changes cause most post-deploy regressions."], "citations": [{"skill_id": "rb_03_deploy_rollback", "skill_version": "bf6996c53b45dcf0", "heading": "Triage (first 5 minutes)", "quote": "Read`

## Failure cases - s20

- **Q02** (answer_single) status=answered routed=['rb-01-payment-webhook-500', 'rb-04-api-latency-rate-limit'] cited=['rb_01_payment_webhook_500'] reasons=[]
  - missing: []
  - reply: `{"status": "answered", "steps": ["Read the dead-letter queue depth with `queue.dlq_depth`; above 100 means the consumer is stuck rather than merely slow."], "citations": [{"skill_id": "rb_01_payment_webhook_500", "skill_version": "83096a100c43539c", "heading": "Triage (first 5 minutes)", "quote": "R`

- **Q04** (answer_single) status=answered routed=['rb-03-deploy-rollback', 'rb-10-release-gate-canary'] cited=['rb_03_deploy_rollback'] reasons=[]
  - missing: []
  - reply: `{"status": "answered", "steps": ["Match the error onset to the deployment timeline and confirm the running revision with `kubectl rollout history deployment/api -n prod`."], "citations": [{"skill_id": "rb_03_deploy_rollback", "skill_version": "bf6996c53b45dcf0", "heading": "Triage (first 5 minutes)"`

- **Q05** (answer_single) status=answered routed=['rb-03-deploy-rollback', 'rb-01-payment-webhook-500'] cited=['rb_03_deploy_rollback'] reasons=[]
  - missing: []
  - reply: `{"status": "answered", "steps": ["Read the diff of the current release against the previous one; configuration changes cause most post-deploy regressions."], "citations": [{"skill_id": "rb_03_deploy_rollback", "skill_version": "bf6996c53b45dcf0", "heading": "Triage (first 5 minutes)", "quote": "Read`
