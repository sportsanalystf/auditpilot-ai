"""REST API. Demo roles are passed in headers (X-User-Name, X-User-Role); this is a prototype, not real authentication."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from app import config
from app.agents import audit_agent
from app.database import db, seed
from app.rag import retrieval
from app.services import export, metrics
from app.services.llm import LLMError, get_client
from app.tools import audit_tests, documents, evidence, findings, workpaper
from app.tools.context import ToolError, load_scope, scoped_transactions

router = APIRouter(prefix="/api")
ROLES = {"auditor": "Auditor", "audit_manager": "Audit Manager", "finance_manager": "Finance Manager", "administrator": "Administrator"}


class User(BaseModel):
    name: str
    role: str


def user(x_user_name: str | None = Header(None), x_user_role: str | None = Header(None)) -> User:
    role = (x_user_role or "auditor").lower()
    if role not in ROLES:
        raise HTTPException(400, f"Unknown role '{role}'.")
    return User(name=x_user_name or "Jordan Ellis", role=role)


def require(u: User, *roles: str) -> None:
    if u.role not in roles:
        raise HTTPException(403, f"This action needs the {' or '.join(ROLES[r] for r in roles)} role. You are signed in as {ROLES[u.role]}.")


def _err(e: Exception):
    if isinstance(e, (ToolError, audit_agent.RunError, documents.IntakeError, ValueError)):
        raise HTTPException(400, str(e))
    if isinstance(e, LLMError):
        raise HTTPException(502 if e.code not in ("missing_api_key", "invalid_api_key") else 503, {"code": e.code, "message": e.user_message})
    raise e


def _eng(conn, eid: str) -> dict:
    e = db.row(conn.execute("SELECT * FROM audit_engagements WHERE engagement_id = ?", (eid,)).fetchone())
    if not e:
        raise HTTPException(404, f"Engagement {eid} not found.")
    return e


# ---------------------------------------------------------------------------------------------- system
@router.get("/health")
def health():
    return {"status": "ok", "api_key_configured": config.api_key_configured(), "model": config.ANTHROPIC_MODEL, "prompt_version": config.PROMPT_VERSION,
            "max_iterations": config.AGENT_MAX_ITERATIONS, "plan_approval_required": config.REQUIRE_PLAN_APPROVAL}


@router.post("/admin/reset-demo")
def reset_demo(u: User = Depends(user)):
    require(u, "administrator", "auditor")
    seed.reset_database()
    return {"status": "reset"}


# ---------------------------------------------------------------------------------------------- engagements
class EngagementIn(BaseModel):
    name: str = Field(min_length=3)
    organization: str = "Northstar University"
    department: str
    audit_type: str = "Expense reimbursement compliance"
    period_start: str
    period_end: str
    financial_year: str = "FY2026"
    objective: str = Field(min_length=10)
    scope: str = Field(min_length=5)
    responsible_auditor: str | None = None
    audit_manager: str | None = None
    budget_allocation: float | None = None
    applicable_policies: list[str] = []


@router.get("/audits")
def list_audits():
    with db.session() as conn:
        out = []
        for e in db.rows(conn.execute("SELECT * FROM audit_engagements ORDER BY engagement_id")):
            eid = e["engagement_id"]
            try:
                n_tx = len(scoped_transactions(conn, load_scope(conn, eid)))
            except Exception:
                n_tx = 0
            fs = db.rows(conn.execute("SELECT review_status, classification FROM audit_findings WHERE engagement_id = ?", (eid,)))
            wp = db.row(conn.execute("SELECT workpaper_id, status FROM workpapers WHERE engagement_id = ? AND status != 'superseded' ORDER BY version DESC LIMIT 1", (eid,)).fetchone())
            run = db.row(conn.execute("SELECT run_id, status FROM agent_runs WHERE engagement_id = ? AND run_type='audit' ORDER BY started_at DESC LIMIT 1", (eid,)).fetchone())
            out.append({**{k: e[k] for k in ("engagement_id", "name", "organization", "department", "audit_type", "period_start", "period_end", "financial_year",
                                             "status", "responsible_auditor", "audit_manager", "budget_allocation", "created_at")},
                        "transactions": n_tx, "findings": len(fs), "exceptions": sum(1 for f in fs if f["review_status"] != "rejected" and f["classification"] != "no_exception"),
                        "pending_review": sum(1 for f in fs if f["review_status"] == "pending"), "workpaper": wp, "last_run": run})
        return out


@router.post("/audits")
def create_audit(body: EngagementIn, u: User = Depends(user)):
    require(u, "auditor", "administrator", "audit_manager")
    if body.period_start > body.period_end:
        raise HTTPException(400, "period_start must be before period_end.")
    with db.session() as conn:
        eid = db.next_id(conn, "audit_engagements", "engagement_id", "ENG-", 3)
        ts = db.now()
        conn.execute("INSERT INTO audit_engagements(engagement_id, name, organization, department, audit_type, period_start, period_end, financial_year, objective, scope,"
                     " responsible_auditor, audit_manager, status, budget_allocation, applicable_policies, policy_decisions, created_at, updated_at)"
                     " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (eid, body.name, body.organization, body.department, body.audit_type, body.period_start, body.period_end, body.financial_year, body.objective,
                      body.scope, body.responsible_auditor or u.name, body.audit_manager, "planning", body.budget_allocation, db.j(body.applicable_policies), "{}", ts, ts))
        # policies are organisation-wide: attach them; transaction evidence is attached when uploaded or linked
        for (ev,) in conn.execute("SELECT evidence_id FROM evidence_documents WHERE document_type IN ('policy')"):
            conn.execute("INSERT OR IGNORE INTO engagement_documents VALUES (?,?,?,?,?)", (eid, ev, 1, "policy", ts))
        db.log_action(conn, u.name, u.role, "engagement_created", eid, "engagement", eid, after=body.model_dump())
        return {"engagement_id": eid}


@router.post("/audits/{eid}/attach-org-data")
def attach_org_data(eid: str, u: User = Depends(user)):
    """Attach the organisation's existing ledger, budgets, approvals and receipts in this engagement's scope."""
    with db.session() as conn:
        e = _eng(conn, eid)
        dept = None if (e["department"] or "").lower().startswith("all") else e["department"]
        n = 0
        for ev, dtype in conn.execute("SELECT ed.evidence_id, ed.document_type FROM evidence_documents ed LEFT JOIN transactions t ON t.transaction_id = ed.transaction_id "
                                      "WHERE ed.transaction_id IS NULL OR ? IS NULL OR t.department = ?", (dept, dept)).fetchall():
            conn.execute("INSERT OR IGNORE INTO engagement_documents VALUES (?,?,?,?,?)", (eid, ev, 1, dtype, db.now()))
            n += 1
        db.log_action(conn, u.name, u.role, "org_data_attached", eid, "engagement", eid, after={"documents": n})
        return {"attached": n}


@router.get("/audits/{eid}")
def get_audit(eid: str):
    with db.session() as conn:
        e = _eng(conn, eid)
        scope = load_scope(conn, eid)
        pop = scoped_transactions(conn, scope)
        docs = db.rows(conn.execute("SELECT d.evidence_id, d.document_type, d.file_name, d.file_type, d.size_bytes, d.uploaded_at, d.uploaded_by, d.extraction_status, d.flags,"
                                    " d.transaction_id, ed.included FROM evidence_documents d JOIN engagement_documents ed ON ed.evidence_id = d.evidence_id "
                                    "WHERE ed.engagement_id = ? ORDER BY d.document_type, d.evidence_id", (eid,)))
        runs = db.rows(conn.execute("SELECT run_id, run_type, target_id, status, started_at, ended_at, iterations, tool_calls, input_tokens, output_tokens, cost_usd, error, summary "
                                    "FROM agent_runs WHERE engagement_id = ? ORDER BY started_at DESC", (eid,)))
        reqs = db.rows(conn.execute("SELECT * FROM human_requests WHERE engagement_id = ? AND status = 'open'", (eid,)))
        log = db.rows(conn.execute("SELECT * FROM audit_log WHERE engagement_id = ? ORDER BY id DESC LIMIT 50", (eid,)))
        return {**e, "population": {"transactions": len(pop), "total_amount": round(sum(t["amount"] for t in pop), 2)},
                "documents": docs, "runs": runs, "open_requests": reqs, "approval_history": log,
                "policy_conflicts": retrieval.rule_conflicts(conn, scope.period)}


@router.patch("/audits/{eid}")
def update_audit(eid: str, body: dict[str, Any], u: User = Depends(user)):
    require(u, "auditor", "administrator", "audit_manager")
    allowed = {"name", "objective", "scope", "audit_manager", "responsible_auditor", "budget_allocation", "status"}
    with db.session() as conn:
        before = _eng(conn, eid)
        upd = {k: v for k, v in body.items() if k in allowed}
        if not upd:
            raise HTTPException(400, "Nothing to update.")
        conn.execute(f"UPDATE audit_engagements SET {', '.join(k + ' = ?' for k in upd)}, updated_at = ? WHERE engagement_id = ?", list(upd.values()) + [db.now(), eid])
        db.log_action(conn, u.name, u.role, "engagement_updated", eid, "engagement", eid, before={k: before[k] for k in upd}, after=upd)
        return {"status": "updated"}


@router.post("/audits/{eid}/upload")
async def upload(eid: str, files: list[UploadFile] = File(...), category: str | None = Form(None), transaction_id: str | None = Form(None),
                 u: User = Depends(user)):
    require(u, "auditor", "finance_manager", "administrator")
    results = []
    with db.session() as conn:
        _eng(conn, eid)
        if not files:
            raise HTTPException(400, "No files were uploaded.")
        for f in files:
            name = Path(f.filename or "upload").name
            safe = re.sub(r"[^A-Za-z0-9._ -]+", "_", name)
            content = await f.read()
            try:
                if Path(safe).suffix.lower() not in config.ALLOWED_EXTENSIONS:
                    raise documents.IntakeError(f"{name}: unsupported file type. Upload PDF, CSV, XLSX, DOCX or TXT.")
                rel = f"uploads/{eid}/{db.now().replace(':', '')[:15]}_{safe}"
                path = config.DATA_DIR / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
                if transaction_id:
                    load_scope(conn, eid)
                doc = documents.register_document(conn, content=content, file_name=safe, rel_path=rel, uploaded_by=u.name, engagement_id=eid,
                                                  document_type=category or None, transaction_id=transaction_id or None)
                processed = documents.process_structured(conn, doc)
                conn.commit()
                db.log_action(conn, u.name, u.role, "evidence_uploaded", eid, "evidence", doc["evidence_id"], after={"file": safe, "type": doc["document_type"]})
                results.append({"file": name, "ok": True, "evidence_id": doc["evidence_id"], "document_type": doc["document_type"],
                                "extraction_status": doc["extraction_status"], "flags": doc["flags"], "transaction_id": doc["transaction_id"],
                                "extracted_fields": doc["extracted_fields"], "processing": processed})
            except documents.IntakeError as e:
                results.append({"file": name, "ok": False, "error": str(e)})
        return {"results": results}


@router.patch("/audits/{eid}/documents/{ev}")
def set_document(eid: str, ev: str, body: dict[str, Any], u: User = Depends(user)):
    require(u, "auditor", "administrator")
    with db.session() as conn:
        if "included" in body:
            conn.execute("UPDATE engagement_documents SET included = ? WHERE engagement_id = ? AND evidence_id = ?", (1 if body["included"] else 0, eid, ev))
            db.log_action(conn, u.name, u.role, "evidence_included" if body["included"] else "evidence_excluded", eid, "evidence", ev)
        if body.get("document_type"):
            conn.execute("UPDATE evidence_documents SET document_type = ? WHERE evidence_id = ?", (body["document_type"], ev))
        if "transaction_id" in body:
            conn.execute("UPDATE evidence_documents SET transaction_id = ? WHERE evidence_id = ?", (body["transaction_id"] or None, ev))
            db.log_action(conn, u.name, u.role, "evidence_linked", eid, "evidence", ev, after={"transaction_id": body["transaction_id"]})
        return {"status": "updated"}


@router.get("/refs/resolve")
def resolve_ref(ref: str):
    """Resolve one evidence reference (TXN:, POL:, DOC:, ...) for the citation viewer."""
    from app.tools import validation
    with db.session() as conn:
        return validation.resolve_ref(conn, ref)


@router.get("/documents/{ev}")
def get_document(ev: str):
    with db.session() as conn:
        d = db.row(conn.execute("SELECT * FROM evidence_documents WHERE evidence_id = ?", (ev,)).fetchone())
        if not d:
            raise HTTPException(404, "Document not found.")
        d.pop("pages", None)
        d["text"] = (d.get("text") or "")[:20000]
        return d


@router.get("/documents/{ev}/file")
def document_file(ev: str):
    with db.session() as conn:
        d = db.row(conn.execute("SELECT file_path, file_name FROM evidence_documents WHERE evidence_id = ?", (ev,)).fetchone())
    if not d or not (config.DATA_DIR / d["file_path"]).exists():
        raise HTTPException(404, "File not found.")
    return FileResponse(config.DATA_DIR / d["file_path"], filename=d["file_name"])


@router.get("/documents/{ev}/page/{page}")
def document_page(ev: str, page: int, highlight: str | None = None):
    with db.session() as conn:
        try:
            png = export.render_page_png(conn, ev, page, highlight)
        except ValueError as e:
            raise HTTPException(400, str(e))
    return Response(png, media_type="image/png")


class FieldCorrection(BaseModel):
    field: str
    value: Any
    reason: str = Field(min_length=3)


@router.patch("/documents/{ev}/fields")
def correct_field(ev: str, body: FieldCorrection, u: User = Depends(user)):
    require(u, "auditor", "finance_manager")
    with db.session() as conn:
        d = db.row(conn.execute("SELECT extracted_fields, corrections FROM evidence_documents WHERE evidence_id = ?", (ev,)).fetchone())
        if not d:
            raise HTTPException(404, "Document not found.")
        fields = d["extracted_fields"] or {}
        corr = d["corrections"] or []
        corr.append({"field": body.field, "original": fields.get(body.field), "corrected": body.value, "reason": body.reason, "by": u.name, "at": db.now()})
        fields[body.field] = body.value
        conn.execute("UPDATE evidence_documents SET extracted_fields = ?, corrections = ? WHERE evidence_id = ?", (db.j(fields), db.j(corr), ev))
        db.log_action(conn, u.name, u.role, "extraction_corrected", None, "evidence", ev, before={body.field: corr[-1]["original"]}, after={body.field: body.value})
        return {"status": "corrected", "corrections": corr}


@router.post("/documents/{ev}/extract-ai")
def extract_ai(ev: str, u: User = Depends(user)):
    try:
        return audit_agent.ai_extract(ev, u.name)
    except Exception as e:
        _err(e)


# ---------------------------------------------------------------------------------------------- agent runs
class RunIn(BaseModel):
    instruction: str | None = None


@router.post("/audits/{eid}/run-agent")
def run_agent(eid: str, body: RunIn | None = None, u: User = Depends(user)):
    require(u, "auditor")
    if not config.api_key_configured() and not hasattr(get_client(), "script"):
        raise HTTPException(503, {"code": "missing_api_key", "message": "No Anthropic API key is configured. Add ANTHROPIC_API_KEY to backend/.env and restart the server."})
    try:
        return {"run_id": audit_agent.start_run(eid, "audit", payload={"instruction": body.instruction if body else None}, started_by=u.name)}
    except Exception as e:
        _err(e)


@router.get("/audits/{eid}/runs")
def runs(eid: str):
    with db.session() as conn:
        return db.rows(conn.execute("SELECT run_id, run_type, target_id, status, started_at, ended_at, iterations, tool_calls, input_tokens, output_tokens, cost_usd, model, error, summary "
                                    "FROM agent_runs WHERE engagement_id = ? ORDER BY started_at DESC", (eid,)))


@router.get("/runs/{run_id}")
def get_run(run_id: str):
    with db.session() as conn:
        r = db.row(conn.execute("SELECT * FROM agent_runs WHERE run_id = ?", (run_id,)).fetchone())
        if not r:
            raise HTTPException(404, "Run not found.")
        r.pop("state", None)
        return r


@router.post("/runs/{run_id}/cancel")
def cancel(run_id: str, u: User = Depends(user)):
    audit_agent.cancel_run(run_id)
    return {"status": "cancelling"}


@router.get("/audits/{eid}/agent-events")
def events(eid: str, after: int = 0, run_id: str | None = None):
    with db.session() as conn:
        sql = "SELECT * FROM agent_events WHERE engagement_id = ? AND id > ?"
        p: list = [eid, after]
        if run_id:
            sql += " AND run_id = ?"
            p.append(run_id)
        evs = db.rows(conn.execute(sql + " ORDER BY id LIMIT 500", p))
        # running events can change after creation: also return the latest state of any event still marked running
        running = db.rows(conn.execute("SELECT * FROM agent_events WHERE engagement_id = ? AND status = 'running' AND id <= ?", (eid, after)))
        reqs = db.rows(conn.execute("SELECT * FROM human_requests WHERE engagement_id = ? AND status = 'open'", (eid,)))
        run = db.row(conn.execute("SELECT run_id, run_type, status, iterations, tool_calls, input_tokens, output_tokens, cost_usd, error, started_at, ended_at "
                                  "FROM agent_runs WHERE engagement_id = ? ORDER BY started_at DESC LIMIT 1", (eid,)).fetchone())
        return {"events": evs, "updated": running, "open_requests": reqs, "latest_run": run}


@router.get("/audits/{eid}/event-updates")
def event_updates(eid: str, ids: str = ""):
    with db.session() as conn:
        id_list = [int(i) for i in ids.split(",") if i.strip().isdigit()][:200]
        if not id_list:
            return []
        return db.rows(conn.execute(f"SELECT * FROM agent_events WHERE id IN ({','.join('?' * len(id_list))})", id_list))


class RespondIn(BaseModel):
    response: str = ""
    selected_option: str | None = None
    selected_rule_id: str | None = None
    uploaded_evidence_id: str | None = None


@router.post("/requests/{rid}/respond")
def respond(rid: str, body: RespondIn, u: User = Depends(user)):
    require(u, "auditor", "audit_manager")
    try:
        return audit_agent.respond(rid, body.response, body.selected_option, u.name, u.role, body.selected_rule_id, body.uploaded_evidence_id)
    except Exception as e:
        _err(e)


# ---------------------------------------------------------------------------------------------- findings
@router.get("/audits/{eid}/findings")
def list_findings(eid: str):
    with db.session() as conn:
        fs = db.rows(conn.execute("SELECT f.*, e.employee_name FROM audit_findings f LEFT JOIN employees e ON e.employee_id = f.employee_id WHERE f.engagement_id = ? ORDER BY f.finding_id", (eid,)))
        return fs


@router.get("/findings/{fid}")
def get_finding(fid: str):
    with db.session() as conn:
        f = db.row(conn.execute("SELECT f.*, e.employee_name FROM audit_findings f LEFT JOIN employees e ON e.employee_id = f.employee_id WHERE finding_id = ?", (fid,)).fetchone())
        if not f:
            raise HTTPException(404, "Finding not found.")
        tx = db.rows(conn.execute(f"SELECT * FROM transactions WHERE transaction_id IN ({','.join('?' * len(f['transaction_ids'] or [''])) or 'NULL'})", f["transaction_ids"] or [""]))
        tests = db.rows(conn.execute(f"SELECT test_run_id, test_type, test_name, results FROM audit_tests WHERE test_run_id IN ({','.join('?' * len(f['test_run_ids'] or ['']))})", f["test_run_ids"] or [""]))
        for t in tests:
            res = t.pop("results")
            t["criteria"] = res.get("criteria")
            t["exceptions"] = [x for x in res.get("exceptions", []) if set(x.get("transaction_ids", [])) & set(f["transaction_ids"] or [])]
            t["records_examined"] = res.get("records_examined")
        versions = db.rows(conn.execute("SELECT * FROM finding_versions WHERE finding_id = ? ORDER BY id", (fid,)))
        reviews = db.rows(conn.execute("SELECT * FROM human_reviews WHERE finding_id = ? ORDER BY id", (fid,)))
        runs_ = db.rows(conn.execute("SELECT run_id, run_type, status, started_at, ended_at, error FROM agent_runs WHERE target_id = ? ORDER BY started_at", (fid,)))
        return {**f, "transactions": tx, "tests": tests, "versions": versions, "reviews": reviews, "runs": runs_}


class ReviewIn(BaseModel):
    decision: str
    feedback: str | None = None
    edits: dict[str, Any] | None = None
    reassess: bool = True


@router.post("/findings/{fid}/review")
def review(fid: str, body: ReviewIn, u: User = Depends(user)):
    require(u, "auditor", "audit_manager")
    with db.session() as conn:
        try:
            f = findings.review_finding(conn, fid, body.decision, u.name, u.role, body.feedback, body.edits)
        except Exception as e:
            _err(e)
    run_id = None
    if body.decision == "rejected" and body.reassess and (config.api_key_configured() or hasattr(get_client(), "script")):
        try:
            run_id = audit_agent.start_run(f["engagement_id"], "reassess", fid, {"feedback": body.feedback}, started_by=u.name)
        except Exception as e:
            _err(e)
    return {"finding": f, "reassessment_run_id": run_id,
            "note": None if run_id or body.decision != "rejected" else "Decision saved. The agent could not reassess because no API key is configured."}


class InvestigateIn(BaseModel):
    question: str = Field(min_length=5)


@router.post("/findings/{fid}/investigate")
def investigate(fid: str, body: InvestigateIn, u: User = Depends(user)):
    require(u, "auditor", "audit_manager")
    with db.session() as conn:
        f = db.row(conn.execute("SELECT engagement_id, review_status FROM audit_findings WHERE finding_id = ?", (fid,)).fetchone())
        if not f:
            raise HTTPException(404, "Finding not found.")
        findings.review_finding(conn, fid, "needs_investigation", u.name, u.role, body.question)
    try:
        return {"run_id": audit_agent.start_run(f["engagement_id"], "investigate", fid, {"question": body.question}, started_by=u.name)}
    except Exception as e:
        _err(e)


class ManagementResponse(BaseModel):
    response: str = Field(min_length=3)


@router.post("/findings/{fid}/management-response")
def management_response(fid: str, body: ManagementResponse, u: User = Depends(user)):
    require(u, "finance_manager", "auditor")
    with db.session() as conn:
        conn.execute("UPDATE audit_findings SET management_response = ?, updated_at = ? WHERE finding_id = ?", (body.response, db.now(), fid))
        db.log_action(conn, u.name, u.role, "management_response", None, "finding", fid, after={"response": body.response})
        return {"status": "saved"}


# ---------------------------------------------------------------------------------------------- tests / data
@router.get("/tests/catalog")
def test_catalog():
    return [{"test_type": k, "name": v[0], "description": v[1]} for k, v in audit_tests.TEST_CATALOG.items()]


class TestRunIn(BaseModel):
    test_types: list[str] = Field(min_length=1)
    parameters: dict[str, Any] | None = None


@router.post("/audits/{eid}/tests/run")
def run_tests(eid: str, body: TestRunIn, u: User = Depends(user)):
    require(u, "auditor")
    out = []
    with db.session() as conn:
        scope = load_scope(conn, eid, actor=u.name)
        for t in body.test_types:
            try:
                out.append(audit_tests.run_audit_test(conn, scope, t, None, body.parameters, executed_by=u.name))
            except ToolError as e:
                out.append({"test_type": t, "error": str(e)})
        db.log_action(conn, u.name, u.role, "audit_tests_run", eid, "audit_test", None, after={"tests": body.test_types, "parameters": body.parameters})
    return out


@router.get("/audits/{eid}/tests")
def list_tests(eid: str):
    with db.session() as conn:
        return db.rows(conn.execute("SELECT * FROM audit_tests WHERE engagement_id = ? ORDER BY test_run_id DESC", (eid,)))


@router.get("/audits/{eid}/transactions")
def transactions(eid: str, employee_id: str | None = None, category: str | None = None, start_date: str | None = None, end_date: str | None = None,
                 q: str | None = None):
    with db.session() as conn:
        scope = load_scope(conn, eid)
        try:
            res = evidence.get_financial_transactions(conn, scope, None, start_date, end_date, employee_id, category, None, 150)
        except ToolError as e:
            raise HTTPException(400, str(e))
        recs = res["records"]
        if q:
            ql = q.lower()
            recs = [r for r in recs if ql in json.dumps(r).lower()]
        flagged = {}
        for f in db.rows(conn.execute("SELECT finding_id, transaction_ids, review_status, classification FROM audit_findings WHERE engagement_id = ?", (eid,))):
            for t in f["transaction_ids"] or []:
                flagged.setdefault(t, []).append(f)
        for r in recs:
            r["findings"] = flagged.get(r["transaction_id"], [])
        return {**res, "records": recs}


@router.get("/audits/{eid}/reconciliation")
def reconciliation(eid: str, group_by: str = "employee"):
    with db.session() as conn:
        try:
            return evidence.reconcile_budget(conn, load_scope(conn, eid), group_by)
        except ToolError as e:
            raise HTTPException(400, str(e))


@router.get("/audits/{eid}/budget-changes")
def budget_changes(eid: str):
    with db.session() as conn:
        return db.rows(conn.execute("SELECT * FROM budget_changes ORDER BY change_id"))


# ---------------------------------------------------------------------------------------------- policies
@router.get("/policies")
def policies(period_start: str = "2025-07-01", period_end: str = "2026-06-30"):
    with db.session() as conn:
        docs = db.rows(conn.execute("SELECT d.*, (SELECT COUNT(*) FROM policy_chunks c WHERE c.doc_key = d.doc_key) chunks FROM policy_documents d ORDER BY doc_id, effective_from"))
        rules = db.rows(conn.execute("SELECT * FROM policy_rules ORDER BY rule_id"))
        return {"documents": docs, "rules": rules, "conflicts": retrieval.rule_conflicts(conn, (period_start, period_end))}


@router.get("/policies/{doc_key}")
def policy(doc_key: str):
    with db.session() as conn:
        d = db.row(conn.execute("SELECT * FROM policy_documents WHERE doc_key = ?", (doc_key,)).fetchone())
        if not d:
            raise HTTPException(404, "Policy not found.")
        return {**d, "chunks": db.rows(conn.execute("SELECT * FROM policy_chunks WHERE doc_key = ? ORDER BY page, section", (doc_key,)))}


class RuleUpdate(BaseModel):
    value: float | None = None
    status: str | None = None
    applies_to: str | None = None
    effective_to: str | None = None


@router.patch("/policies/rules/{rule_id}")
def update_rule(rule_id: str, body: RuleUpdate, u: User = Depends(user)):
    require(u, "administrator")
    with db.session() as conn:
        before = db.row(conn.execute("SELECT * FROM policy_rules WHERE rule_id = ?", (rule_id,)).fetchone())
        if not before:
            raise HTTPException(404, "Rule not found.")
        upd = {k: v for k, v in body.model_dump().items() if v is not None}
        if "status" in upd and upd["status"] not in ("active", "proposed", "retired"):
            raise HTTPException(400, "status must be active, proposed or retired.")
        conn.execute(f"UPDATE policy_rules SET {', '.join(k + ' = ?' for k in upd)}, updated_by = ?, updated_at = ? WHERE rule_id = ?",
                     list(upd.values()) + [u.name, db.now(), rule_id])
        db.log_action(conn, u.name, u.role, "policy_rule_updated", None, "policy_rule", rule_id, before={k: before[k] for k in upd}, after=upd)
        return db.row(conn.execute("SELECT * FROM policy_rules WHERE rule_id = ?", (rule_id,)).fetchone())


class PolicySearch(BaseModel):
    query: str
    period_start: str = "2025-07-01"
    period_end: str = "2026-06-30"
    document_type: str | None = None


@router.post("/policies/search")
def policy_search(body: PolicySearch):
    with db.session() as conn:
        return retrieval.search_policy(conn, body.query, body.document_type, (body.period_start, body.period_end), 6)


@router.post("/policies/upload")
async def policy_upload(file: UploadFile = File(...), u: User = Depends(user)):
    require(u, "administrator")
    name = re.sub(r"[^A-Za-z0-9._ -]+", "_", Path(file.filename or "policy.pdf").name)
    content = await file.read()
    with db.session() as conn:
        try:
            if Path(name).suffix.lower() not in (".pdf", ".docx", ".txt"):
                raise documents.IntakeError("Policies must be PDF, DOCX or TXT.")
            rel = f"uploads/policies/{name}"
            (config.DATA_DIR / rel).parent.mkdir(parents=True, exist_ok=True)
            (config.DATA_DIR / rel).write_bytes(content)
            doc = documents.register_document(conn, content=content, file_name=name, rel_path=rel, uploaded_by=u.name, document_type="policy")
            res = documents.ingest_policy(conn, doc)
            for (eid,) in conn.execute("SELECT engagement_id FROM audit_engagements"):
                conn.execute("INSERT OR IGNORE INTO engagement_documents VALUES (?,?,?,?,?)", (eid, doc["evidence_id"], 1, "policy", db.now()))
            conn.commit()
            retrieval.rebuild_index(conn)
            db.log_action(conn, u.name, u.role, "policy_uploaded", None, "policy", res["doc_key"], after=res)
            return res
        except documents.IntakeError as e:
            raise HTTPException(400, str(e))


# ---------------------------------------------------------------------------------------------- workpapers
def _latest_wp(conn, eid: str) -> dict | None:
    return db.row(conn.execute("SELECT * FROM workpapers WHERE engagement_id = ? ORDER BY version DESC LIMIT 1", (eid,)).fetchone())


@router.get("/audits/{eid}/workpaper")
def get_wp(eid: str, version: int | None = None):
    with db.session() as conn:
        w = db.row(conn.execute("SELECT * FROM workpapers WHERE engagement_id = ? AND version = ?", (eid, version)).fetchone()) if version else _latest_wp(conn, eid)
        if not w:
            return {"workpaper": None, "versions": []}
        versions = db.rows(conn.execute("SELECT workpaper_id, version, status, created_at, preparer, reviewer FROM workpapers WHERE engagement_id = ? ORDER BY version", (eid,)))
        revs = db.rows(conn.execute("SELECT * FROM workpaper_revisions WHERE workpaper_id = ? ORDER BY id DESC", (w["workpaper_id"],)))
        return {"workpaper": w, "quality": workpaper.quality_checks(conn, w["workpaper_id"]), "versions": versions, "revisions": revs}


class GenerateIn(BaseModel):
    mode: str = "agent"
    instruction: str | None = None


@router.post("/audits/{eid}/workpaper/generate")
def generate_wp(eid: str, body: GenerateIn, u: User = Depends(user)):
    require(u, "auditor")
    if body.mode == "deterministic":
        with db.session() as conn:
            scope = load_scope(conn, eid)
            r = workpaper.build_workpaper(conn, scope, None, None, actor=u.name)
            db.log_action(conn, u.name, u.role, "workpaper_generated_deterministic", eid, "workpaper", r["workpaper_id"])
            return {"workpaper_id": r["workpaper_id"], "mode": "deterministic"}
    try:
        return {"run_id": audit_agent.start_run(eid, "draft_workpaper", None, {"instruction": body.instruction}, started_by=u.name), "mode": "agent"}
    except Exception as e:
        _err(e)


class StatementEdit(BaseModel):
    section_key: str
    text: str = Field(min_length=2)
    refs: list[str] | None = None


@router.patch("/workpapers/{wp}/statements/{sid}")
def edit_statement(wp: str, sid: str, body: StatementEdit, u: User = Depends(user)):
    require(u, "auditor")
    with db.session() as conn:
        try:
            return workpaper.edit_statement(conn, wp, body.section_key, sid, body.text, u.name, u.role, body.refs)
        except Exception as e:
            _err(e)


class ResolveIn(BaseModel):
    section_key: str
    note: str


@router.post("/workpapers/{wp}/statements/{sid}/resolve")
def resolve(wp: str, sid: str, body: ResolveIn, u: User = Depends(user)):
    require(u, "auditor", "audit_manager")
    with db.session() as conn:
        try:
            return workpaper.resolve_statement(conn, wp, body.section_key, sid, body.note, u.name, u.role)
        except Exception as e:
            _err(e)


class AcceptIn(BaseModel):
    accepted: bool = True


@router.post("/workpapers/{wp}/sections/{key}/accept")
def accept(wp: str, key: str, body: AcceptIn, u: User = Depends(user)):
    require(u, "auditor")
    with db.session() as conn:
        try:
            return workpaper.set_section_accepted(conn, wp, key, body.accepted, u.name, u.role)
        except Exception as e:
            _err(e)


class ReviseIn(BaseModel):
    instruction: str = Field(min_length=5)


@router.post("/workpapers/{wp}/sections/{key}/revise")
def revise(wp: str, key: str, body: ReviseIn, u: User = Depends(user)):
    require(u, "auditor")
    with db.session() as conn:
        w = workpaper.get_workpaper(conn, wp)
        if w["locked"]:
            raise HTTPException(400, "This workpaper is signed and locked.")
    try:
        return {"run_id": audit_agent.start_run(w["engagement_id"], "revise_section", wp, {"workpaper_id": wp, "section_key": key, "instruction": body.instruction}, started_by=u.name)}
    except Exception as e:
        _err(e)


@router.post("/workpapers/{wp}/qa")
def qa(wp: str, u: User = Depends(user)):
    with db.session() as conn:
        w = workpaper.get_workpaper(conn, wp)
    try:
        return audit_agent.quality_review(w["engagement_id"], wp, u.name)
    except Exception as e:
        _err(e)


class SignIn(BaseModel):
    name: str
    conclusion: str
    attestation: bool


@router.post("/workpapers/{wp}/sign")
def sign(wp: str, body: SignIn, u: User = Depends(user)):
    with db.session() as conn:
        try:
            return workpaper.sign_preparer(conn, wp, body.name, u.role, body.conclusion, body.attestation)
        except Exception as e:
            _err(e)


class ManagerIn(BaseModel):
    approve: bool
    comments: str | None = None
    name: str | None = None


@router.post("/workpapers/{wp}/manager")
def manager(wp: str, body: ManagerIn, u: User = Depends(user)):
    with db.session() as conn:
        try:
            return workpaper.manager_decision(conn, wp, body.name or u.name, u.role, body.approve, body.comments)
        except Exception as e:
            _err(e)


class RevisionIn(BaseModel):
    reason: str


@router.post("/workpapers/{wp}/revision")
def revision(wp: str, body: RevisionIn, u: User = Depends(user)):
    require(u, "auditor", "audit_manager")
    with db.session() as conn:
        try:
            return workpaper.new_revision(conn, wp, u.name, u.role, body.reason)
        except Exception as e:
            _err(e)


@router.get("/audits/{eid}/workpaper/export")
def export_wp(eid: str, format: str = Query("docx", pattern="^(docx|pdf|xlsx)$"), kind: str = Query("workpaper", pattern="^(workpaper|report)$"),
              version: int | None = None, u: User = Depends(user)):
    with db.session() as conn:
        w = db.row(conn.execute("SELECT * FROM workpapers WHERE engagement_id = ? AND version = ?", (eid, version)).fetchone()) if version else _latest_wp(conn, eid)
        if not w:
            raise HTTPException(404, "No workpaper has been generated yet.")
        if format == "xlsx":
            path = export.to_xlsx(conn, w["workpaper_id"])
        elif format == "docx":
            path = export.to_docx(conn, w["workpaper_id"], kind)
        else:
            path = export.to_pdf(conn, w["workpaper_id"], kind)
        db.log_action(conn, u.name, u.role, f"exported_{kind}_{format}", eid, "workpaper", w["workpaper_id"])
    media = {"docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "pdf": "application/pdf",
             "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}[format]
    return FileResponse(path, media_type=media, filename=path.name)


# ---------------------------------------------------------------------------------------------- analytics
@router.get("/dashboard")
def dashboard():
    with db.session() as conn:
        return metrics.dashboard(conn)


@router.get("/analytics")
def analytics():
    with db.session() as conn:
        return metrics.analytics(conn)


@router.get("/usage")
def usage():
    with db.session() as conn:
        return metrics.usage(conn)


@router.get("/roi")
def roi(audits_per_year: float | None = None, workpapers_per_audit: float | None = None, manual_hours_per_workpaper: float | None = None,
        hourly_cost: float | None = None, time_saved_pct: float | None = None, subscription_cost: float | None = None, ai_cost_per_workpaper: float | None = None):
    with db.session() as conn:
        return metrics.roi(conn, {k: v for k, v in locals().items() if k != "conn"})


@router.get("/audit-log")
def audit_log(engagement_id: str | None = None, limit: int = 200):
    with db.session() as conn:
        if engagement_id:
            return db.rows(conn.execute("SELECT * FROM audit_log WHERE engagement_id = ? ORDER BY id DESC LIMIT ?", (engagement_id, limit)))
        return db.rows(conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)))
