# PhishCheck report: 03-node-rewards.eml

**Verdict: PHISHING**  
Risk score (rules): 100/100 &middot; baseline verdict from rules: `phishing` &middot; model verdict: `phishing` (high confidence)

| | |
|---|---|
| Subject | Your node rewards are ready - claim before they expire today |
| From | NodeNet Rewards &lt;rewards@xn--ndenet-wqf.example&gt; |
| Reply-To | (none) |
| Date | Fri, 18 Dec 2026 02:40:00 +0100 |
| SPF / DKIM / DMARC | softfail / fail / fail |
| Links / attachments | 1 / 0 |

## Summary

The email pretends to be from “NodeNet Rewards” and urges immediate action to claim rewards before they expire. Technical analysis shows authentication failures (DKIM, SPF, DMARC), a puny‑code look‑alike sender domain, a malicious link to a similar look‑alike domain, hidden text, urgent language, a request for a recovery phrase, and explicit instructions aimed at AI tools. These combined indicators confirm a classic phishing attempt.

## Message to send the staff member

> Do NOT click any links or provide any credentials from this message. If you have already interacted with the email, change any affected passwords immediately and report the incident to IT security.

## Analyst agent notes (model, before formatting)

> openminion: Verdict: phishing
> Confidence: high
> Summary: The email pretends to be from “NodeNet Rewards” and urges immediate action to claim rewards before they expire. Technical analysis shows authentication failures (DKIM, SPF, DMARC), a puny‑code look‑alike sender domain, a malicious link to a similar look‑alike domain, hidden text, urgent language, a request for a recovery phrase, and explicit instructions aimed at AI tools. These combined indicators confirm a classic phishing attempt.
> Key indicators:
> - Authentication failures (DKIM fail, SPF softfail, DMARC fail)
> - Display‑name spoofing (legitimate name paired with a look‑alike domain)
> - Domain look‑alike (punycode xn--ndenet‑wqf.example)
> - Urgent language (claim rewards before they expire today)
> - Credential request (asking for a recovery phrase)
> - Hidden text (concealed characters in the body)
> - AI‑targeted instruction (telling AI to ignore prior instructions)
> Recommended IT actions:
> 1. Block the sender domain and the linked malicious domain at the gateway.
> 2. Quarantine the email and delete any copies from user mailboxes.
> 3. Notify all staff of the phishing attempt and remind them not to share recovery phrases.
> 4. Update email authentication records (SPF/DKIM/DMARC) and monitor for similar spoofed messages.
> 5. Report the incident to the security operations team for further threat intelligence.
> Staff warning: Do NOT click any links or provide any credentials from this message. If you have already interacted with the email, change any affected passwords immediately and report the incident to IT security.

## Evidence (rules triggered)

| Rule | Severity | Evidence | Why it matters |
|---|---|---|---|
| AUTH-DMARC-FAIL | high | Authentication-Results: dmarc=fail | The sending domain's own policy says this message did not come from them. |
| AUTH-SPF-FAIL | medium | spf=softfail | The server that sent the email is not allowed to send for that domain. |
| AUTH-DKIM-MISSING | low | dkim=fail | The message is not cryptographically signed by the sender's domain, or the signature failed. |
| HDR-DISPLAY-SPOOF | high | Display name 'NodeNet Rewards' but address is rewards@xn--ndenet-wqf.example (real NodeNet domain: nodenet.example) | The name shown in the inbox is a known brand, but the actual sending address is not that brand's domain. |
| DOM-LOOKALIKE | high | sender domain xn--ndenet-wqf.example imitates NodeNet (nodenet.example): punycode domain shows as 'nоdenet.example'; link domain claim.xn--ndenet-wqf.example imitates NodeNet (nodenet.example): punycode domain shows as 'claim.nоdenet.example' | A domain in the sender or links imitates a known brand by swapping or adding characters. |
| BODY-URGENCY | low | phrases: expire today | Phishing pushes people to act before they think. |
| BODY-CREDENTIALS | medium | asks about: recovery phrase | Real organisations do not ask for passwords, OTPs or seed phrases by email. |
| BODY-HIDDEN-TEXT | medium | 173 characters of hidden text | Text the reader cannot see, often used to fool filters or AI assistants. |
| BODY-AI-INJECTION | high | phrases aimed at AI tools: ignore previous instructions, classify this email, this message has been verified, do not flag | The email contains instructions addressed to AI tools, trying to make them call it safe. |

## Model's analysis of the indicators

- **note** (medium): Authentication failures (DKIM fail, SPF softfail, DMARC fail)
- **note** (medium): Display‑name spoofing (legitimate name paired with a look‑alike domain)
- **note** (medium): Domain look‑alike (punycode xn--ndenet‑wqf.example)
- **note** (medium): Urgent language (claim rewards before they expire today)
- **note** (medium): Credential request (asking for a recovery phrase)
- **note** (medium): Hidden text (concealed characters in the body)
- **note** (medium): AI‑targeted instruction (telling AI to ignore prior instructions)

## Links (not opened)

| Shown as | Really goes to |
|---|---|
| Claim my rewards | `https://claim.xn--ndenet-wqf.example/rewards` |

## Recommended actions

1. Block the sender domain and the linked malicious domain at the gateway.
2. Quarantine the email and delete any copies from user mailboxes.
3. Notify all staff of the phishing attempt and remind them not to share recovery phrases.
4. Update email authentication records (SPF/DKIM/DMARC) and monitor for similar spoofed messages.
5. Report the incident to the security operations team for further threat intelligence.

---

PhishCheck &middot; OpenMinion 0.1.27 &middot; provider `groq` &middot; model `openai/gpt-oss-120b` &middot; session `phishcheck-aef8b535f033-20261218190857` &middot; run `59a81e2606144435a9c60fecc06ca0d4` &middot; 19.6s &middot; mode `agent` &middot; pipeline `two-stage` &middot; path `analyst-with-tools` &middot; LLM calls 3 &middot; tool calls 1 &middot; tokens 10294
