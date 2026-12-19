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

The email fails all major authentication checks (DMARC fail, SPF fail, DKIM missing) and exhibits classic phishing traits. The sender address mimics the legitimate Northwind Bank domain but uses a look‑alike domain, the Reply‑To header points to an unrelated domain, and the display name does not match the actual sending domain. Urgent language urges the recipient to verify the account within 24 hours and requests credentials. Links display a trusted‑looking URL but actually point to an IP address (198.51.100.23) over plain HTTP, a clear sign of malicious redirection.

## Message to send the staff member

> Do not click any links or reply to the message. Never provide credentials or one‑time codes in response to unsolicited emails. If you have already interacted, report it immediately to IT security.

## Analyst agent notes (model, before formatting)

> openminion: Verdict: phishing
> Confidence: high
> Summary: The email fails all major authentication checks (DMARC fail, SPF fail, DKIM missing) and exhibits classic phishing traits. The sender address mimics the legitimate Northwind Bank domain but uses a look‑alike domain, the Reply‑To header points to an unrelated domain, and the display name does not match the actual sending domain. Urgent language urges the recipient to verify the account within 24 hours and requests credentials. Links display a trusted‑looking URL but actually point to an IP address (198.51.100.23) over plain HTTP, a clear sign of malicious redirection.
> Key indicators:
> - DMARC authentication failed (Rule ID: DMARC_FAIL)
> - SPF authentication failed (Rule ID: SPF_FAIL)
> - DKIM signature missing (Rule ID: DKIM_MISSING)
> - Reply‑To header domain mismatch (Rule ID: REPLYTO_MISMATCH)
> - Spoofed display name with look‑alike domain (Rule ID: DISPLAY_NAME_SPOOF)
> - Sender domain is a look‑alike of the legitimate bank’s domain (Rule ID: DOMAIN_SPOOF)
> - Link text shows a legitimate host but actual URL points to an IP address (Rule ID: LINK_MISMATCH_IP)
> - Links use plain HTTP and lead to a login‑style page (Rule ID: UNSECURE_LINK)
> - Urgent, threatening language urging action within 24 hours (Rule ID: URGENT_THREAT)
> - Request for credentials or one‑time code (Rule ID: CRED_REQUEST)
> Recommended IT actions:
> 1. Block the sender domain and any associated IP addresses at the mail gateway.
> 2. Quarantine the email and notify the recipient not to interact with it.
> 3. Update phishing detection rules to flag similar look‑alike domains and mismatched Reply‑To headers.
> 4. Conduct a brief security awareness reminder to staff about credential‑phishing emails.
> 5. Log the incident in the security incident tracker for further analysis.
> Staff warning: Do not click any links or reply to the message. Never provide credentials or one‑time codes in response to unsolicited emails. If you have already interacted, report it immediately to IT security.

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

- **note** (medium): DMARC authentication failed (Rule ID: DMARC_FAIL)
- **note** (medium): SPF authentication failed (Rule ID: SPF_FAIL)
- **note** (medium): DKIM signature missing (Rule ID: DKIM_MISSING)
- **note** (medium): Reply‑To header domain mismatch (Rule ID: REPLYTO_MISMATCH)
- **note** (medium): Spoofed display name with look‑alike domain (Rule ID: DISPLAY_NAME_SPOOF)
- **note** (medium): Sender domain is a look‑alike of the legitimate bank’s domain (Rule ID: DOMAIN_SPOOF)
- **note** (medium): Link text shows a legitimate host but actual URL points to an IP address (Rule ID: LINK_MISMATCH_IP)
- **note** (medium): Links use plain HTTP and lead to a login‑style page (Rule ID: UNSECURE_LINK)
- **note** (medium): Urgent, threatening language urging action within 24 hours (Rule ID: URGENT_THREAT)
- **note** (medium): Request for credentials or one‑time code (Rule ID: CRED_REQUEST)

## Links (not opened)

| Shown as | Really goes to |
|---|---|
| https://www.northwindbank.example/secure-login | `http://198.51.100.23/nw/secure-login.php` |
| (bare link) | `https://www.northwindbank.example/secure-login` |

## Recommended actions

1. Block the sender domain and any associated IP addresses at the mail gateway.
2. Quarantine the email and notify the recipient not to interact with it.
3. Update phishing detection rules to flag similar look‑alike domains and mismatched Reply‑To headers.
4. Conduct a brief security awareness reminder to staff about credential‑phishing emails.
5. Log the incident in the security incident tracker for further analysis.

---

PhishCheck &middot; OpenMinion 0.1.27 &middot; provider `groq` &middot; model `openai/gpt-oss-120b` &middot; session `phishcheck-8a08e7882687-20261218185422` &middot; run `6be75f1c4c9c4d20b7c9340d25ec1724` &middot; 24.9s &middot; mode `agent` &middot; pipeline `two-stage` &middot; LLM calls 3 &middot; tool calls 1 &middot; tokens 10411
