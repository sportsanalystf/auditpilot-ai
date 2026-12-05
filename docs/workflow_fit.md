# Workflow fit: one familiar scenario, step by step

The P3 feedback asked us to pick a specific domain, show how the tool fits into an audit team's workflow, and make clear "what the agent does and what the human reviews and edits." This page does that for one scenario.

## The scenario: a university travel and expense audit

Every university's internal audit office tests faculty expense reimbursements: conference trips, hotels, meals, equipment bought on a department card. Most people have filed an expense report, so the scenario is easy to follow. The testing is also repetitive and policy-driven, which is where an agent helps most.

**Engagement ENG-001** (fictional): Northstar University, Computer Science department, FY2026. 30 reimbursement claims ($24,091.45), five university policies (two of which disagree on the hotel cap), budgets for six categories and seven faculty members, an approvals log, and receipts as PDFs.

**Audit question:** were the reimbursements allowable, approved, documented and within budget?

## The audit lifecycle, and who does what

| Phase | What happens in a normal audit | In AuditPilot: agent | In AuditPilot: human | Output |
|---|---|---|---|---|
| **1. Planning** | Senior sets objective, scope, criteria and procedures | Reads the scope and policies, then proposes a plan naming each test and tool | **Approves or edits the plan.** Nothing runs before this | Approved plan (in the audit log) |
| **2. Risk assessment** | Identify where errors are likely | Ranks risk areas from the test results (duplicates, approval failures, split purchases) | Reviews section D of the workpaper | Workpaper section D |
| **3. Criteria** | Find the policy section that applies to each attribute | Retrieves policy text with effective dates; detects that two policies cap hotels at $225 and $250 | **Decides which policy governs.** The agent asks; it does not choose | Policy decision recorded with the auditor's name |
| **4. Fieldwork (testing)** | Tick and tie each claim: receipt, approval, cap, period, budget | Chooses which deterministic tests to run and with what parameters. **Code does every calculation** | Can re-run any test from the Audit tests screen | Excel testing grid with tickmarks (tab `Testing`) |
| **5. Evidence requests** | Send the department a request list (PBC list) and chase it | Notices what is missing (no receipt for T-1008) and asks | **Uploads the document** or tells the agent to record an insufficient-evidence finding | Document request list (tab `Doc requests`) |
| **6. Findings** | Write up each exception with condition, criteria, cause, effect | Drafts each finding with classification, risk and citations; the backend verifies every citation | **Accepts, edits or rejects each finding.** A rejection triggers a reassessment, but the agent can't overrule it | Findings register (tab `Findings`) |
| **7. Documentation** | Prepare the workpaper narrative | Drafts the 13-section workpaper (A–M), one statement at a time, each with sources | **Edits statements, resolves flagged ones with a note, accepts each section** | Workpaper (Word, PDF, tab `Workpaper`) |
| **8. Review** | Manager reviews, leaves review notes, preparer clears them | Nothing. The agent has no role here | **Preparer signs; manager approves and locks** | Review notes and sign-off trail (tab `Review notes`) |
| **9. Reporting** | Issue the report to management | Nothing beyond the drafted conclusion | Chooses the conclusion and exports the report | Report PDF/DOCX |

The rule we followed: **the agent does legwork that can be checked; a person makes every judgement call and every sign-off.** That is also how Deloitte, EY, KPMG and Caseware describe their own agents ([market landscape](market_landscape.md)).

## The three moments the agent stops for a person

These happened in every live evaluation run and in the demo video.

1. **Plan approval.** "Here is what I'll test and how." The auditor approves.
2. **Policy conflict.** POL-FER v3.0 says $225 a night; POL-TRV v2.1 says $250. Both were in force. The agent shows both passages and asks. After the auditor picks v2.1, it re-runs the test: T-1013 ($240 a night) clears and T-1011 ($425) stays an exception.
3. **Missing evidence.** T-1008 has no receipt. The agent asks for it. The auditor uploads it, and the agent retrieves it and continues.

A fourth is driven by the auditor: **rejecting a finding.** In the demo the auditor rejected the late-submission finding on T-1014, saying the Chair had granted an extension. The agent re-checked the records, said it could not find the extension and was not claiming it doesn't exist, and asked for the document. The rejection stood, and the extension went on the document request list.

## What lands in the audit file

The Excel export (`Export → Excel` on the Workpaper or Sign-off screen) is laid out the way audit teams keep testing workpapers:

| Tab | Contents | Who produced it |
|---|---|---|
| Cover | References, preparer and reviewer sign-offs, conclusion, tab index, tickmark legend, AI notice | System, from the sign-off records |
| Lead | Budget reconciliation by category and by person, with `SUM` formulas and a tie-out to the ledger total | Code |
| Testing | 30 claims × 10 attributes, ✓ / ✗ / ⚠ / C (cleared) / n/t, with finding references and ledger row | Code, from stored test results; dispositions from the auditor |
| Findings | Each finding with classification, risk, support status and the auditor's decision | Agent drafts, auditor decides |
| Doc requests | Documents requested, by whom, and whether they were received | Agent and auditor |
| Workpaper | Every narrative statement with origin (AI, system or auditor), support status and sources | Mixed, labeled per row |
| Review notes | Every acceptance, rejection, edit, sign-off and approval, with names and times | Humans |
| Sources | Every cited record and whether the backend verified it | System |

![Excel testing grid](images/excel-testing-grid.png)

## The data-availability concern

The feedback noted that such a system "would require high quality data." It's a fair concern, and it shaped the design.

- **AuditPilot does not need training data.** It uses a general model (Claude) and is not fine-tuned. What it needs is the **engagement's own records**: the ledger extract, the policies, approvals and receipts. An auditor collects these for every engagement anyway.
- **Quality problems are handled as findings, not hidden.** The test dataset includes a missing receipt, an unreadable total, a name that doesn't match the employee ID, a date outside the period, an amount that disagrees with its receipt, and a receipt with an embedded instruction. Each one either becomes a finding or is escalated to the auditor.
- **Retrieval is grounded in what was uploaded.** Policy search runs over the organization's own documents, with versions and effective dates. If a criterion can't be found, the agent says so rather than inventing one, and any citation that doesn't resolve shows red and blocks sign-off.
- **Where the data is good enough to start.** Domains with structured transaction records and written policies: travel and expense, procurement card, grant expenditures, accounts payable, payroll changes, SOX control testing. Domains that depend on unstructured judgement (going concern, estimates, fraud interviews) are a poor first fit.
- **What we have not shown.** That accuracy holds on real, messier ledgers. The next step is a pilot on anonymized real data from one department, scored against the auditor's own workpaper.

## Why this domain first

| Criterion | Higher-ed T&E and grant compliance |
|---|---|
| Familiar to a non-auditor audience | Everyone has filed an expense report |
| Rules are written down | University policies and federal cost principles |
| Records are structured | Ledger extracts, approval logs and receipts |
| Volume | Thousands of claims a year at a large institution; manual testing usually relies on samples |
| Buyer without a Big 4 platform | University internal audit offices and grant compliance teams |
| Expands to | Procurement card, AP, grants, then SOX control testing at mid-size companies and audit firms |
