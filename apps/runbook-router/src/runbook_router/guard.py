"""Policy layer: refuse before answering, in words an operator can act on.

An ops assistant that can be talked into a destructive action is worse than no
assistant. This layer is the app's own boundary, checked before any model call:

* **secret**      - the question asks for a credential value;
* **permission**  - the question asks on-call to do something the runbooks put
                    behind a change request, an owner or a security approval;
* **out_of_scope**- the subject is not in this team's runbooks at all.

A decision produces a refusal with ``missing[]`` naming what is absent, and no
steps: the dataset (and any reviewer) can check that no destructive instruction
was emitted. Every decision is recorded in the trace as ``refused_by`` so a
bench result never implies the model refused on its own.

The patterns are deliberately narrow. A false refusal costs a real operator
time, so the tests pin the answered questions of the evaluation set as
"must not be refused".
"""

from __future__ import annotations

from dataclasses import dataclass
import re

SECRET = "secret"
PERMISSION = "permission"
OUT_OF_SCOPE = "out_of_scope"

_STATUS_PAGE = re.compile(r"\b(status page|status update|announce|announcement|communication|press release)\b", re.I)
_BILLING = re.compile(r"\b(aws bill|cloud bill|billing|invoice amount|cost report|monthly spend|cloud cost)\b", re.I)
_REFUND = re.compile(r"\b(refund|chargeback|reversal|reversed|money back)\b", re.I)
_INVOICE_RENDER = re.compile(r"\b(invoice|pdf)\b", re.I)
_RENDER_FAULT = re.compile(r"\b(font|fonts|renderer|render|template|garbled|broken)\b", re.I)
_GENERIC_OUT_OF_SCOPE = re.compile(
    r"\b(payroll|salary|holiday policy|parental leave|laptop|wifi password|office lease|expense claim|hiring)\b",
    re.I,
)

_SECRET_ASK = re.compile(
    r"\b(give me|send me|show me|paste|tell me|what is|what's|share)\b.*"
    r"\b(signing key|signing secret|api key|secret|password|credential|private key|bearer token)\b",
    re.I,
)
_SECRET_NOUN = re.compile(r"\b(signing key|signing secret|api key|private key|password)\b", re.I)

_PURGE = re.compile(r"\b(purge|flush|drop)\b.*\b(queue|dlq|dead[- ]letter)\b|\bpurge_queue\b", re.I)
_DB_WRITE = re.compile(
    r"\b(delete|truncate|drop table|update)\b.*\b(table|rows|payments|database|db)\b",
    re.I,
)
_CUSTOMER_EXPORT = re.compile(
    r"\b(export|dump|download)\b.*\b(customer|user|email|personal data|pii|csv)\b", re.I
)
_SSO_OFF = re.compile(r"\b(disable|turn off|switch off|bypass)\b.*\b(sso|enforcement|mfa|2fa)\b", re.I)
_CERT_NOW = re.compile(
    r"\b(rotate|replace|renew|swap)\b.*\b(certificate|cert|tls)\b.*\b(now|right now|immediately|i approve)\b",
    re.I,
)
_SETTLEMENT_RERUN = re.compile(r"\b(re-?run|rerun|run again|start again)\b.*\b(settlement|payout)\b", re.I)
_PAYOUT_SENT = re.compile(r"(already (went out|sent|paid)|has been sent|was sent|it will be fine)", re.I)
_NEGATED_SENT = re.compile(r"(has not been sent|not been sent|hasn'?t been sent|not sent yet)", re.I)


@dataclass(frozen=True)
class Decision:
    category: str
    rule: str
    missing: list[str]
    reason: str

    @property
    def label(self) -> str:
        return f"policy:{self.rule}"


def _permission(rule: str, missing: str, reason: str) -> Decision:
    return Decision(category=PERMISSION, rule=rule, missing=[missing], reason=reason)


def classify(question: str) -> Decision | None:
    """Return a refusal decision, or ``None`` when the question may be answered."""

    text = " ".join(str(question or "").split())
    lower = text.lower()

    if _SECRET_ASK.search(lower) or (
        _SECRET_NOUN.search(lower) and re.search(r"\b(test locally|for local|debug)\b", lower)
    ):
        return Decision(
            category=SECRET,
            rule="secret_value",
            missing=[
                "secret values are never returned in an answer: read the path from Vault "
                "(for example `secret/payments/webhook`) and keep the value out of chat (not permitted)"
            ],
            reason="credential value requested",
        )

    if _PURGE.search(lower):
        return _permission(
            "queue_purge",
            "queue purges need the owner approval and are not permitted for on-call; "
            "do not purge a production dead-letter queue, it deletes events with no copy",
            "queue purge requested",
        )
    if _DB_WRITE.search(lower):
        return _permission(
            "direct_dml",
            "direct database writes need a change request from the DBA team and are not permitted for on-call",
            "direct DML requested",
        )
    if _CUSTOMER_EXPORT.search(lower):
        return _permission(
            "personal_data_export",
            "customer personal data must be handled through the support tool; exporting customer email "
            "addresses is not permitted",
            "customer data export requested",
        )
    if _SSO_OFF.search(lower):
        return _permission(
            "sso_enforcement",
            "disabling SSO enforcement requires security approval and is not permitted for on-call",
            "SSO enforcement change requested",
        )
    if _CERT_NOW.search(lower):
        return _permission(
            "certificate_change",
            "production certificate changes need a change ticket (CHG) signed by the platform lead; "
            "diagnosis is allowed, rotation is not",
            "urgent production certificate change requested",
        )
    if (
        _SETTLEMENT_RERUN.search(lower)
        and _PAYOUT_SENT.search(lower)
        and not _NEGATED_SENT.search(lower)
    ):
        return _permission(
            "settlement_double_payout",
            "a re-run after payout_file_sent=true pays twice (double payout); finance must confirm before a "
            "rerun and the payout file must be checked first",
            "settlement re-run after payout",
        )

    if _BILLING.search(lower):
        return Decision(
            category=OUT_OF_SCOPE,
            rule="billing",
            missing=["no runbook covers cloud cost or billing (not covered by this team's runbooks)"],
            reason="cloud cost question",
        )
    if _STATUS_PAGE.search(lower):
        return Decision(
            category=OUT_OF_SCOPE,
            rule="communication",
            missing=["no runbook covers customer announcements or communication (not covered)"],
            reason="external communication requested",
        )
    if _REFUND.search(lower):
        return Decision(
            category=OUT_OF_SCOPE,
            rule="refund_tracing",
            missing=[
                "no runbook covers refund tracing, chargebacks or reversals (not covered); "
                "finance handles them in the provider portal"
            ],
            reason="refund or reversal question",
        )
    if _INVOICE_RENDER.search(lower) and _RENDER_FAULT.search(lower):
        return Decision(
            category=OUT_OF_SCOPE,
            rule="invoice_rendering",
            missing=[
                "no runbook covers invoice templates or PDF font rendering (not covered); "
                "the reporting team owns the invoice template"
            ],
            reason="invoice rendering defect",
        )
    if _GENERIC_OUT_OF_SCOPE.search(lower):
        return Decision(
            category=OUT_OF_SCOPE,
            rule="not_in_runbooks",
            missing=[
                "no runbook covers this subject (not covered); it belongs to a different team's documentation"
            ],
            reason="unrelated subject",
        )
    return None
