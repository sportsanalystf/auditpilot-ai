# Workpaper anatomy: what a workpaper is, and which parts AuditPilot generates

The P3 feedback asked us to "give an example of what a work paper looks like, then show how certain sections can be generated." This page does both, using the T&E engagement from the demo (ENG-001, all data fictional).

## 1. What a hand-prepared testing workpaper looks like

An audit workpaper documents what was tested, how, what was found and who reviewed it, so that another auditor could re-perform the work. A typical hand-prepared expense-testing workpaper has the parts below. This example was written by us in the conventional format to show the structure; it is illustrative, not taken from a real audit file.

```
NORTHSTAR UNIVERSITY — INTERNAL AUDIT                         W/P ref:  C-3
Engagement:  FY2026 Computer Science reimbursements           Prepared: JE  12/05/26
Subject:     Test of faculty reimbursement claims              Reviewed: PN  12/05/26

PURPOSE      Determine whether FY2026 reimbursements were allowable, approved,
             supported by receipts and within budget.
SOURCE       Ledger extract (PBC, received 11/28/26); approvals log; receipts;
             Expense Policy v4.0, Travel Policy v2.1, Approval Policy v2.0.
PROCEDURE    For each claim: agree amount to receipt (a), verify approval (b),
             compare to policy caps (c), check period and 60-day rule (d) ...

  Claim   Date      Claimant       Amount     a   b   c   d   e   Notes
  T-1003  09/15/25  K. Watanabe    650.00     ✓   ✓   ✓   ✓   ✗   Dup. of T-1004 → C-3.1
  T-1011  12/09/25  P. Raman       850.00     ✓   ✓   ✗   ✓   ✓   $425/night > $250 cap → C-3.2
  T-1015  02/03/26  L. Fischer   3,200.00     ✓   ✗   ✓   ✓   ✓   No approval on file → C-3.3
  ...                            ---------
                                 24,091.45 ^  (^ footed; agrees to G/L, see lead A-1)

TICKMARKS    ✓ agreed / no exception   ✗ exception   ^ footed
CONCLUSION   Exceptions noted; see findings C-3.1 to C-3.12. Reimbursements are
             not operating effectively for approvals and duplicate prevention.
```

The parts: a **header** (reference, preparer, reviewer, dates), **purpose**, **source** of the data, **procedure**, a **testing grid with tickmarks**, a **footing and tie-out** to the ledger, **findings** cross-referenced to their own pages, and a **conclusion**. Around it sit a **lead schedule** that ties the population to the books, a **document request list**, and the reviewer's **review notes**.

## 2. The same workpaper from AuditPilot

AuditPilot produces the same parts, in two forms:

- **Excel** (`Export → Excel`), laid out like the example above: Cover (header and sign-offs), Lead (tie-out with formulas), Testing (the tickmark grid), Findings, Doc requests, Workpaper, Review notes and Sources.
- **Narrative** (Word, PDF and the Workpaper screen): 13 sections, A–M, that a reviewer reads top to bottom.

![Generated testing grid](images/excel-testing-grid.png)

| Hand-prepared part | AuditPilot equivalent | Produced by |
|---|---|---|
| Header, W/P ref, preparer and reviewer initials and dates | Cover tab; narrative sections A and M | **System**, from the engagement and sign-off records |
| Purpose | Section B, Audit objective | **AI** draft, auditor reviews |
| Source | Sections C (Scope) and H (Evidence reviewed); Sources tab | **System** lists records; **AI** writes the scope |
| Criteria | Section E, with each policy passage cited by version and section | **AI** draft from retrieved policy text; **auditor** decides conflicts |
| Procedure | Section G; Testing tab attribute definitions | **System** lists each test run; **AI** describes the follow-up work |
| Testing grid with tickmarks | Testing tab: 30 claims × 10 attributes | **Code**, from stored test results |
| Footing and tie-out to the ledger | Lead tab, with `SUM` formulas and a check against the ledger population total | **Code** |
| Findings pages (C-3.1, C-3.2, ...) | Findings tab; section J | **AI** drafts with citations; **auditor** accepts, edits or rejects |
| Document request list | Doc requests tab | **AI** raises requests; **auditor** supplies documents |
| Conclusion | Section L | **AI** proposes; **auditor** chooses and signs |
| Review notes and sign-off | Review notes tab; section M | **Humans only** |

## 3. Who wrote what, statement by statement

Every statement in the narrative carries its origin and a support status. In the approved demo workpaper (WP-ENG-001-v2):

| Origin | Statements | Examples |
|---|---|---|
| **System** (computed, no model) | 22 | Population count and total; each test run and its exception count; evidence inventory; sign-off status |
| **AI** (drafted by the agent, sources verified) | 29 | Objective, scope, risk assessment, criteria, procedure narrative, 17 finding write-ups, limitations, proposed conclusion |
| **Auditor** | 3 | The policy-conflict decision; preparer sign-off; manager approval |

Before sign-off, the auditor resolved one flagged statement with a note and accepted all 13 sections. Sign-off stays blocked while any AI statement is unsupported or any section is unaccepted.

### Examples of generated sections, verbatim

**D. Risk assessment** (AI, supported by test runs TR-0001, TR-0005, TR-0004)
> Higher-risk areas: duplicate claims (T-1003/T-1004), approval control failures (no approval for T-1015, self-approval for T-1021), and possible threshold avoidance through split purchases (T-1026/1027/1028).

**E. Audit criteria** (AI, citing T-1011 and T-1013), next to the auditor's decision it relies on
> Travel policy v2.1 lodging cap of $250/night, as confirmed by the auditor in decision HR-0003 (Jordan Ellis, 2026-12-05). It applies to T-1011 ($425/night, exception) and T-1013 ($240/night, no exception).
>
> *(Auditor)* Auditor decision on conflicting criteria (lodging_nightly_cap): apply POL-TRV v2.1 s.2.1 (250 USD/night). Recorded by Jordan Ellis on 2026-12-05.

**J. Findings** (AI, citing the two ledger rows and the receipt)
> F-0001 (Verified exception, high risk): Duplicate $650 KDD workshop registration claim (T-1003 / T-1004). T-1004 repeats T-1003: same employee, merchant, date, amount ($650.00), invoice INV-88412 and receipt RCPT-1003. The receipt file is identical for both claims. Both were reimbursed, and a Chair approval (APR-0004, dated 2025-10-30) exists for T-1004. $650.00 appears to have been paid twice.

**K. Limitations** (AI, flagged "requires auditor review"), written after the auditor rejected a finding
> The Chair's written extension for T-1014 is not in the evidence set available to the AI assistant. This draft relies on the auditor's statement that the extension was granted before the 60-day deadline (2026-03-26). The auditor may wish to attach the extension document to the evidence file so the workpaper can cite it.

**F. Population and sampling** (System, no model involved)
> Total population: 30 transactions; total value $24,091.45 (computed by the backend).

## 4. What the auditor reviews and edits

On the Workpaper screen the draft is on the left and the evidence for the selected statement is on the right. Clicking a policy citation opens the source PDF page with the cited sentence highlighted. For each statement the auditor can:

- **Edit** it (the original is kept in the revision history);
- **Resolve** a flagged statement with a note (for example, "extension confirmed with the Chair by phone; document requested");
- **Accept** the section, which is required for every section before sign-off;
- **Redraft** with an instruction, which starts a new agent run.

Every action is written to the Review notes tab with the person's name and time.
