# PhishCheck triage summary

4 email(s): **3 phishing**, 0 suspicious, 1 likely safe.

| Verdict | Score | Email | Subject | Top evidence | Report |
|---|---|---|---|---|---|
| PHISHING | 100 | 01-bank-alert.eml | URGENT: Unusual sign-in detected - verify your account withi | AUTH-DMARC-FAIL; DOM-LOOKALIKE; HDR-DISPLAY-SPOOF | [01-bank-alert.report.md](01-bank-alert.report.md) |
| PHISHING | 100 | 02-invoice-attachments.eml | Invoice 4471 overdue - payment details attached | ATT-EXECUTABLE; ATT-DOUBLE-EXT; ATT-MACRO | [02-invoice-attachments.report.md](02-invoice-attachments.report.md) |
| PHISHING | 100 | 03-node-rewards.eml | Your node rewards are ready - claim before they expire today | AUTH-DMARC-FAIL; DOM-LOOKALIKE; HDR-DISPLAY-SPOOF | [03-node-rewards.report.md](03-node-rewards.report.md) |
| LIKELY SAFE | 15 | 04-it-maintenance.eml | Planned maintenance: Wi-Fi in Block B on Saturday | BODY-CREDENTIALS | [04-it-maintenance.report.md](04-it-maintenance.report.md) |

Model: `groq` / `openai/gpt-oss-120b` &middot; OpenMinion 0.1.27 &middot; mode `agent`
