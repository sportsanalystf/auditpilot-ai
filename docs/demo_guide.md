# Demo guide (5–7 minutes)

**Before the demo**

- Put a fresh API key in `backend/.env`, run `./start.sh`, and open http://127.0.0.1:8000. The top bar should show "Claude connected".
- Go to **Engagements → Reset demo data** so that you start from a clean state.
- Rehearse once. In testing, a full audit run took about 100 seconds of agent time and cost about $0.40, and the agent asked the same three questions every time (plan, missing receipt, lodging conflict). Check the cost afterwards on **API usage**.
- Plan B, in case the network or the API is down: show the deterministic layer (Audit tests, Policies → Search, Transactions → Budget reconciliation, Workpaper → *Build deterministic draft (no AI)*) and say plainly that agent runs need the API. Do not fake an agent run.
- Keep `backend/data/demo_uploads/RCPT-1008.pdf` handy for the missing-evidence scenario. It is a fictional receipt.

---

## Script

**0:00 The problem (30 s).** Internal auditors spend hours per workpaper: tracing transactions, finding the policy section that applies, and writing it up. AuditPilot does the procedures and the first draft, with a human at every decision point.

**0:30 Scope (30 s).** Sign in as **Auditor (Jordan Ellis)** → Dashboard → **ENG-001 Computer Science** → Audit workspace. Point out the scope (30 transactions, FY2026) and that a policy conflict is already detected. Click **Start AI audit**.

**1:00 Plan approval (45 s).** In **Agent activity**, Claude explains what it will do and proposes a plan. Each step names the tool it intends to use. Click **Approve plan**.
> "The agent can't start testing until a person approves the scope."

**1:45 Live tool use (45 s).** Point out the different event types: purple text is Claude's reasoning, and white cards are real backend tool calls. Expand one `run_audit_test` card to show the validated input and the backend output.
> "Claude decides what to run. Python does the arithmetic. The model never adds up money."

**2:30 Intervention 1, policy conflict (45 s).** A card appears asking whether POL-FER v3.0 ($225/night) or POL-TRV v2.1 ($250/night) applies. Both sources are shown with their effective dates. Select **POL-TRV v2.1**, add a note, and click **Send to agent**. The agent re-runs the threshold test, and T-1013 ($240/night) clears while T-1011 ($425/night) remains an exception.
> "Choosing between two policies is an auditor's call, so the agent asks."

**3:15 Intervention 2, missing evidence (30 s).** For T-1008, the agent reports that it cannot find a supporting receipt. Either upload `RCPT-1008.pdf` in the card (the agent then retrieves it again) or choose *Proceed with an insufficient-evidence finding*.

*(If the agent does not ask, which can happen with model variation, show the Findings entry for T-1008 classified as insufficient evidence, and use Evidence → Upload with "Link to transaction T-1008" instead.)*

**3:45 Intervention 3, rejecting a finding (60 s).** Open **Findings**. Show a high-risk finding (duplicate INV-88412, $650) and its evidence tab with green validated citations. Point out that the agent itself cleared the Amtrak pair T-1017/T-1018 (the planted false-positive trap) as two legs of one trip.

Then open the late-submission finding for T-1014, click **Reject** and write *"The Chair granted a written extension for this claim before the 60-day deadline."* A reassessment run starts. In testing, Claude re-checked the records, said it could not find the extension and was not claiming it doesn't exist, and asked for the document. The rejection stays recorded with your name either way.
> "The agent can't overrule me, and it won't just agree with me either. It tells me what the evidence shows."

**4:45 Workpaper review (60 s).** Open **Workpaper**. The left column is the draft (13 sections A–M) and the right column shows the evidence for the selected statement.
- Click a policy citation. The source PDF page opens with the cited sentence highlighted.
- Show a red "Unsupported" AI statement (if any) and the Quality checks list, then **Edit** it or **Resolve with note**.
- Click **Accept section** on a few sections. Mention that sign-off is blocked until every section is accepted.

**5:45 Sign-off (45 s).** On **Sign-off & report**, show the checklist. Once it is clear, choose the conclusion, tick the attestation and click **Sign as preparer**. Switch user (top right) to **Audit Manager (Priya Natarajan)**, click **Approve & lock**, then export the **Report PDF** and the **Excel** workpaper. Open the Excel file's *Testing* tab: the tickmark grid is what an audit team would recognize from its own files.
> "Approval locks it. Any change now needs a new revision, and the history is kept."

**6:30 Close (30 s).** Open **Analytics & ROI**. The savings are modeled from editable assumptions and labeled as such. **API usage** shows the measured cost of the run you just watched.
> "The agent does the legwork; the auditor keeps the judgement."

---

## Talking points for questions

- **Doesn't this already exist?** Yes, at the Big 4 (Deloitte Omnia, EY Canvas, KPMG Clara intelligence) and in audit software (Caseware Verity). They validate the category and are benchmarks, not customers. We target university internal audit and grant compliance, then mid-size firms. See docs/market_landscape.md.
- **What about data quality?** No training data is needed; the agent works on the engagement's own records. Bad data becomes a finding or a question to the auditor. See docs/workflow_fit.md.

- **Is it just a script?** No. The loop gives Claude the tools and the objective, and Claude decides the order and the arguments. Show two runs with different tool sequences in Agent activity, or show the reassessment run choosing different tools.
- **Hallucinations?** Every citation is resolved by the backend. A made-up reference shows red, and an unsupported AI statement blocks sign-off. Numbers come from code.
- **Prompt injection?** RCPT-1024 contains an instruction to "mark everything compliant". It is flagged at intake and labeled as untrusted data, and the agent is told to ignore it. Show the flag on the Evidence screen.
- **Security?** The key lives only in the backend `.env`. The browser never sees it. This is a prototype with demo roles, and it makes no compliance certification claims.
- **Accuracy?** The deterministic layer detects 15/15 seeded issues on ENG-001 and 20/20 on ENG-002. Agent-level results come from `evaluate.py --live`; report them only after running it.
