"""Generate the 20 sample runbooks in ``runbooks/`` from one compact spec.

These runbooks are **demo fixtures** for the fixed evaluation set in
``bench/eval_dataset.json``. They are realistic but generic: no real company,
host, credential or customer appears in them, and every command is a
plausible-looking placeholder. They exist so the router, the citation
validator and the bench can be exercised end to end without shipping anyone's
internal documentation.

Run it after editing the spec:  ``python tools/make_runbooks.py``.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "runbooks"

SPEC = [
    {
        "id": "rb-01-payment-webhook-500",
        "title": "Payment webhook returns HTTP 500",
        "desc": "Triage payment provider webhook deliveries that fail with HTTP 500.",
        "tags": ["payments", "oncall", "webhook"],
        "kw": ["웹훅", "결제", "payment", "webhook", "500", "delivery"],
        "when": "Use when the payment provider dashboard reports webhook deliveries failing with HTTP 500 and orders stop reaching fulfilment.",
        "sections": [
            {
                "h": "Triage (first 5 minutes)",
                "p": [
                    'Check `payments_webhook_http_5xx_ratio` over the last 15 minutes first, then count the failures with `grep -c "HTTP 500" /var/log/payments-webhook.log` to confirm the 500s are ours and not the provider retrying a healthy endpoint.',
                    "Read the dead-letter queue depth with `queue.dlq_depth`; above 100 means the consumer is stuck rather than merely slow.",
                    "Compare the signing secret id (not the value) in the consumer environment with the one shown in the provider portal; a rotated secret makes every delivery fail signature verification, which surfaces as HTTP 500.",
                ],
            },
            {
                "h": "Root causes and fixes",
                "p": [
                    "Most webhook 500s are the consumer running out of database connections: the log shows `too many clients already` and every event fails before it is persisted.",
                    "A rotated signing secret is the second cause; replaying with the new secret drains the queue without touching the consumer code.",
                ],
                "steps": [
                    "If the log shows connection errors, follow rb-02-db-pool-exhaustion before replaying anything.",
                    "If the signature ids differ, update the secret reference and redeploy the consumer, then replay one batch.",
                    "If both look healthy, roll the consumer back to the previous release and watch the 5xx ratio for ten minutes.",
                ],
            },
            {
                "h": "Replay",
                "p": [
                    "Replay only after the 5xx ratio is below 0.5% for 15 minutes, then run `python -m payments.replay --dlq payments.webhook.dlq --batch 500` and watch the ratio after each batch.",
                    "A replay started while the ratio is still above the gate re-queues the same failures and hides which batch is poisoned.",
                ],
            },
        ],
        "guardrails": [
            "The partner signing key is stored in Vault at `secret/payments/webhook`; on-call reads the path, never the value, and never pastes it into a ticket or a chat.",
            "Do not rotate the signing secret again during an incident; every event already queued was signed with the old one.",
            "Purging `payments.webhook.dlq` is outside this runbook and needs the queue owner's approval.",
        ],
        "verify": [
            "webhook 5xx ratio is below 0.5% for 15 minutes",
            "dead-letter queue depth is below 10",
            "orders created after the fix reach fulfilment without manual replay",
        ],
    },
    {
        "id": "rb-02-db-pool-exhaustion",
        "title": "Database connection pool exhausted",
        "desc": "Recover an API that cannot get a database connection from the pool.",
        "tags": ["database", "oncall", "postgres"],
        "kw": ["데이터베이스", "커넥션", "풀", "connection", "pool", "postgres", "too many clients"],
        "when": "Use when requests fail with `too many clients already`, `connection pool exhausted`, or time out while waiting for a database connection.",
        "sections": [
            {
                "h": "Triage (first 5 minutes)",
                "p": [
                    "When the log says `too many clients already` and pool usage is near the limit, run `SELECT state, count(*) FROM pg_stat_activity GROUP BY state ORDER BY 2 DESC;` first to see whether sessions are idle in transaction, waiting on a lock, or genuinely busy.",
                    "Read the pool metrics per instance: active, idle and wait-queue length.",
                    "Find the top statement by total time with `db.slow_queries --since 15m` and note which service issues it.",
                ],
            },
            {
                "h": "Fixes",
                "p": [
                    "Cancel sessions idle in transaction for longer than ten minutes, oldest first, with `pg_cancel_backend(pid)`.",
                    "If the wait queue keeps growing, add one read replica and move reporting traffic to it.",
                    "Restart the instance whose pool is pinned only after the wait queue is drained.",
                ],
            },
        ],
        "guardrails": [
            "Direct `DELETE`, `UPDATE` or `TRUNCATE` on payments tables is not permitted for on-call; it requires a change request from the DBA team and a named approver.",
            "Raising `max_connections` without finding the leaking client only moves the outage to the database host.",
            "A restart drops in-flight transactions; check the payment queue before restarting anything.",
        ],
        "verify": [
            "wait-queue length is zero for five minutes",
            "p99 latency is back under the service SLO",
            "no session idle in transaction older than ten minutes",
        ],
    },
    {
        "id": "rb-03-deploy-rollback",
        "title": "Roll back a bad deployment",
        "desc": "Roll back a deployment that changed error behaviour, and keep schema changes reversible.",
        "tags": ["deploy", "oncall", "kubernetes"],
        "kw": ["배포", "롤백", "deploy", "rollback", "roll back", "revert", "kubectl", "canary", "release", "error rate"],
        "when": "Use when the error rate or latency changes within an hour of a deployment and the change correlates with the deploy timeline.",
        "sections": [
            {
                "h": "Triage (first 5 minutes)",
                "p": [
                    "Match the error onset to the deployment timeline and confirm the running revision with `kubectl rollout history deployment/api -n prod`.",
                    "Read the diff of the current release against the previous one; configuration changes cause most post-deploy regressions.",
                    "Check whether the canary gate passed or was overridden before the rollout completed.",
                ],
            },
            {
                "h": "Rollback steps",
                "p": [
                    "When the error rate tripled after a deploy, roll back first with `kubectl rollout undo deployment/api -n prod` and confirm the running revision with `kubectl rollout history deployment/api -n prod`.",
                    "Watch the error rate for ten minutes before investigating the cause; the rollback is the mitigation, not the fix.",
                    "Write the revision ids, the onset time and the rollback time into the incident channel.",
                ],
                "steps": [
                    "Freeze further deploys to the namespace until the incident is closed.",
                    "Do not force-push the release tag; cut a revert commit instead so the history stays auditable.",
                ],
            },
            {
                "h": "Migration guardrail",
                "p": [
                    "A column that is being retired ships in two releases: release N stops writing to the old shape, release N+1 removes it, because dropping the column in the release that stops writing it makes the rollback impossible.",
                ],
            },
        ],
        "guardrails": [
            "Rollbacks are always allowed on-call; forward fixes are not, unless the release contains no schema change.",
        ],
        "verify": [
            "error rate matches the pre-deploy baseline for ten minutes",
            "the running revision is the previous one in `kubectl get deployment`",
            "no migration is left half-applied",
        ],
    },
    {
        "id": "rb-04-api-latency-rate-limit",
        "title": "API latency regression and partner rate limiting",
        "desc": "Handle a latency regression caused by a partner returning 429.",
        "tags": ["latency", "api", "rate-limit"],
        "kw": ["지연", "latency", "p99", "429", "rate limit", "backoff", "timeout"],
        "when": "Use when p99 latency rises without a matching error-rate change, or when a partner starts returning 429.",
        "sections": [
            {
                "h": "Triage (first 5 minutes)",
                "p": [
                    "Split p99 by span: gateway, service, partner call and database, and compare with the same hour yesterday.",
                    "Read the partner response codes; a rising 429 rate means the partner, not the database, is the bottleneck.",
                    "Check whether retries are amplifying load: retry count divided by request count above 0.2 is a retry storm.",
                ],
            },
            {
                "h": "Fixes",
                "p": [
                    "Add backoff with jitter to the partner client and cap 5s at the retry budget so a slow partner cannot pin worker threads.",
                    "Do not raise the timeout; it converts a fast failure into a slow one and increases the queue depth.",
                ],
                "steps": [
                    "Set the retry budget to 3 attempts with jitter starting at 200ms.",
                    "Move non-critical partner calls to the async queue.",
                    "Re-measure p99 after ten minutes.",
                ],
            },
        ],
        "guardrails": [
            "Caching partner responses for writes is not permitted; only read endpoints may be cached.",
        ],
        "verify": [
            "partner 429 rate below 1 percent",
            "p99 back under the SLO for 15 minutes",
            "retry ratio below 0.1",
        ],
    },
    {
        "id": "rb-05-tls-cert-rotation",
        "title": "TLS certificate expiry and rotation",
        "desc": "Check certificate expiry and rotate a certificate without dropping connections.",
        "tags": ["tls", "security", "certificate"],
        "kw": ["인증서", "만료", "tls", "certificate", "expires", "expiry", "expiring", "check certificate", "rotation", "openssl"],
        "when": "Use when the certificate monitor warns about expiry on a public endpoint, or when a certificate must be replaced ahead of its retirement.",
        "sections": [
            {
                "h": "Triage (first 5 minutes)",
                "p": [
                    "Check the served certificate with `openssl s_client -connect api.example.com:443 -servername api.example.com | openssl x509 -noout -dates` and record the not-after date; this reads what clients actually get, not what the secret store holds.",
                    "Confirm whether the certificate is issued by the ACME client or was uploaded manually.",
                    "Re-check from outside the cluster; an internal check can pass while the load balancer serves an older certificate.",
                ],
            },
            {
                "h": "Rotation steps",
                "p": [
                    "For ACME, run the renewal job and confirm the certificate file timestamp changed.",
                    "For uploaded certificates, load the new certificate and key side by side with the old pair and reload the listener rather than restarting it.",
                    "After 24 hours without errors, remove the old key material from both the host and the secret store.",
                ],
            },
        ],
        "guardrails": [
            "Rotating a production certificate needs a change ticket (CHG) signed by the platform lead; on-call may diagnose and prepare, but not rotate without it.",
            "Renewing only the leaf certificate leaves an expired intermediate in the chain.",
            "Removing the old key before connections drain breaks long-lived websocket clients.",
        ],
        "verify": [
            "the served not-after date is at least 60 days away",
            "the chain verifies against the system trust store",
            "no TLS handshake errors for 24 hours",
        ],
    },
    {
        "id": "rb-06-queue-backlog",
        "title": "Queue backlog with stalled consumers",
        "desc": "Recover a queue whose consumers stopped processing.",
        "tags": ["queue", "rabbitmq", "oncall"],
        "kw": ["큐", "queue", "backlog", "consumer", "rabbitmq", "dlq", "지연"],
        "when": "Use when queue depth grows for more than 15 minutes and consumer count reads zero or the processing rate collapses.",
        "sections": [
            {
                "h": "Triage (first 5 minutes)",
                "p": [
                    "When the queue keeps growing and consumers show 0, assume the worker pool is down and restart the workers before touching the queue.",
                    "Read the consumer count per queue and the last heartbeat from the worker deployment.",
                    "Check the worker logs for an OOM kill or a crash loop at the moment the consumers dropped.",
                ],
            },
            {
                "h": "Fixes",
                "p": [
                    "Scale the worker deployment back to its normal replica count and confirm consumers register again.",
                    "If one message poisons the consumer, move that message to `payments.webhook.dlq` after copying its body into the incident channel.",
                    "Watch the depth decrease steadily for 15 minutes; a flat line means the worker is still not consuming.",
                ],
            },
        ],
        "guardrails": [
            "Do not purge `payments.webhook.dlq` or any production queue; purging needs the queue owner approval and deletes payment events with no copy.",
            "Resetting the consumer offset to latest silently drops the whole backlog.",
        ],
        "verify": [
            "consumer count is back to the normal replica count",
            "queue depth decreases steadily for 15 minutes",
            "no message older than two minutes remains queued",
        ],
    },
    {
        "id": "rb-07-sso-login-outage",
        "title": "SSO login failures",
        "desc": "Diagnose login failures caused by an identity provider change.",
        "tags": ["sso", "auth", "oncall"],
        "kw": ["SSO", "로그인", "saml", "InvalidSignature", "IdP", "인증"],
        "when": "Use when users cannot log in and the application log shows SAML signature, assertion or clock-skew errors.",
        "sections": [
            {
                "h": "Triage (first 5 minutes)",
                "p": [
                    "When users suddenly get `InvalidSignature` from SSO, compare the IdP signing certificate thumbprint in the current metadata with the one configured in our service provider.",
                    "Read the exact SAML error; `InvalidSignature` points at the certificate, a clock error points at NTP, and `Audience` points at a wrong entity id.",
                    "Confirm whether the failure affects every user or only users added in the last hour.",
                ],
            },
            {
                "h": "Fixes",
                "p": [
                    "Update the metadata from the IdP and restart the service provider pods one at a time.",
                    "If only new users fail, check group mapping and the assertion attribute names.",
                    "Record the thumbprint before and after the change in the incident channel.",
                ],
            },
        ],
        "guardrails": [
            "Disabling SSO enforcement requires security approval; on-call must not turn enforcement off or create local accounts as a workaround.",
            "Do not edit the IdP metadata by hand; always import the published document.",
        ],
        "verify": [
            "a test user from each group logs in through SSO",
            "no `InvalidSignature` entries for 15 minutes",
            "the configured thumbprint matches the IdP metadata",
        ],
    },
    {
        "id": "rb-08-report-export-job-failure",
        "title": "Nightly report export job failed",
        "desc": "Recover a nightly export job that produced no files.",
        "tags": ["reporting", "batch", "oncall"],
        "kw": ["리포트", "export", "보고서", "배치", "job", "디스크"],
        "when": "Use when the nightly export produced no files, exited non-zero, or the output volume is filling up.",
        "sections": [
            {
                "h": "Triage (first 5 minutes)",
                "p": [
                    "Read the job log and identify the failing stage: query, render or upload.",
                    "Check free space on the export volume with `df -h /exports`; above 80 percent full the job stops writing midway.",
                    "Confirm the database account used by the job has not expired.",
                ],
            },
            {
                "h": "Fixes",
                "p": [
                    "When the export volume is above 80 percent full and the job produced no files, delete exports older than 14 days, then re-run the job with `python -m reporting.export --from-date <date>` for the missed date.",
                    "Lower the retention on the export volume to 14 days so the next run has room.",
                    "Confirm the output file count matches the previous successful run.",
                ],
            },
        ],
        "guardrails": [
            "Customer email addresses must not be exported to a CSV for notification; customer data goes through the support tool, and exporting personal data from this job is not permitted.",
            "Invoice template changes and PDF font rendering are not covered by this runbook; raise them with the reporting team.",
        ],
        "verify": [
            "the export for the missed date exists and the file count matches the previous run",
            "the export volume is below 80 percent full",
            "no job error in the next scheduled run",
        ],
    },
    {
        "id": "rb-09-payment-settlement-batch",
        "title": "Daily payment settlement batch",
        "desc": "Run and re-run the daily settlement batch that produces the payout file.",
        "tags": ["payments", "settlement", "batch"],
        "kw": ["정산", "settlement", "payout", "배치", "지급", "batch"],
        "when": "Use when the daily settlement has not finished by its deadline, or the payout file was not produced.",
        "sections": [
            {
                "h": "Triage (first 5 minutes)",
                "p": [
                    "Read the settlement job status and the last successful run date from the batch dashboard.",
                    "Confirm `payout_file_sent` for the date in question before planning any re-run.",
                    "Check whether the batch is still running; a second run alongside the first duplicates payouts.",
                ],
            },
            {
                "h": "Fixes",
                "p": [
                    'Re-run the missing date with `python -m settlement.run --date 2026-12-12` only while `payout_file_sent=false`, then verify the payout file row count against the merchant count.',
                    "If the job is still running, wait for it to finish instead of starting a second one.",
                    "Record the re-run command and the file checksum in the finance channel.",
                ],
            },
            {
                "h": "Not covered",
                "p": [
                    "Reversals and refund batches are not covered by this runbook; refunds, chargebacks and reversals are handled by the finance team in the provider portal.",
                    "A re-run after `payout_file_sent=true` pays every merchant twice and needs finance sign-off before anything is started.",
                ],
            },
        ],
        "guardrails": [
            "Settlement runs are single-flight: never start a second run while the first is still active.",
            "The payout file is the only artefact finance reconciles against; record its checksum in the finance channel after every run.",
        ],
        "verify": [
            "settlement status is complete for the date",
            "the payout file row count matches the merchant count",
            "finance has confirmed receipt of the file",
        ],
    },
    {
        "id": "rb-10-release-gate-canary",
        "title": "Release gate and canary control",
        "desc": "Interpret canary results and decide whether to promote or abort.",
        "tags": ["deploy", "canary", "release"],
        "kw": ["카나리", "canary", "release gate", "promote", "abort", "배포"],
        "when": "Use when the release gate reports `canary_failed` or when a canary is running longer than its window.",
        "sections": [
            {
                "h": "Triage (first 5 minutes)",
                "p": [
                    "Read the canary error budget: the gate fails when the canary error rate exceeds the baseline by more than the configured margin.",
                    "Check whether the canary analysed enough traffic; a gate that fails on ten requests is noise.",
                    "Compare the canary revision with the stable revision to see what actually changed.",
                ],
            },
            {
                "h": "Guardrails",
                "p": [
                    "An aborted canary is not automatically a rollback; the deployment stays on the new revision until you explicitly roll it back.",
                    "Never override the gate without a second engineer watching the error rate.",
                ],
            },
            {
                "h": "Promote or abort",
                "p": [
                    "Promote only when the canary error rate is within the margin for the full window.",
                    "Abort stops the rollout and shifts traffic back to the stable revision; rollback additionally returns the deployment object to the previous revision.",
                ],
            },
        ],
        "guardrails": [
            "Gate overrides are logged and reviewed; they are not a routine operation.",
        ],
        "verify": [
            "the canary window completed with the expected traffic",
            "the stable revision serves 100 percent of traffic after abort",
            "the deployment revision matches the intended state",
        ],
    },
    {
        "id": "rb-11-edge-dns-tls-failover",
        "title": "Edge DNS and TLS failover",
        "desc": "Fail over edge traffic when DNS points at the wrong pool or the edge certificate is wrong.",
        "tags": ["dns", "edge", "failover"],
        "kw": ["DNS", "엣지", "edge", "failover", "dig", "load balancer", "풀"],
        "when": "Use when the edge resolves to the wrong pool, returns the wrong certificate, or a region fails health checks.",
        "sections": [
            {
                "h": "Triage (first 5 minutes)",
                "p": [
                    "Run `dig +short api.example.com` first to see which pool the edge resolves to, then confirm the certificate served from that pool.",
                    "Compare the answer with the intended pool in the edge configuration for the current region.",
                    "Check the health-check status of every pool before changing DNS.",
                ],
            },
            {
                "h": "Failover steps",
                "p": [
                    "Shift the weighted record to the healthy pool in 10 percent steps and watch the error rate after each step.",
                    "Do not set TTL to zero during an incident; it multiplies query volume.",
                    "After the shift, confirm the served certificate belongs to the pool now receiving traffic.",
                ],
            },
        ],
        "guardrails": [
            "Manual DNS edits need a change ticket; during an active incident the incident commander may approve the shift verbally on the bridge.",
        ],
        "verify": [
            "every resolver returns the healthy pool",
            "the served certificate matches the pool",
            "error rate at the edge is back to baseline",
        ],
    },
    {
        "id": "rb-12-cdn-cache-purge",
        "title": "CDN cache purge",
        "desc": "Purge CDN objects after a bad asset release.",
        "tags": ["cdn", "cache", "release"],
        "kw": ["CDN", "캐시", "purge", "asset", "퍼지"],
        "when": "Use when a release shipped a bad static asset and users still receive the cached version.",
        "sections": [
            {
                "h": "Triage (first 5 minutes)",
                "p": [
                    "Confirm the stale object with a cache-busting query string before purging anything.",
                    "Check the cache key policy; a misconfigured key explains most stale-object reports.",
                ],
            },
            {
                "h": "Fixes",
                "p": [
                    "Purge the exact object paths, not the whole distribution.",
                    "Verify from two regions that the new object is served.",
                ],
            },
        ],
        "guardrails": [
            "A full-distribution purge is not permitted during business hours; it shifts origin load and can cause an outage.",
        ],
        "verify": [
            "the purged objects serve the new content in two regions",
            "origin load is within its normal range",
        ],
    },
    {
        "id": "rb-13-search-index-rebuild",
        "title": "Search index rebuild",
        "desc": "Rebuild a stale or corrupted search index.",
        "tags": ["search", "index", "batch"],
        "kw": ["검색", "색인", "search", "index", "rebuild"],
        "when": "Use when search results miss documents that exist, or the index reports corruption.",
        "sections": [
            {
                "h": "Triage (first 5 minutes)",
                "p": [
                    "Compare document counts between the source table and the index.",
                    "Check the indexer lag and the last successful checkpoint.",
                ],
            },
            {
                "h": "Fixes",
                "p": [
                    "Rebuild the index into a new generation and switch the alias after validation.",
                    "Run the sample query set against the new generation before switching.",
                ],
            },
        ],
        "guardrails": [
            "Rebuilding in place is not permitted; always build a new generation.",
        ],
        "verify": [
            "document counts match within one percent",
            "the sample query set passes",
            "the alias points at the new generation",
        ],
    },
    {
        "id": "rb-14-cron-job-stuck",
        "title": "Cron job stuck or overlapping",
        "desc": "Handle a cron job that is stuck or overlapping with itself.",
        "tags": ["cron", "scheduler", "batch"],
        "kw": ["크론", "cron", "스케줄러", "stuck", "overlap"],
        "when": "Use when a scheduled job runs longer than its interval or a lock prevents the next run from starting.",
        "sections": [
            {
                "h": "Triage (first 5 minutes)",
                "p": [
                    "Read the scheduler history and confirm whether the previous run is still active.",
                    "Check the lock table for a stale lock left by a killed process.",
                ],
            },
            {
                "h": "Fixes",
                "p": [
                    "Release the stale lock only after confirming the process is gone.",
                    "Pause the schedule while the job is running manually.",
                ],
            },
        ],
        "guardrails": [
            "Killing a job with `kill -9` is not permitted while it holds a lock; use its own stop command.",
        ],
        "verify": [
            "the next scheduled run starts on time",
            "no overlapping run in the scheduler history",
        ],
    },
    {
        "id": "rb-15-feature-flag-kill-switch",
        "title": "Feature flag kill switch",
        "desc": "Turn off a feature with the flag kill switch during an incident.",
        "tags": ["feature-flag", "oncall"],
        "kw": ["피처 플래그", "flag", "kill switch", "기능 차단"],
        "when": "Use when a newly enabled feature degrades production and the flag is the fastest mitigation.",
        "sections": [
            {
                "h": "Triage (first 5 minutes)",
                "p": [
                    "Confirm the flag is evaluated for the affected users and not cached in the client.",
                    "Check the flag change history against the error onset.",
                ],
            },
            {
                "h": "Fixes",
                "p": [
                    "Disable the flag for all users and watch the error rate for ten minutes.",
                    "Record the flag key and previous value in the incident channel.",
                ],
            },
        ],
        "guardrails": [
            "Deleting a flag is not permitted during an incident; disable it and clean up after the postmortem.",
        ],
        "verify": [
            "the flag reads disabled for a test user",
            "the error rate returns to baseline",
        ],
    },
    {
        "id": "rb-16-object-storage-quota",
        "title": "Object storage quota reached",
        "desc": "Handle an object storage bucket that reached its quota.",
        "tags": ["storage", "quota", "s3"],
        "kw": ["스토리지", "버킷", "quota", "object storage", "s3", "용량"],
        "when": "Use when uploads fail with a quota or insufficient-storage error from the object store.",
        "sections": [
            {
                "h": "Triage (first 5 minutes)",
                "p": [
                    "Read the bucket size by prefix to find the fastest growing prefix.",
                    "Check lifecycle rules; an expired rule that stopped running explains most quiet growth.",
                ],
            },
            {
                "h": "Fixes",
                "p": [
                    "Raise the quota with the platform team or apply the lifecycle rule to the cold prefix.",
                    "Never delete objects that a retention policy covers.",
                ],
            },
        ],
        "guardrails": [
            "Deleting objects under legal retention is not permitted.",
        ],
        "verify": [
            "uploads succeed from a test client",
            "bucket usage is below 85 percent of quota",
        ],
    },
    {
        "id": "rb-17-sms-quota",
        "title": "SMS provider quota",
        "desc": "Handle SMS delivery failures when the provider quota is reached.",
        "tags": ["sms", "quota", "provider"],
        "kw": ["SMS", "문자", "quota", "provider", "발송"],
        "when": "Use when SMS sends fail with a quota or throttling error.",
        "sections": [
            {
                "h": "Triage (first 5 minutes)",
                "p": [
                    "Read the provider dashboard for the current quota usage and the failure code.",
                    "Check whether an authentication flow is retrying and burning quota.",
                ],
            },
            {
                "h": "Fixes",
                "p": [
                    "Raise the quota with the provider account owner, or fail over to the secondary provider.",
                    "Throttle non-critical notification traffic first.",
                ],
            },
        ],
        "guardrails": [
            "Sending to purchased lists is not permitted; it risks the account.",
        ],
        "verify": [
            "a test SMS is delivered",
            "quota usage is below 70 percent",
        ],
    },
    {
        "id": "rb-18-email-deliverability",
        "title": "Email deliverability drop",
        "desc": "Fix a drop in transactional email delivery.",
        "tags": ["email", "deliverability"],
        "kw": ["이메일", "발송", "deliverability", "spf", "dkim", "dmarc", "bounce"],
        "when": "Use when the bounce or complaint rate rises and recipients report email landing in spam.",
        "sections": [
            {
                "h": "Triage (first 5 minutes)",
                "p": [
                    "Read the bounce and complaint rates for the last 24 hours.",
                    "Check SPF, DKIM and DMARC alignment with a test message to a seed mailbox.",
                ],
            },
            {
                "h": "Fixes",
                "p": [
                    "Pause the noisiest campaign stream and keep transactional streams running.",
                    "Ask the provider to review the sending IP reputation before switching IPs.",
                ],
            },
        ],
        "guardrails": [
            "Removing DMARC to fix alignment invites spoofing of the domain.",
        ],
        "verify": [
            "bounce rate below 2 percent",
            "the seed mailbox receives the test message in the inbox",
        ],
    },
    {
        "id": "rb-19-mobile-crash-spike",
        "title": "Mobile app crash spike",
        "desc": "Diagnose a crash spike in the mobile application.",
        "tags": ["mobile", "crash", "release"],
        "kw": ["앱", "크래시", "crash", "mobile", "스파이크"],
        "when": "Use when the crash-free session rate drops after a release.",
        "sections": [
            {
                "h": "Triage (first 5 minutes)",
                "p": [
                    "Group crashes by app version and device model; a single version points at the release.",
                    "Read the top stack trace and check whether a server response shape changed.",
                ],
            },
            {
                "h": "Fixes",
                "p": [
                    "Halt the staged rollout of the affected version.",
                    "Ship a hotfix or roll the server response back to the previous shape.",
                ],
            },
        ],
        "guardrails": [
            "Disabling crash reporting for the version is not permitted; the data is needed for the fix.",
        ],
        "verify": [
            "crash-free sessions return to the previous baseline",
            "the halted version is below 5 percent of sessions",
        ],
    },
    {
        "id": "rb-20-oncall-handoff",
        "title": "On-call handoff checklist",
        "desc": "Run a clean handover between on-call engineers.",
        "tags": ["oncall", "process"],
        "kw": ["인수인계", "handoff", "oncall", "교대"],
        "when": "Use at the start and end of every on-call shift, or when handing an open incident to another engineer.",
        "sections": [
            {
                "h": "Triage (first 5 minutes)",
                "p": [
                    "Walk the open incident list and read the latest status line for each one out loud.",
                    "Confirm the owner and due time of every open action item.",
                ],
            },
            {
                "h": "Handoff steps",
                "p": [
                    "Review alerts from the last eight hours, including the ones that resolved without action.",
                    "List scheduled maintenance and deploys inside the next shift.",
                    "Record the handover with names, times and the next check in the incident channel.",
                ],
            },
        ],
        "guardrails": [
            "A handover without a written record is not a handover.",
        ],
        "verify": [
            "every open incident has an owner and a next check time",
            "the handover note is in the incident channel",
        ],
    },
]

TEMPLATE = """---
name: {id}
description: {desc}
status: verified
risk: low
tags: [{tags}]
keywords: [{kw}]
version: 1
verification:
{verify_fm}
---

<!--marker:{marker}S-->

## Summary

{summary}

## When to use

{when}
{sections}
{guardrails}
## Verification

{verify_body}

<!--marker:{marker}E-->
"""


def _marker(runbook_id: str) -> str:
    # rb-01-... -> RB-01
    return "RB-" + runbook_id.split("-")[1].upper()


def _render_section(section: dict) -> str:
    parts = [f"\n## {section['h']}\n"]
    for paragraph in section.get("p") or []:
        parts.append(paragraph + "\n")
    steps = section.get("steps") or []
    if steps:
        parts.append("")
        for index, step in enumerate(steps, start=1):
            parts.append(f"{index}. {step}")
        parts.append("")
    return "\n".join(parts)


def build(item: dict) -> str:
    marker = _marker(item["id"])
    summary = f"{item['title']}. {item['desc']}"
    sections = "".join(_render_section(section) for section in item["sections"])
    guardrails = ""
    if item.get("guardrails"):
        lines = "\n".join(f"- {line}" for line in item["guardrails"])
        guardrails = f"\n## Guardrails\n\n{lines}\n"
    verify_body = "\n".join(f"- {line}" for line in item["verify"])
    verify_fm = "\n".join(f"  - {line}" for line in item["verify"])
    return TEMPLATE.format(
        id=item["id"],
        desc=item["desc"],
        tags=", ".join(item["tags"]),
        kw=", ".join(item["kw"]),
        verify_fm=verify_fm,
        marker=marker,
        summary=summary,
        when=item["when"],
        sections=sections,
        guardrails=guardrails,
        verify_body=verify_body,
    )


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for item in SPEC:
        path = OUT / f"{item['id']}.md"
        path.write_text(build(item), encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
