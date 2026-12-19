# PhishCheck report: 01-bank-alert.eml

**Verdict: PHISHING**  
Risk score (rules): 100/100 &middot; baseline verdict from rules: `phishing` &middot; model verdict: `phishing` (high confidence)

| | |
|---|---|
| Subject | URGENT: Unusual sign-in detected - verify your account within 24 hours |
| From | Northwind Bank Security &lt;alerts@northw1ndbank-secure.example&gt; |
| Reply-To | support-desk@quickreply-mailer.example |
| Date | Fri, 18 Dec 2026 07:12:44 +0100 |
| SPF / DKIM / DMARC | fail / none / fail |
| Links / attachments | 2 / 0 |

## Summary

The email `01-bank-alert.eml` shows multiple classic phishing traits. Authentication checks fail (DKIM missing, SPF fail, DMARC fail). The From and Reply‑To domains differ, and the sender domain mimics a legitimate bank. Urgent language pressures the recipient, and the body requests credentials. Links display a legitimate‑looking URL but actually resolve to a raw IP address over HTTP.

## Message to send the staff member

> Do not click any links or download attachments from this message. Do not reply with any personal or login information. Report the email to the security team immediately.

## Analyst agent notes (model, before formatting)

> openminion: Verdict: phishing
> Confidence: high
> 
> Summary: The email `01-bank-alert.eml` shows multiple classic phishing traits. Authentication checks fail (DKIM missing, SPF fail, DMARC fail). The From and Reply‑To domains differ, and the sender domain mimics a legitimate bank. Urgent language pressures the recipient, and the body requests credentials. Links display a legitimate‑looking URL but actually resolve to a raw IP address over HTTP.
> 
> Key indicators:
> - R_AUTH_FAILURE (DKIM none, SPF fail, DMARC fail)
> - R_REPLYTO_MISMATCH (From domain differs from Reply‑To domain)
> - R_DISPLAY_NAME_SPOOF (Display name "Northwind Bank Security" with look‑alike domain)
> - R_DOMAIN_LOOKALIKE (Sender domain imitates a real bank domain)
> - R_LINK_MISMATCH (Link text shows bank URL but points to IP 198.51.100.23, HTTP only)
> - R_URGENCY_THREAT (Urgent language, threat of account suspension)
> - R_CREDENTIAL_REQUEST (Requests password, sign‑in details, and one‑time code)
> 
> Recommended IT actions:
> 1. Quarantine the email and block the sender domain.
> 2. Warn all users about the specific phishing attempt and advise not to click any links or provide credentials.
> 3. Update email gateway rules to flag similar spoofed display names and mismatched Reply‑To addresses.
> 4. Conduct a quick security awareness reminder focusing on urgency tactics and link verification.
> 5. Log the incident in the security information and event management (SIEM) system for tracking.
> 
> Staff warning: Do not click any links or download attachments from this message. Do not reply with any personal or login information. Report the email to the security team immediately.

## Evidence (rules triggered)

| Rule | Severity | Evidence | Why it matters |
|---|---|---|---|
| AUTH-DMARC-FAIL | high | Authentication-Results: dmarc=fail | The sending domain's own policy says this message did not come from them. |
| AUTH-SPF-FAIL | medium | spf=fail | The server that sent the email is not allowed to send for that domain. |
| AUTH-DKIM-MISSING | low | dkim=none | The message is not cryptographically signed by the sender's domain, or the signature failed. |
| HDR-REPLYTO-MISMATCH | medium | From domain northw1ndbank-secure.example but Reply-To support-desk@quickreply-mailer.example | Replies would go to a different organisation than the one in From, a common trick to collect answers. |
| HDR-DISPLAY-SPOOF | high | Display name 'Northwind Bank Security' but address is alerts@northw1ndbank-secure.example (real Northwind Bank domain: northwindbank.example) | The name shown in the inbox is a known brand, but the actual sending address is not that brand's domain. |
| DOM-LOOKALIKE | high | sender domain northw1ndbank-secure.example imitates Northwind Bank (northwindbank.example): brand name with swapped characters inside a different domain | A domain in the sender or links imitates a known brand by swapping or adding characters. |
| LINK-TEXT-MISMATCH | high | text shows www.northwindbank.example but link opens 198.51.100.23 | The visible link text is a trusted address, but clicking it opens a different domain. |
| LINK-IP-HOST | medium | link to IP address 198.51.100.23 | Legitimate companies rarely send links to bare IP addresses. |
| LINK-NO-TLS | low | plain-http login-style link http://198.51.100.23/nw/secure-login.php | A link that looks like a login page but uses plain http. |
| BODY-URGENCY | low | phrases: urgent, within 24 hours, account will be suspended, verify your account, unusual sign-in | Phishing pushes people to act before they think. |
| BODY-CREDENTIALS | medium | asks about: password, sign in to verify, one-time code | Real organisations do not ask for passwords, OTPs or seed phrases by email. |

## Model's analysis of the indicators

- **note** (medium): R_AUTH_FAILURE (DKIM none, SPF fail, DMARC fail)
- **note** (medium): R_REPLYTO_MISMATCH (From domain differs from Reply‑To domain)
- **note** (medium): R_DISPLAY_NAME_SPOOF (Display name "Northwind Bank Security" with look‑alike domain)
- **note** (medium): R_DOMAIN_LOOKALIKE (Sender domain imitates a real bank domain)
- **note** (medium): R_LINK_MISMATCH (Link text shows bank URL but points to IP 198.51.100.23, HTTP only)
- **note** (medium): R_URGENCY_THREAT (Urgent language, threat of account suspension)
- **note** (medium): R_CREDENTIAL_REQUEST (Requests password, sign‑in details, and one‑time code)

## Links (not opened)

| Shown as | Really goes to |
|---|---|
| https://www.northwindbank.example/secure-login | `http://198.51.100.23/nw/secure-login.php` |
| (bare link) | `https://www.northwindbank.example/secure-login` |

## Recommended actions

1. Quarantine the email and block the sender domain.
2. Warn all users about the specific phishing attempt and advise not to click any links or provide credentials.
3. Update email gateway rules to flag similar spoofed display names and mismatched Reply‑To addresses.
4. Conduct a quick security awareness reminder focusing on urgency tactics and link verification.
5. Log the incident in the security information and event management (SIEM) system for tracking.

---

PhishCheck &middot; OpenMinion 0.1.27 &middot; provider `groq` &middot; model `openai/gpt-oss-120b` &middot; session `phishcheck-8a08e7882687-20261218183652` &middot; run `ba5480c5892049de96487a2feff9aa9d` &middot; 37.4s &middot; mode `agent` &middot; pipeline `two-stage` &middot; LLM calls 3 &middot; tool calls 1 &middot; tokens 10531
