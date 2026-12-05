# Architecture

AuditPilot AI uses a **hybrid** design. Claude decides *what to do next*. Deterministic code decides *what is true*: totals, comparisons, test results, and whether a citation exists.

```mermaid
flowchart LR
  subgraph Browser["Browser (React + TS + Vite + Tailwind)"]
    UI[14 screens<br/>Agent activity · Findings · Workpaper · Sign-off]
  end
  subgraph Server["FastAPI backend (Python)"]
    API[REST API<br/>demo roles via headers]
    LOOP[Agent loop<br/>audit_agent.py]
    EXEC[Tool executor<br/>Pydantic validation]
    TOOLS[Tools<br/>ledger · budgets · 11 audit tests<br/>evidence · findings · workpaper]
    VAL[Evidence validation<br/>resolve every citation]
    RAG[Local RAG<br/>TF-IDF→LSA→FAISS + keyword<br/>effective dates · rule conflicts]
    DB[(SQLite)]
    EXP[Export<br/>DOCX · PDF · page highlights]
  end
  CLAUDE[[Anthropic Messages API<br/>tool use]]
  UI -- poll /agent-events, actions --> API
  API --> LOOP
  LOOP <--> CLAUDE
  LOOP --> EXEC --> TOOLS --> DB
  TOOLS --> RAG
  TOOLS --> VAL
  API --> EXP
  API --> DB
```

## Components

| Layer | Files | Responsibility |
|---|---|---|
| Frontend | `frontend/src/pages/*`, `components/*` | All screens. The frontend has no API key and makes no model calls. It polls agent events every 1.2 s while a run is active. |
| API | `backend/app/api/routes.py` | REST endpoints, role checks, upload validation. It also serves `frontend/dist` with an SPA fallback. |
| Agent loop | `backend/app/agents/audit_agent.py` | Runs the Claude tool-use loop in a background thread. It persists conversation state in `agent_runs.state` so a run can pause for a human and resume later. It enforces iteration and tool-call limits and supports cancellation. |
| Prompts | `backend/app/agents/prompts.py` | Versioned system prompts (`PROMPT_VERSION`) for each run type. |
| Tool executor | `backend/app/agents/tool_executor.py` | Pydantic models for every tool, JSON schemas sent to Claude, dispatch, result truncation and event logging. |
| Tools | `backend/app/tools/*` | Scoped data access (`context.py`), audit tests, evidence retrieval, findings, workpaper building and quality checks, citation validation and document intake. |
| RAG | `backend/app/rag/*` | Section-aware policy chunking, a local vector index and hybrid retrieval with effective-date and conflict checks. |
| LLM client | `backend/app/services/llm.py` | Anthropic SDK wrapper: retries, error mapping, and token and cost logging to `api_usage`. |
| Export | `backend/app/services/export.py` | DOCX and PDF workpaper and report exports; PNG page renders with the cited passage highlighted. |
| Metrics | `backend/app/services/metrics.py` | Dashboard, analytics, usage and ROI (modeled values are labeled as modeled). |

## Key design decisions

**1. The model never computes numbers.** Budget remaining, over-budget amounts, nightly rates and duplicate matches all come from `audit_tests.py` and `evidence.py`. Claude receives the results and decides what to investigate and how to classify.

**2. Every citation is checked.** Tools return `evidence_id`s (`TXN:T-1011`, `POL:POL-TRV@2.1#2.1`, `DOC:EV-1011@p1`, `APR:…`, `TEST:…`, `BUD:…`, `BCH:…`, `RULE:…`, `EMP:…`). When Claude records a finding or a workpaper statement, `validation.py` resolves each reference to a real record. It also checks any quoted excerpt against the source text. An unresolvable reference makes the statement *unsupported*, and an unsupported AI statement blocks sign-off.

**3. Scope is enforced in code.** `load_scope()` restricts every query to the engagement's department and period. A tool request for another department is rejected with an error that goes back to the model.

**4. Humans decide; the agent proposes.** Review decisions, policy-conflict choices and sign-offs are stored with the person's name. The agent's later reassessment can update the explanation, but never the auditor's decision. Approval locks the workpaper, and changes require a new revision.

**5. Pause and resume through tool results.** `request_human_input` (and `submit_audit_plan` when plan approval is required) creates a `human_requests` row and saves the loop state. The run then stops with status `awaiting_input`. The auditor's answer is appended as the `tool_result` for that `tool_use_id`, and the loop restarts in a new thread.

**6. Local-first retrieval.** Policy embeddings are TF-IDF (1–2 grams) reduced with TruncatedSVD (LSA) and stored in FAISS `IndexFlatIP`. The final score is 0.55 × dense + 0.45 × keyword. No document text leaves the machine for retrieval. Only the snippets the agent chooses to read are sent to Claude.

**7. Cost control.** With prompt caching, the system prompt, tool schemas and the conversation so far are marked cacheable on every call, so each turn re-reads them at 0.1× the input price (`llm.py`, `PROMPT_CACHING=true`). A reply cut off at the output limit is never executed as a tool call. Measured cost: about $0.40 per full audit run (see [evaluation_results.md](evaluation_results.md)).

## Data model (SQLite)

`audit_engagements`, `employees`, `transactions`, `budgets`, `budget_changes`, `approvals`, `approval_authority`, `evidence_documents`, `engagement_documents`, `policy_documents`, `policy_chunks`, `policy_rules`, `audit_tests`, `audit_findings`, `finding_versions`, `human_reviews`, `human_requests`, `workpapers`, `workpaper_revisions`, `agent_runs`, `agent_events`, `api_usage`, `audit_log`. See [data_dictionary.md](data_dictionary.md).

## Run types

| Run type | Started from | Tools available | Ends when |
|---|---|---|---|
| `audit` | Workspace → Start AI audit | all 10 audit tools | the model stops after `generate_audit_workpaper` |
| `reassess` | Findings → Reject (with feedback) | investigation tools + `submit_reassessment` | `submit_reassessment` |
| `investigate` | Findings → Investigate further | investigation tools + `request_human_input` + `submit_investigation_result` | `submit_investigation_result` |
| `draft_workpaper` | Workpaper → Draft / Redraft | retrieval tools + `generate_audit_workpaper` | `generate_audit_workpaper` |
| `revise_section` | Workpaper → Revise with AI | retrieval tools + `submit_section` | `submit_section` |
| `quality_review` | Workpaper → AI quality review | single call, forced `submit_qa_report` | one call |
| `ai_extract` | Evidence → Extract with Claude | single call, forced `submit_extraction` | one call; values not found verbatim in the text are discarded |
