# Tool documentation

Every tool has a Pydantic input model (`backend/app/agents/tool_executor.py`), and that model is the JSON schema sent to Claude. Inputs are validated before execution. A validation error or a tool exception goes back to Claude as a `tool_result` with `is_error: true`, so the model can correct itself. Successful results are JSON. Results longer than `TOOL_RESULT_MAX_CHARS` are truncated, and the truncation is marked.

All data tools are **scoped**: they only see the engagement's department and period.

## Audit-run tools

| Tool | Purpose | Key inputs | Returns |
|---|---|---|---|
| `submit_audit_plan` | Propose the plan; pauses for auditor approval when `REQUIRE_PLAN_APPROVAL=true` | `objective_summary`, `procedures[{step, action, tool, rationale}]`, `information_needed`, `key_risks` | auditor decision (as the tool result) |
| `search_audit_policy` | Hybrid RAG over policy sections | `query`, `document_type?`, `audit_period?` (`FY2026` or `YYYY-MM-DD..YYYY-MM-DD`), `top_k` | sections with `evidence_id` (`POL:DOC@ver#sec`), page, effective dates, `in_effect_for_audit_period`, scores, plus `policy_conflicts` |
| `get_financial_transactions` | Query the ledger | `department?`, `start_date?`, `end_date?`, `employee_id?`, `category?`, `transaction_ids?`, `limit` | records with `TXN:` ids, backend totals by category |
| `reconcile_budget` | Budget vs. actual | `group_by` (employee, category, department, budget), `employee_id?` | approved, submitted, reimbursed, remaining, over-budget, utilization, with `BUD:` and `TXN:` ids |
| `run_audit_test` | Run one deterministic procedure | `test_type`, `transaction_ids?`, `parameters?` (`sample_method`: full, random, risk_based, manual; `sample_size`, `seed`) | `TEST:TR-####`, criteria with policy ids, records examined, sampling details, exceptions with expected vs. actual |
| `retrieve_supporting_evidence` | Documents for one transaction | `transaction_id`, `evidence_type?` | receipts, memos and approvals with `DOC:EV-…@pN` and `APR:` ids, extracted fields, excerpts, warnings, and an explicit `missing_evidence` list |
| `investigate_transaction` | Investigation package | `transaction_id`, `investigation_question` | record, applicable policy, documents, approvals, deterministic comparisons (ledger vs. receipt, rate vs. cap, approval coverage), related test results |
| `record_findings` | Save draft findings for review | `findings[]`: `transaction_ids`, `exception_type`, `classification`, `severity`, `title`, `explanation`, `reason_flagged`, `missing_information?`, `recommended_next_step`, `confidence`, `test_run_ids`, `evidence_refs`, `amount?` | finding ids with validation status (supported, partially supported, unsupported). Findings an auditor has already decided are left unchanged. |
| `request_human_input` | Pause for the auditor | `kind` (missing_evidence, policy_conflict, clarification), `question`, `context?`, `options[]`, `related_transaction_ids[]`, `policy_sources?` | auditor answer (as the tool result, after resume) |
| `generate_audit_workpaper` | Draft the workpaper | statements `{text, evidence_refs, needs_review}` for objective, scope, risks, criteria, procedures and limitations; `draft_conclusion`, `conclusion_text`, `conclusion_refs` | workpaper id, per-statement validation. The backend adds sections F, H, I and J (population, evidence list, test results, findings) from the database. |

## Follow-up run tools

| Tool | Run type | Purpose |
|---|---|---|
| `submit_reassessment` | reassess | `agent_assessment` (agree_with_auditor, maintain_finding, revise_finding), `explanation_of_previous_error`, `revised_classification`, `revised_explanation`, `evidence_refs`. It never changes the auditor's review decision. |
| `submit_investigation_result` | investigate | `summary`, `evidence_refs`, `recommended_classification`, `open_questions`, `recommended_next_step` |
| `submit_section` | revise_section | replacement `statements[]` for one workpaper section, plus `change_summary` |
| `submit_qa_report` | quality_review | `overall_assessment`, `issues[{section, statement_id, issue_type, message, severity}]` (advisory) |
| `submit_extraction` | ai_extract | `fields{}`. Any value that does not appear verbatim in the document text is discarded. |

## Deterministic audit tests (`run_audit_test`)

| `test_type` | What the code checks | Seeded issues it catches |
|---|---|---|
| `duplicate_detection` | Same invoice or receipt number (exact duplicate). Same employee, merchant and amount within a short window (potential duplicate only). | T-1003/T-1004 exact; T-1017/T-1018 flagged only as *potential* (the trap) |
| `budget_compliance` | Individual stipend and category budgets vs. spend, counting only approved reallocations | E-101 over by $700 |
| `missing_documentation` | Expenses at or above the receipt threshold with no linked receipt document | T-1008, T-2007 |
| `policy_threshold` | Lodging nightly rate vs. cap, and meals vs. per diem. Uses the auditor's policy decision if one exists; otherwise flags a conflict. | T-1011 ($425/night); T-1013 conflict ($240: over $225, under $250) |
| `approval_verification` | Approval present; Dean approval at or above $2,500; no self-approval; approved amount ≥ claimed | T-1015, T-1021 (self), T-1030 ($410 vs. $350) |
| `period_compliance` | Transaction date inside the period; submission within 60 days | T-1020 (out of period), T-1014 (95 days late) |
| `amount_reconciliation` | Ledger amount vs. receipt total | T-1022 ($318.40 ledger vs. $283.40 receipt) |
| `category_compliance` | Non-reimbursable categories (POL-FER s.4) | T-1025 (Personal Care) |
| `unusual_expenditure` | Splits just under an approval threshold; z-score > 2.5 outliers; weekend observations | T-1026–T-1028 split |
| `identifier_consistency` | Employee ID vs. name on the record and the receipt | T-1029 (E-103 recorded as "Rahul Mehta") |
| `budget_reallocation` | Budget changes above $250 without chair and finance approval | BC-002 |

Every exception carries `expected`, `actual`, `explanation`, `classification_hint`, `severity_hint` and `evidence_ids`, plus the note: *"Potential exceptions are not proof of fraud, misconduct or policy violation."*

## Evidence reference formats

| Prefix | Example | Resolves to |
|---|---|---|
| `TXN:` | `TXN:T-1011` | ledger row (file `transactions_fy2026.csv`, row number, excerpt) |
| `POL:` | `POL:POL-TRV@2.1#2.1` | policy section (PDF, page, section title, text, effective dates) |
| `DOC:` | `DOC:EV-1011@p1` | uploaded document page (file, page, text excerpt) |
| `APR:` | `APR:APR-0015` | approval log row |
| `TEST:` | `TEST:TR-0003` | stored audit test run |
| `BUD:` | `BUD:B-IND-101` | budget schedule row |
| `BCH:` | `BCH:BC-002` | budget change log row |
| `RULE:` | `RULE:R-02` | structured policy rule (value, unit, source section) |
| `EMP:` | `EMP:E-101` | employee master row |

You can resolve any reference with `GET /api/refs/resolve?ref=…`. The citation viewer in the UI uses this endpoint, and for PDFs it renders the page with the excerpt highlighted.

## REST API (selection)

| Method & path | Purpose |
|---|---|
| `GET /api/health` | key configured?, model, limits |
| `GET/POST /api/audits`, `GET/PATCH /api/audits/{eid}` | engagements |
| `POST /api/audits/{eid}/upload` | multipart evidence upload (`files`, `category?`, `transaction_id?`) |
| `POST /api/audits/{eid}/run-agent` | start an AI audit (Auditor role) |
| `GET /api/audits/{eid}/agent-events?after=` | event stream (polling) + open requests + latest run |
| `POST /api/requests/{rid}/respond` | answer an agent question |
| `POST /api/findings/{fid}/review` | accept, reject, edit, needs evidence (reject → reassess run) |
| `POST /api/findings/{fid}/investigate` | investigation run |
| `POST /api/audits/{eid}/tests/run` | run tests directly (no key needed) |
| `POST /api/policies/search` | RAG search |
| `GET /api/audits/{eid}/workpaper`, `POST …/workpaper/generate` | workpaper + quality checks; generate (agent or deterministic) |
| `PATCH /api/workpapers/{wp}/statements/{sid}`, `POST …/resolve`, `POST …/sections/{key}/accept` | review actions |
| `POST /api/workpapers/{wp}/sign`, `POST …/manager`, `POST …/revision` | sign-off workflow |
| `GET /api/audits/{eid}/workpaper/export?format=xlsx|docx|pdf&kind=workpaper|report` | exports (`xlsx`: Cover, Lead, Testing, Findings, Doc requests, Workpaper, Review notes, Sources) |
| `GET /api/dashboard`, `/api/analytics`, `/api/usage`, `/api/roi` | metrics |

Interactive API docs are at `http://127.0.0.1:8000/docs` while the server runs.
