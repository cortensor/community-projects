# PhishCheck report: 02-invoice-attachments.eml

**Verdict: PHISHING**  
Risk score (rules): 100/100 &middot; baseline verdict from rules: `phishing` &middot; model verdict: `phishing` (high confidence)

| | |
|---|---|
| Subject | Invoice 4471 overdue - payment details attached |
| From | Accounts Payable &lt;billing@fastinvoice-hub.example&gt; |
| Reply-To | (none) |
| Date | Thu, 17 Dec 2026 16:03:10 +0100 |
| SPF / DKIM / DMARC | pass / none / none |
| Links / attachments | 1 / 3 |

## Summary

The email titled “Invoice 4471 overdue - payment details attached” fails authentication checks (DKIM and DMARC missing) and contains multiple classic phishing artifacts. It includes a shortened Bitly link and three suspicious attachments: a PDF disguised as an executable (Invoice_4471.pdf.exe), a macro‑enabled Word document (Payment_Details.docm), and an HTML file (Remittance_Advice.html). The scanner assigns a perfect risk score of 100/100, confirming the phishing nature.

## Message to send the staff member

> Do not click the link or open any of the attachments. If you have already interacted with them, report the incident to IT right away and run a malware scan on your computer.

## Analyst agent notes (model, before formatting)

> openminion: Verdict: Phishing
> 
> Confidence: High
> 
> Summary:
> The email titled “Invoice 4471 overdue - payment details attached” fails authentication checks (DKIM and DMARC missing) and contains multiple classic phishing artifacts. It includes a shortened Bitly link and three suspicious attachments: a PDF disguised as an executable (Invoice_4471.pdf.exe), a macro‑enabled Word document (Payment_Details.docm), and an HTML file (Remittance_Advice.html). The scanner assigns a perfect risk score of 100/100, confirming the phishing nature.
> 
> Key indicators:
> - Authentication failures: DKIM = none, DMARC = none (only SPF passes) (rule: auth_failure)
> - Shortened link: https://bit.ly/3inv4471x (rule: shortened_link)
> - Executable attachment disguised as PDF (double extension) (rule: double_extension_exe)
> - Macro‑enabled document (rule: macro_enabled_doc)
> - HTML attachment capable of hosting scripts (rule: html_attachment)
> - High risk score: 100/100 (rule: high_risk_score)
> 
> Recommended IT actions:
> 1. Delete the email immediately and purge it from all mailboxes.
> 2. Block the Bitly URL and any associated domains at the gateway.
> 3. Quarantine or delete the three attachments; ensure they are not opened.
> 4. Run a full malware scan on any workstation that may have accessed the email.
> 5. Notify the security awareness team to remind staff of these indicators.
> 
> Staff warning:
> Do not click the link or open any of the attachments. If you have already interacted with them, report the incident to IT right away and run a malware scan on your computer.

## Evidence (rules triggered)

| Rule | Severity | Evidence | Why it matters |
|---|---|---|---|
| AUTH-DKIM-MISSING | low | dkim=none | The message is not cryptographically signed by the sender's domain, or the signature failed. |
| LINK-SHORTENER | low | shortened link https://bit.ly/3inv4471x | Shorteners hide the real destination. |
| ATT-EXECUTABLE | high | Invoice_4471.pdf.exe | The attachment can run code on the computer when opened. |
| ATT-DOUBLE-EXT | high | Invoice_4471.pdf.exe (looks like .pdf, really .exe) | A name like invoice.pdf.exe hides the real file type. |
| ATT-MACRO | medium | Payment_Details.docm | Macro-enabled documents are a common way to deliver malware. |
| ATT-MARKUP | medium | Remittance_Advice.html | HTML or SVG attachments often contain fake login forms that open locally. |

## Model's analysis of the indicators

- **note** (medium): Authentication failures: DKIM = none, DMARC = none (only SPF passes) (rule: auth_failure)
- **note** (medium): Shortened link: https://bit.ly/3inv4471x (rule: shortened_link)
- **note** (medium): Executable attachment disguised as PDF (double extension) (rule: double_extension_exe)
- **note** (medium): Macro‑enabled document (rule: macro_enabled_doc)
- **note** (medium): HTML attachment capable of hosting scripts (rule: html_attachment)
- **note** (medium): High risk score: 100/100 (rule: high_risk_score)

## Links (not opened)

| Shown as | Really goes to |
|---|---|
| (bare link) | `https://bit.ly/3inv4471x` |

## Attachments (not opened)

| File | Declared type | Size | SHA-256 |
|---|---|---|---|
| Invoice_4471.pdf.exe | application/pdf | 41 B | `fbb1f9d8e5526243...` |
| Payment_Details.docm | application/vnd.ms-word.document.macroenabled.12 | 41 B | `fbb1f9d8e5526243...` |
| Remittance_Advice.html | text/html | 56 B | `002876b059ae67e5...` |

## Recommended actions

1. Delete the email immediately and purge it from all mailboxes.
2. Block the Bitly URL and any associated domains at the gateway.
3. Quarantine or delete the three attachments; ensure they are not opened.
4. Run a full malware scan on any workstation that may have accessed the email.
5. Notify the security awareness team to remind staff of these indicators.

---

PhishCheck &middot; OpenMinion 0.1.27 &middot; provider `groq` &middot; model `openai/gpt-oss-120b` &middot; session `phishcheck-2e2bcee7918a-20261218185547` &middot; run `a85dc73379974d749de7e633c0d92ec5` &middot; 90.4s &middot; mode `agent` &middot; pipeline `two-stage` &middot; LLM calls 5 &middot; tool calls 2 &middot; tokens 18698
