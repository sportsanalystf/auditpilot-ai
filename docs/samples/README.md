# Sample outputs

Exports of the approved demo workpaper **WP-ENG-001-v2** (Computer Science, FY2026), produced by the app from the session recorded in the [demo video](../media/AuditPilot_AI_demo.mp4). All people, amounts and documents are fictional.

| File | What it is |
|---|---|
| [WP-ENG-001_workpaper.xlsx](WP-ENG-001_workpaper.xlsx) | Excel workpaper: Cover (sign-offs, tickmark legend), Lead (budget reconciliation with formulas and ledger tie-out), Testing (30 claims × 10 attributes with tickmarks), Findings, Doc requests (PBC list), Workpaper (sections A–M with origin per statement), Review notes, Sources |
| [WP-ENG-001_workpaper.docx](WP-ENG-001_workpaper.docx) | The narrative workpaper, sections A–M, with sources under each statement |
| [WP-ENG-001_report.pdf](WP-ENG-001_report.pdf) | The audit report as exported after manager approval |

Regenerate them from any engagement with `GET /api/audits/{id}/workpaper/export?format=xlsx|docx|pdf`, or the Export buttons on the Workpaper and Sign-off screens.
