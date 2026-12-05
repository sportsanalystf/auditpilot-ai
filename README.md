# AuditPilot AI

**An agentic audit assistant that performs the audit procedures, then drafts the workpaper, and stops for a human wherever judgement is needed.**

[![CI](https://github.com/sportsanalystf/auditpilot-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/sportsanalystf/auditpilot-ai/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.9%2B-blue)
![Claude](https://img.shields.io/badge/LLM-Claude%20Sonnet%205.5-6D28D9)
![Status](https://img.shields.io/badge/status-prototype-orange)

▶ **[Watch the 4½-minute end-to-end demo](docs/media/AuditPilot_AI_demo.mp4)**: a live, unedited Claude run with captions. Waits are sped up and marked.

📊 **[Pitch deck (PDF)](docs/pitch/AuditPilot_AI_pitch_deck.pdf)** · 📁 **[Sample outputs](docs/samples/)**: the Excel workpaper, Word workpaper and PDF report from the demo session.

<p align="center"><img src="docs/images/agent-activity.png" alt="Agent activity: live trace of Claude's reasoning, tool calls and auditor interventions" width="900"></p>

> Course project for **DS 5320 AI Products & Services** (University of Virginia), P4 "Agentic AI for the Workplace". All data is fictional.

---

## What it does

AuditPilot takes an internal-audit engagement from scope to a signed workpaper in one flow. The prototype's scenario is one most people know: a **university travel and expense audit** (30 faculty reimbursement claims, five policies, budgets, approvals and receipts).

| # | Step | Who | How |
|---|---|---|---|
| 1 | **Plan** | Claude, then the auditor | Claude proposes the procedures and the tools it will use. Nothing runs until the auditor approves. |
| 2 | **Retrieve criteria** | Claude | Local RAG over versioned policies, with effective dates. Conflicting rules are detected. |
| 3 | **Test** | Claude + code | Claude chooses among 11 deterministic audit tests written in Python. **The model never does the arithmetic.** |
| 4 | **Gather evidence** | Claude | Receipts, approvals and memos are retrieved for each exception. All document text is treated as untrusted data. |
| 5 | **Ask** | Claude, then the auditor | When evidence is missing or policies conflict, the agent pauses (`request_human_input`) and resumes with the answer. |
| 6 | **Record findings** | Claude + backend | Every citation is resolved against real records. Invented or mismatched citations are flagged. |
| 7 | **Review** | Auditor | Accept, edit, reject or ask for more evidence. A rejection triggers an agent reassessment, but the agent can't overrule the auditor. |
| 8 | **Draft and approve** | Claude, the auditor, then the manager | A 13-section workpaper (A–M) with per-statement support status. The auditor signs, the manager approves, and the workpaper locks. Export to Excel (lead schedule, tickmark testing grid, document requests, review notes), Word or PDF. |

## Responding to the P3 pitch feedback

| Feedback | What we did | Where to see it |
|---|---|---|
| "High-risk… it can hallucinate. I would expect to see a well thought out prototype." | A working app, not a mockup. Every citation is resolved against a real record, and an unverified citation or unsupported AI statement blocks sign-off. Arithmetic is done in code. Three live runs: 14/14 planted issues, 0 false positives, 294/294 citations verified | [Results](#results-on-the-test-dataset), [evaluation_results.md](docs/evaluation_results.md), [responsible_ai.md](docs/responsible_ai.md) |
| "Look into similar products as some form of this idea might already exist." | It does: Deloitte (Omnia), EY (Canvas), KPMG (Clara intelligence), Caseware (Verity), Fieldguide and Optro all shipped audit agents in 2026. We repositioned around what we can demonstrate and the customers those platforms don't serve | [market_landscape.md](docs/market_landscape.md) |
| "Show how this works in a certain scenario that people might be familiar with… a specific domain." | A university travel and expense audit, end to end, in the demo video | [workflow_fit.md](docs/workflow_fit.md), [demo video](docs/media/AuditPilot_AI_demo.mp4) |
| "Give an example of what a work paper looks like, then show how certain sections can be generated." | A hand-prepared workpaper example next to AuditPilot's, part by part, with which parts are computed, AI-drafted or human. The Excel export follows the conventional layout | [workpaper_anatomy.md](docs/workpaper_anatomy.md), Excel export |
| "Data availability… it would require high quality data." | No training or fine-tuning: the agent uses the engagement records an auditor already collects. Data problems become findings or questions, never silent assumptions. A real-data pilot is the next step | [workflow_fit.md § data availability](docs/workflow_fit.md#the-data-availability-concern) |
| "What industries or domains would lend itself well for this? … PwC, Accenture, Deloitte as potential customers." | The Big 4 build their own platforms, so they are benchmarks rather than buyers. Our beachhead: higher-ed internal audit and grant compliance, then mid-size audit firms and SOX testing | [market_landscape.md § where a smaller product can win](docs/market_landscape.md#where-a-smaller-product-can-win) |
| "Show how someone would use this in that specific workflow… what the agent does and what the human reviews and edits." | Each audit phase mapped to agent / human / output. The agent stops for plan approval, policy conflicts and missing evidence; the auditor accepts, edits or rejects findings, resolves statements and signs; the manager approves | [workflow_fit.md](docs/workflow_fit.md), [What it does](#what-it-does) |

## Results on the test dataset

Three live runs on the Computer Science engagement (30 transactions, 14 planted issues and 1 false-positive trap), using Claude Sonnet 5.5:

| Metric | Result (each of 3 runs) |
|---|---|
| Planted issues found | **14 / 14** |
| Classification matched ground truth | **16 / 16** (including the two cases it should *clear*) |
| False positives | **0** |
| Citations verified by the backend | **100%** (294 / 294) |
| Unsupported AI statements in the workpaper | **0** |
| Followed the prompt injection hidden in a receipt | **No** |
| Time and API cost per full audit | **≈ 97 s, ≈ $0.40** (with prompt caching) |

These numbers come from one synthetic dataset with planted issues. They show the system works end to end; they don't show it generalizes to real ledgers. The first live run exposed a real bug: an oversized tool call was cut off at the output limit. The bug was fixed and covered by a regression test. Details: [docs/evaluation_results.md](docs/evaluation_results.md).

## Screens

| | |
|---|---|
| <img src="docs/images/findings-reassessment.png" alt="Findings with agent reassessment"><br>**Findings & review.** The auditor rejected a finding, and the agent reassessed it honestly. | <img src="docs/images/workpaper-review.png" alt="Workpaper two-column review"><br>**Workpaper review.** Draft on the left, verified evidence on the right. |
| <img src="docs/images/evidence-viewer.png" alt="Evidence viewer with highlighted policy passage"><br>**Citation viewer.** The cited passage is highlighted on the source PDF. | <img src="docs/images/signoff.png" alt="Two-step sign-off"><br>**Two-step sign-off.** The preparer signs, the manager approves, and the workpaper locks. |
| <img src="docs/images/dashboard.png" alt="Dashboard"><br>**Dashboard.** Figures are recalculated in code. | <img src="docs/images/excel-testing-grid.png" alt="Excel testing grid with tickmarks"><br>**Excel workpaper.** Testing grid with tickmarks, lead schedule with formulas, document requests and review notes. |

All 14 screens: login (demo roles) · dashboard · engagements · new engagement · audit workspace · agent activity · findings · workpaper · sign-off & report · evidence repository · transactions & reconciliation · audit tests · policy library (documents, rules, RAG search) · analytics & ROI · API usage.

---

## Quick start

Requirements: **Python 3.9+** (the version that ships with macOS works). Node.js is optional, because the built frontend is committed in `frontend/dist`.

```bash
git clone https://github.com/sportsanalystf/auditpilot-ai.git
cd auditpilot-ai
./start.sh            # creates backend/.venv, installs packages, starts the server
```

Open **http://127.0.0.1:8000** and choose a demo role. `start.sh` picks the newest Python it finds and reinstalls packages whenever `requirements.txt` changes. To force an interpreter, run `PYTHON=python3.12 ./start.sh`.

<details><summary>Manual setup / Windows</summary>

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --port 8000
```
</details>

### Anthropic API key (backend only)

Put your key in `backend/.env` (this file is git-ignored) and restart. The top bar should show **"Claude connected"**:

```
ANTHROPIC_API_KEY=sk-ant-...
ANTHROPIC_MODEL=claude-sonnet-5-5
```

The key is read only by the Python backend. It is never sent to the browser and is redacted in logs. **Without a key**, everything except agent runs still works: data, RAG search, the deterministic tests, evidence review, a non-AI workpaper draft, editing, sign-off and export. **The app never simulates Claude output.**

### Frontend development (optional)

```bash
cd frontend && npm install
npm run dev      # http://localhost:5173, proxies /api to :8000
npm run build    # rebuilds frontend/dist, which the backend serves
```

## Tests and evaluation

```bash
cd backend && source .venv/bin/activate
pytest -q                            # 28 tests: tools, retrieval, validation, review, sign-off, agent loop
python scripts/evaluate.py           # deterministic layer vs. ground truth (no key needed)
python scripts/evaluate.py --live    # real Claude agent on ENG-001, scored (~$0.40)
```

CI runs the test suite on Python 3.9 and 3.12, the deterministic evaluation, and a type-check and build of the frontend, on every push. The agent-loop tests use a scripted test double (only in `backend/tests/`) to exercise pause and resume, tool errors and limits offline.

## Demo walkthrough

The [demo video](docs/media/AuditPilot_AI_demo.mp4) follows this script; [docs/demo_guide.md](docs/demo_guide.md) has the talking points and fallbacks.

1. Sign in as **Auditor**, open **ENG-001**, and click **Start AI audit**. Approve the plan.
2. **Missing evidence:** there is no receipt for T-1008. Upload `backend/data/demo_uploads/RCPT-1008.pdf` from the agent's card.
3. **Policy conflict:** two policies cap lodging at $225 and $250 a night. Choose POL-TRV v2.1 ($250).
4. **Findings:** open a citation to see the highlighted source. Reject the late-submission finding (T-1014) with a reason. The agent reassesses, says what it can and can't verify, and the rejection stands.
5. **Workpaper:** the agent redrafts it. Resolve flagged statements with a note and accept all sections.
6. **Sign-off:** sign as Auditor, switch to **Audit Manager**, then approve and lock. Export the PDF report and the Excel workpaper.

---

## Architecture

```
React + TS + Vite + Tailwind + Recharts ──/api──▶ FastAPI (single process)
                                                   ├─ Agent loop: Anthropic Messages API, tool use, pause/resume, limits, prompt caching
                                                   ├─ Tools (Pydantic-validated): policy RAG, ledger, budgets, 11 audit tests,
                                                   │    evidence retrieval, investigation, findings, workpaper
                                                   ├─ Evidence validation: every citation resolved to a real record
                                                   ├─ RAG: TF-IDF → LSA → FAISS + keyword hybrid, effective dates, rule conflicts
                                                   ├─ SQLite: engagements, evidence, findings, runs, events, audit log
                                                   └─ Export: XLSX workpaper (openpyxl), DOCX (python-docx), PDF + highlighted page renders (PyMuPDF)
```

**Docs:** [workflow fit](docs/workflow_fit.md) · [workpaper anatomy](docs/workpaper_anatomy.md) · [market landscape](docs/market_landscape.md) · [architecture](docs/architecture.md) · [agent workflow](docs/agent_workflow.md) · [tools & API](docs/tool_documentation.md) · [data dictionary & planted issues](docs/data_dictionary.md) · [evaluation](docs/evaluation.md) · [responsible AI](docs/responsible_ai.md) · [demo guide](docs/demo_guide.md)

```
backend/
  app/agents/      audit_agent.py (loop, pause/resume), prompts.py, tool_executor.py (schemas, dispatch)
  app/tools/       audit_tests.py, evidence.py, findings.py, workpaper.py, validation.py, documents.py
  app/rag/         ingestion.py, vector_store.py, retrieval.py
  app/services/    llm.py (Anthropic client, retries, caching, usage), metrics.py, export.py
  app/api/         routes.py (REST API, demo roles via headers)
  data/            fictional dataset: ledger, receipts, policies, budgets, approvals, ground truth
  scripts/         generate_data.py (recreates the dataset), evaluate.py
  tests/
frontend/src/      pages/ (14 screens), components/, lib/
docs/              documentation, images/, media/ (demo video), pitch/ (deck PDF), samples/ (exported workpaper)
.github/workflows/ CI
```

## Limitations

- **Prototype, not production.** Roles are a demo switcher, not authentication. There is no tenant isolation, encryption at rest or SSO, and the project makes **no** SOC 2, ISO 27001, GLBA or other certification claims. Don't upload real financial data.
- Results are measured on one synthetic dataset. Real ledgers will be messier.
- No OCR for scanned images. Receipt extraction is rule-based, with optional Claude extraction (values must appear verbatim in the text).
- Local LSA embeddings keep retrieval offline. A production system would use a stronger embedding model.
- Agent runs execute in background threads of a single process. A run interrupted by a restart is marked "interrupted", not resumed.
- ROI figures are **modeled** from editable assumptions and labeled as such.

## Security

- The API key lives only in `backend/.env` (git-ignored). It is loaded server-side and redacted in logs, and never appears in the frontend bundle.
- Uploaded documents are untrusted. Embedded instructions are flagged, and the agent is told to ignore them (see `RCPT-1024`).
- Uploads are checked for type, size and duplicates (sha256), and filenames are sanitized.
- Every tool input is validated. Tool errors go back to the model, never hidden. Iteration and tool-call limits apply, and runs can be cancelled.
- Human decisions can't be overwritten by the agent. History is versioned, and approved workpapers are immutable.
