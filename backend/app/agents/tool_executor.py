"""Tool schemas, argument validation, execution and activity logging."""
from __future__ import annotations

import json
import time
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from app import config
from app.database import db
from app.rag.retrieval import search_policy
from app.tools import audit_tests, evidence, findings, workpaper
from app.tools.context import Scope, ToolError

TestType = Literal[tuple(audit_tests.TESTS.keys())]  # type: ignore[valid-type]
Classification = Literal[tuple(findings.CLASSIFICATIONS)]  # type: ignore[valid-type]


# ---- input models ---------------------------------------------------------------------------------
class PlanStep(BaseModel):
    step: int
    action: str
    tool: str | None = None
    rationale: str


class SubmitAuditPlan(BaseModel):
    objective_summary: str
    procedures: list[PlanStep] = Field(min_length=1)
    information_needed: list[str] = []
    key_risks: list[str] = []


class SearchAuditPolicy(BaseModel):
    query: str = Field(min_length=3)
    document_type: str | None = None
    audit_period: str | None = None
    top_k: int = Field(5, ge=1, le=10)


class GetFinancialTransactions(BaseModel):
    department: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    employee_id: str | None = None
    category: str | None = None
    transaction_ids: list[str] | None = None
    limit: int = Field(60, ge=1, le=150)


class ReconcileBudget(BaseModel):
    group_by: Literal["employee", "category", "department", "budget"] = "employee"
    employee_id: str | None = None


class RunAuditTest(BaseModel):
    test_type: TestType
    department: str | None = None
    transaction_ids: list[str] | None = None
    parameters: dict[str, Any] | None = None


class RetrieveEvidence(BaseModel):
    transaction_id: str = Field(pattern=r"^T-\d{4}$")
    evidence_type: str | None = None


class InvestigateTransaction(BaseModel):
    transaction_id: str = Field(pattern=r"^T-\d{4}$")
    investigation_question: str = Field(min_length=5)


class FindingIn(BaseModel):
    transaction_ids: list[str] = []
    exception_type: str
    classification: Classification
    severity: Literal["high", "medium", "low"]
    title: str
    explanation: str
    reason_flagged: str
    missing_information: str | None = None
    recommended_next_step: str
    confidence: Literal["low", "medium", "high"] = "medium"
    test_run_ids: list[str] = []
    evidence_refs: list[str] = []
    amount: float | None = None


class RecordFindings(BaseModel):
    findings: list[FindingIn] = Field(min_length=1, max_length=8)


class RequestHumanInput(BaseModel):
    kind: Literal["missing_evidence", "policy_conflict", "clarification", "plan_approval"]
    question: str
    context: str | None = None
    options: list[str] = []
    related_transaction_ids: list[str] = []
    policy_sources: list[dict] | None = None


class Statement(BaseModel):
    text: str
    evidence_refs: list[str] = []
    needs_review: bool = False


class GenerateWorkpaper(BaseModel):
    audit_objective: Statement
    audit_scope: Statement
    risk_assessment: list[Statement] = []
    audit_criteria: list[Statement] = []
    audit_procedures: list[Statement] = []
    limitations: list[Statement] = []
    draft_conclusion: Literal["no_exceptions_within_scope", "exceptions_identified", "insufficient_evidence", "further_investigation_required"]
    conclusion_text: str
    conclusion_refs: list[str] = []


class SubmitReassessment(BaseModel):
    finding_id: str
    agent_assessment: Literal["agree_with_auditor", "maintain_finding", "revise_finding"]
    explanation_of_previous_error: str | None = None
    revised_classification: Classification | None = None
    revised_explanation: str
    evidence_refs: list[str] = []


class SubmitInvestigation(BaseModel):
    finding_id: str
    summary: str
    evidence_refs: list[str] = []
    recommended_classification: Classification | None = None
    open_questions: list[str] = []
    recommended_next_step: str | None = None


class SubmitSection(BaseModel):
    statements: list[Statement] = Field(min_length=1)
    change_summary: str


class QAIssue(BaseModel):
    section: str | None = None
    statement_id: str | None = None
    issue_type: str
    message: str
    severity: Literal["high", "medium", "low"] = "medium"


class SubmitQAReport(BaseModel):
    overall_assessment: str
    issues: list[QAIssue] = []


class SubmitExtraction(BaseModel):
    document_type: str | None = None
    fields: dict[str, Any]
    notes: str | None = None


def _schema(model: type[BaseModel]) -> dict:
    s = model.model_json_schema()
    s.pop("title", None)
    return s


def spec(name: str, description: str, model: type[BaseModel]) -> dict:
    return {"name": name, "description": description, "input_schema": _schema(model)}


TEST_LIST = "; ".join(f"{k}: {v[1]}" for k, v in audit_tests.TEST_CATALOG.items())
SPECS = {
    "submit_audit_plan": spec("submit_audit_plan", "Submit your audit plan (objective summary, procedures with the tool you will use and why, information needed, key risks). "
                              "Call this first. The auditor approves the scope before the audit continues.", SubmitAuditPlan),
    "search_audit_policy": spec("search_audit_policy", "Search the policy knowledge base (local vector + keyword retrieval). Returns policy sections with document, version, "
                                "section, page, effective dates, whether each is in effect for the audit period, relevance scores, and any conflicting rules. "
                                "audit_period may be 'FY2026' or 'YYYY-MM-DD..YYYY-MM-DD' (defaults to the engagement period).", SearchAuditPolicy),
    "get_financial_transactions": spec("get_financial_transactions", "Query the ledger for transactions in the engagement scope with optional filters. Returns records, "
                                       "backend-computed totals and evidence_ids. Dates are YYYY-MM-DD.", GetFinancialTransactions),
    "reconcile_budget": spec("reconcile_budget", "Reconcile spending against approved budgets by employee, category, department or budget ID. Returns approved budget, "
                             "submitted, approved, reimbursed, remaining, over-budget and utilization, all computed by the backend.", ReconcileBudget),
    "run_audit_test": spec("run_audit_test", "Execute one deterministic audit procedure on the population (or listed transactions or a sample). Tests: " + TEST_LIST +
                           ". Optional parameters: sample_method (full|random|risk_based|manual), sample_size, seed, manual_ids, window_days.", RunAuditTest),
    "retrieve_supporting_evidence": spec("retrieve_supporting_evidence", "Retrieve receipts, invoices, memos and approval records for one transaction, with extracted "
                                         "fields, page numbers, excerpts and an explicit list of missing evidence.", RetrieveEvidence),
    "investigate_transaction": spec("investigate_transaction", "Build an investigation package for one transaction: the record, applicable policy sections, supporting "
                                    "documents, approvals, deterministic comparisons (ledger vs receipt, rate vs cap, approval coverage) and related test results.",
                                    InvestigateTransaction),
    "record_findings": spec("record_findings", "Record one or more draft findings for auditor review. Each needs transaction_ids, classification, severity, explanation, "
                            "reason flagged, recommended next step, the test_run_ids that produced it and evidence_refs (evidence_ids from tool results). "
                            "The backend validates every reference.", RecordFindings),
    "request_human_input": spec("request_human_input", "Pause and ask the auditor a question when evidence is missing, policies conflict, or something is ambiguous. "
                                "The run waits until the auditor answers.", RequestHumanInput),
    "generate_audit_workpaper": spec("generate_audit_workpaper", "Generate the draft workpaper. Provide narrative statements with evidence_refs; the backend adds the "
                                     "population, test results, evidence list and findings, validates every citation and labels the draft as AI-generated. "
                                     "Call once at the end.", GenerateWorkpaper),
    "submit_reassessment": spec("submit_reassessment", "Submit your reassessment of the finding after re-examining the records.", SubmitReassessment),
    "submit_investigation_result": spec("submit_investigation_result", "Submit the result of the further investigation.", SubmitInvestigation),
    "submit_section": spec("submit_section", "Submit the revised statements for the workpaper section.", SubmitSection),
    "submit_qa_report": spec("submit_qa_report", "Submit the quality-assurance review.", SubmitQAReport),
    "submit_extraction": spec("submit_extraction", "Submit the extracted fields.", SubmitExtraction),
}
MODELS = {"submit_audit_plan": SubmitAuditPlan, "search_audit_policy": SearchAuditPolicy, "get_financial_transactions": GetFinancialTransactions,
          "reconcile_budget": ReconcileBudget, "run_audit_test": RunAuditTest, "retrieve_supporting_evidence": RetrieveEvidence,
          "investigate_transaction": InvestigateTransaction, "record_findings": RecordFindings, "request_human_input": RequestHumanInput,
          "generate_audit_workpaper": GenerateWorkpaper, "submit_reassessment": SubmitReassessment, "submit_investigation_result": SubmitInvestigation,
          "submit_section": SubmitSection, "submit_qa_report": SubmitQAReport, "submit_extraction": SubmitExtraction}

AUDIT_TOOLS = ["submit_audit_plan", "search_audit_policy", "get_financial_transactions", "reconcile_budget", "run_audit_test",
               "retrieve_supporting_evidence", "investigate_transaction", "record_findings", "request_human_input", "generate_audit_workpaper"]
INVESTIGATION_TOOLS = ["search_audit_policy", "get_financial_transactions", "run_audit_test", "retrieve_supporting_evidence", "investigate_transaction"]

ACTION_TITLES = {
    "submit_audit_plan": "Creating audit plan", "search_audit_policy": "Retrieving policy", "get_financial_transactions": "Loading transactions",
    "reconcile_budget": "Reconciling budgets", "run_audit_test": "Running audit test", "retrieve_supporting_evidence": "Retrieving supporting evidence",
    "investigate_transaction": "Investigating transaction", "record_findings": "Recording findings", "request_human_input": "Requesting auditor input",
    "generate_audit_workpaper": "Generating audit workpaper", "submit_reassessment": "Submitting reassessment",
    "submit_investigation_result": "Submitting investigation result", "submit_section": "Submitting revised section",
    "submit_qa_report": "Submitting QA report", "submit_extraction": "Submitting extraction",
}


def tool_specs(names: list[str]) -> list[dict]:
    return [SPECS[n] for n in names]


def emit(conn, run_id: str | None, engagement_id: str, event_type: str, title: str, detail: str | None = None, tool_name: str | None = None,
         payload: Any = None, status: str = "completed", duration_ms: int | None = None) -> int:
    cur = conn.execute("INSERT INTO agent_events(run_id, engagement_id, event_type, title, detail, tool_name, payload, status, duration_ms, created_at)"
                       " VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (run_id, engagement_id, event_type, title, detail, tool_name, db.j(payload) if payload is not None else None, status, duration_ms, db.now()))
    conn.commit()
    return cur.lastrowid


def _period(scope: Scope, s: str | None) -> tuple[str, str]:
    if not s or s.upper() == scope.financial_year.upper():
        return scope.period
    if ".." in s:
        a, b = s.split("..", 1)
        return a.strip(), b.strip()
    if s.upper().startswith("FY") and s[2:].isdigit():
        y = int(s[2:])
        return f"{y - 1}-07-01", f"{y}-06-30"
    return scope.period


def _title(name: str, args: dict) -> str:
    t = ACTION_TITLES.get(name, name)
    if name == "run_audit_test" and args.get("test_type"):
        return f"Running {audit_tests.TEST_CATALOG.get(args['test_type'], (args['test_type'],))[0].lower()}"
    if name in ("retrieve_supporting_evidence", "investigate_transaction") and args.get("transaction_id"):
        return f"{t}: {args['transaction_id']}"
    if name == "search_audit_policy" and args.get("query"):
        return f"{t}: {args['query'][:70]}"
    return t


def summarize(name: str, out: dict) -> str:
    try:
        if name == "search_audit_policy":
            c = len(out.get("policy_conflicts") or [])
            top = out["results"][0] if out.get("results") else None
            return f"{len(out.get('results', []))} section(s)" + (f"; top: {top['document']} s.{top['section']}" if top else "") + (f"; {c} policy conflict(s)" if c else "")
        if name == "get_financial_transactions":
            return f"{out['count']} transactions, total ${out['total_amount']:,.2f}"
        if name == "run_audit_test":
            return f"{out['test_run_id']}: {out['records_examined']} examined, {out['exceptions_count']} potential exception(s)"
        if name == "retrieve_supporting_evidence":
            return f"{len(out['documents'])} document(s), {len(out['approvals'])} approval(s)" + (f"; missing: {out['missing_evidence'][0]}" if out["missing_evidence"] else "")
        if name == "investigate_transaction":
            return f"{len(out['supporting_documents'])} document(s), {len(out['deterministic_checks'])} check(s), {len(out['related_test_results'])} related test result(s)"
        if name == "reconcile_budget":
            over = [r for r in out["rows"] if (r.get("over_budget") or 0) > 0]
            return f"{len(out['rows'])} group(s); {len(over)} over budget"
        if name == "record_findings":
            return ", ".join(f"{r['finding_id']} ({r.get('support_status', r.get('status'))})" for r in out["recorded"])
        if name == "generate_audit_workpaper":
            q = out["quality"]
            return f"{out['workpaper_id']} created; {len(q['blocking'])} blocking issue(s), {len(q['warnings'])} warning(s)"
    except Exception:
        pass
    return "Completed"


def execute(conn, scope: Scope, name: str, raw: dict, allowed: list[str]) -> tuple[bool, dict, str]:
    """Validate and run one tool. Returns (ok, result_for_model, summary). Errors are returned, never raised."""
    if name not in allowed:
        return False, {"error": f"Tool '{name}' is not available in this run."}, "Tool not allowed"
    try:
        args = MODELS[name].model_validate(raw or {})
    except ValidationError as e:
        msg = "; ".join(f"{'.'.join(str(x) for x in er['loc'])}: {er['msg']}" for er in e.errors()[:5])
        return False, {"error": f"Invalid arguments for {name}: {msg}. Fix the arguments and try again."}, "Invalid arguments"
    a = args.model_dump()
    try:
        if name == "submit_audit_plan":
            conn.execute("UPDATE audit_engagements SET audit_plan = ?, plan_status = 'proposed', updated_at = ? WHERE engagement_id = ?",
                         (db.j(a), db.now(), scope.engagement_id))
            out = {"status": "plan_recorded", "message": "Plan recorded. Awaiting auditor approval of scope."}
        elif name == "search_audit_policy":
            out = search_policy(conn, a["query"], a.get("document_type"), _period(scope, a.get("audit_period")), a["top_k"])
        elif name == "get_financial_transactions":
            out = evidence.get_financial_transactions(conn, scope, a.get("department"), a.get("start_date"), a.get("end_date"), a.get("employee_id"),
                                                      a.get("category"), a.get("transaction_ids"), a["limit"])
        elif name == "reconcile_budget":
            out = evidence.reconcile_budget(conn, scope, a["group_by"], a.get("employee_id"))
        elif name == "run_audit_test":
            if a.get("department") and scope.department and a["department"].lower() != scope.department.lower():
                raise ToolError(f"Department '{a['department']}' is outside the engagement scope.")
            out = audit_tests.run_audit_test(conn, scope, a["test_type"], a.get("transaction_ids"), a.get("parameters"), executed_by="agent")
        elif name == "retrieve_supporting_evidence":
            out = evidence.retrieve_supporting_evidence(conn, scope, a["transaction_id"], a.get("evidence_type"))
        elif name == "investigate_transaction":
            out = evidence.investigate_transaction(conn, scope, a["transaction_id"], a["investigation_question"])
        elif name == "record_findings":
            recorded, errors = [], []
            for f in a["findings"]:
                try:
                    recorded.append(findings.record_finding(conn, scope, f, actor="agent"))
                except ToolError as e:
                    errors.append({"title": f.get("title"), "error": str(e)})
            out = {"recorded": recorded, "errors": errors}
            if not recorded:
                raise ToolError("No findings were recorded: " + "; ".join(e["error"] for e in errors))
        elif name == "generate_audit_workpaper":
            out = workpaper.build_workpaper(conn, scope, a, scope.run_id, actor="agent")
        else:
            out = {"status": "received"}  # submit_* tools are handled by the calling run
        conn.commit()
        return True, out, summarize(name, out)
    except ToolError as e:
        conn.rollback()
        return False, {"error": str(e)}, str(e)
    except Exception as e:  # unexpected failure: report it, never fabricate a result
        conn.rollback()
        return False, {"error": f"The tool failed unexpectedly ({type(e).__name__}). No result was produced."}, f"Tool failure: {type(e).__name__}"


def to_tool_content(out: dict) -> str:
    s = json.dumps(out, default=str)
    if len(s) > config.TOOL_RESULT_MAX_CHARS:
        s = s[: config.TOOL_RESULT_MAX_CHARS] + '... [truncated by the backend; narrow your query to see the rest]"}'
    return s
