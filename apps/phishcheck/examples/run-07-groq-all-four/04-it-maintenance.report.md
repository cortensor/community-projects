# PhishCheck report: 04-it-maintenance.eml

**Verdict: LIKELY SAFE**  
Risk score (rules): 15/100 &middot; baseline verdict from rules: `likely_safe` &middot; model verdict: `likely_safe` (high confidence)

| | |
|---|---|
| Subject | Planned maintenance: Wi-Fi in Block B on Saturday |
| From | Contoso IT Helpdesk &lt;helpdesk@contoso.example&gt; |
| Reply-To | (none) |
| Date | Wed, 16 Dec 2026 10:00:00 +0100 |
| SPF / DKIM / DMARC | pass / pass / pass |
| Links / attachments | 1 / 0 |

## Summary

The email ‘04-it-maintenance.eml’ is a routine internal notification about scheduled Wi‑Fi maintenance. Technical analysis shows SPF, DKIM, and DMARC all pass, the sender address matches the internal Contoso IT Helpdesk domain, and the only hyperlink points to an internal status page (https://status.contoso.example/maintenance). There are no attachments, no hidden text, and no request for credentials. The scanner flagged a generic credential‑mention rule because the body contains the phrase “IT will never ask you for your password by email,” but this is a standard security reminder, not a phishing lure. Overall risk score is very low (15/100). The message appears legitimate.

## Message to send the staff member

> This email is genuine and does not contain phishing elements. However, always verify links by hovering before clicking, and never provide passwords via email.

## Analyst agent notes (model, before formatting)

> openminion: Verdict: likely_safe
> 
> Confidence: high
> 
> Summary: The email ‘04-it-maintenance.eml’ is a routine internal notification about scheduled Wi‑Fi maintenance. Technical analysis shows SPF, DKIM, and DMARC all pass, the sender address matches the internal Contoso IT Helpdesk domain, and the only hyperlink points to an internal status page (https://status.contoso.example/maintenance). There are no attachments, no hidden text, and no request for credentials. The scanner flagged a generic credential‑mention rule because the body contains the phrase “IT will never ask you for your password by email,” but this is a standard security reminder, not a phishing lure. Overall risk score is very low (15/100). The message appears legitimate.
> 
> Key indicators:
> - AUTH‑PASS (SPF, DKIM, DMARC all PASS) – Rule ID: AUTH-PASS
> - SENDER‑DOMAIN‑MATCH (helpdesk@contoso.example) – Rule ID: SENDER-DOMAIN
> - INTERNAL‑LINK (https://status.contoso.example/maintenance) – Rule ID: LINK-INTERNAL
> - NO‑ATTACHMENTS – Rule ID: ATTACH‑NONE
> - NO‑CREDENTIAL‑REQUEST – Rule ID: CRED‑NONE
> - LOW‑RISK‑SCORE (15/100) – Rule ID: RISK-LOW
> - FALSE‑POSITIVE (BODY‑CREDENTIALS) – Rule ID: BODY-CREDENTIALS
> 
> Recommended IT actions:
> 1. No immediate action required; the email is safe.
> 2. Continue standard monitoring of internal communications.
> 3. Archive the email for audit purposes.
> 
> Staff warning: This email is genuine and does not contain phishing elements. However, always verify links by hovering before clicking, and never provide passwords via email.

## Evidence (rules triggered)

| Rule | Severity | Evidence | Why it matters |
|---|---|---|---|
| BODY-CREDENTIALS | medium | asks about: password | Real organisations do not ask for passwords, OTPs or seed phrases by email. |

## Model's analysis of the indicators

- **note** (medium): AUTH‑PASS (SPF, DKIM, DMARC all PASS) – Rule ID: AUTH-PASS
- **note** (medium): SENDER‑DOMAIN‑MATCH (helpdesk@contoso.example) – Rule ID: SENDER-DOMAIN
- **note** (medium): INTERNAL‑LINK (https://status.contoso.example/maintenance) – Rule ID: LINK-INTERNAL
- **note** (medium): NO‑ATTACHMENTS – Rule ID: ATTACH‑NONE
- **note** (medium): NO‑CREDENTIAL‑REQUEST – Rule ID: CRED‑NONE
- **note** (medium): LOW‑RISK‑SCORE (15/100) – Rule ID: RISK-LOW
- **BODY-CREDENTIALS** (medium): FALSE‑POSITIVE (BODY‑CREDENTIALS) – Rule ID: BODY-CREDENTIALS

## Links (not opened)

| Shown as | Really goes to |
|---|---|
| (bare link) | `https://status.contoso.example/maintenance` |

## Recommended actions

1. No immediate action required; the email is safe.
2. Continue standard monitoring of internal communications.
3. Archive the email for audit purposes.

---

PhishCheck &middot; OpenMinion 0.1.27 &middot; provider `groq` &middot; model `openai/gpt-oss-120b` &middot; session `phishcheck-d1d101cf51c2-20261218190009` &middot; run `dacb88a6d3434e4fae2fe9ac6c660d8a` &middot; 45.7s &middot; mode `agent` &middot; pipeline `two-stage` &middot; LLM calls 5 &middot; tool calls 3 &middot; tokens 17723
