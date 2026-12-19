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

The email claiming an overdue invoice exhibits multiple high‑risk indicators. Authentication checks show no DKIM or DMARC signatures, and only SPF passes. It contains a shortened URL (bit.ly) that conceals the final destination, a classic phishing tactic. Three attachments are present, all suspicious: an executable file masquerading as a PDF (Invoice_4471.pdf.exe), a macro‑enabled Word document (Payment_Details.docm), and an HTML file (Remittance_Advice.html) that could deliver a web‑based payload. Combined with the scanner’s high risk score (100) and these indicators, the email is classified as a phishing attempt.

## Message to send the staff member

> Do not click any links or open any attachments from this email. Report the message to the IT security team immediately.

## Analyst agent notes (model, before formatting)

> openminion: Verdict: phishing
> Confidence: high
> 
> Summary:
> The email claiming an overdue invoice exhibits multiple high‑risk indicators. Authentication checks show no DKIM or DMARC signatures, and only SPF passes. It contains a shortened URL (bit.ly) that conceals the final destination, a classic phishing tactic. Three attachments are present, all suspicious: an executable file masquerading as a PDF (Invoice_4471.pdf.exe), a macro‑enabled Word document (Payment_Details.docm), and an HTML file (Remittance_Advice.html) that could deliver a web‑based payload. Combined with the scanner’s high risk score (100) and these indicators, the email is classified as a phishing attempt.
> 
> Key indicators:
> - Missing DKIM and DMARC signatures (authentication failure)
> - Shortened link (https://bit.ly/3inv4471x) obscuring the final URL
> - Executable attachment disguised as PDF (Invoice_4471.pdf.exe)
> - Macro‑enabled Word document (Payment_Details.docm)
> - HTML attachment (Remittance_Advice.html)
> 
> Recommended IT actions:
> 1. Quarantine or delete the email from all mailboxes.
> 2. Block the sender’s address and domain at the mail gateway.
> 3. Remove or quarantine the attached files and scan them with updated anti‑malware tools.
> 4. Update URL filtering to block the bit.ly short‑link or similar services.
> 5. Notify all users about the phishing attempt and remind them of safe email practices.
> 
> Staff warning:
> Do not click any links or open any attachments from this email. Report the message to the IT security team immediately.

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

- **note** (medium): Missing DKIM and DMARC signatures (authentication failure)
- **note** (medium): Shortened link (https://bit.ly/3inv4471x) obscuring the final URL
- **note** (medium): Executable attachment disguised as PDF (Invoice_4471.pdf.exe)
- **note** (medium): Macro‑enabled Word document (Payment_Details.docm)
- **note** (medium): HTML attachment (Remittance_Advice.html)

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

1. Quarantine or delete the email from all mailboxes.
2. Block the sender’s address and domain at the mail gateway.
3. Remove or quarantine the attached files and scan them with updated anti‑malware tools.
4. Update URL filtering to block the bit.ly short‑link or similar services.
5. Notify all users about the phishing attempt and remind them of safe email practices.

---

PhishCheck &middot; OpenMinion 0.1.27 &middot; provider `groq` &middot; model `openai/gpt-oss-120b` &middot; session `phishcheck-2e2bcee7918a-20261218183829` &middot; run `d901826bfc2c402da1381826e3246160` &middot; 44.1s &middot; mode `agent` &middot; pipeline `two-stage` &middot; LLM calls 4 &middot; tool calls 1 &middot; tokens 14214
