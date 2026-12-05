"""Human review, workpaper quality gate, sign-off, uploads and the agent loop mechanics.

The agent-loop tests use ScriptedClient, a test double that replays fixed model responses so the loop's control flow
(validation, tool errors, pause/resume, limits) can be tested without network access. The application itself always
calls the real Anthropic API.
"""
import time

import pytest
from fastapi.testclient import TestClient

from app import config
from app.agents import audit_agent
from app.database import db
from app.services import llm
from app.services.llm import LLMError
from app.tools import audit_tests, findings, workpaper
from fake_llm import ScriptedClient, text, tool

H = {"X-User-Name": "Jordan Ellis", "X-User-Role": "auditor"}


def _finding(conn, scope, **kw):
    tr = audit_tests.run_audit_test(conn, scope, "duplicate_detection")["test_run_id"]
    base = {"transaction_ids": ["T-1017", "T-1018"], "exception_type": "potential_duplicate", "classification": "potential_exception", "severity": "medium",
            "title": "Possible duplicate Amtrak claims", "explanation": "Same amount two days apart", "reason_flagged": "duplicate test",
            "recommended_next_step": "Check tickets", "test_run_ids": [tr], "evidence_refs": ["TXN:T-1017", "TXN:T-1018"]}
    base.update(kw)
    r = findings.record_finding(conn, scope, base)
    conn.commit()
    return r["finding_id"]


# 9 human rejection persisted, history preserved, agent cannot override
def test_human_rejection_persisted_and_history_kept(conn, scope):
    fid = _finding(conn, scope)
    findings.review_finding(conn, fid, "rejected", "Jordan Ellis", "auditor", "Outbound and return legs with different tickets.")
    conn.commit()
    f = db.row(conn.execute("SELECT * FROM audit_findings WHERE finding_id=?", (fid,)).fetchone())
    assert f["review_status"] == "rejected"
    rev = db.row(conn.execute("SELECT * FROM human_reviews WHERE finding_id=?", (fid,)).fetchone())
    assert rev["decision"] == "rejected" and "return legs" in rev["feedback"]
    findings.apply_agent_reassessment(conn, fid, {"agent_assessment": "agree_with_auditor", "revised_classification": "no_exception",
                                                  "explanation_of_previous_error": "Treated two legs as one", "revised_explanation": "Distinct tickets",
                                                  "evidence_refs": ["DOC:EV-1017", "DOC:EV-1018"]}, "RUN-T")
    conn.commit()
    f = db.row(conn.execute("SELECT * FROM audit_findings WHERE finding_id=?", (fid,)).fetchone())
    assert f["review_status"] == "rejected" and f["classification"] == "no_exception"
    versions = conn.execute("SELECT COUNT(*) FROM finding_versions WHERE finding_id=?", (fid,)).fetchone()[0]
    assert versions >= 3  # created, before decision, before reassessment
    # re-recording by the agent cannot change a human-decided finding
    r = findings.record_finding(conn, scope, {"transaction_ids": ["T-1017", "T-1018"], "exception_type": "potential_duplicate", "classification": "verified_exception",
                                              "severity": "high", "title": "x", "explanation": "x", "reason_flagged": "x", "recommended_next_step": "x"})
    assert r["status"] == "unchanged"


def test_rejection_requires_feedback(conn, scope):
    fid = _finding(conn, scope)
    with pytest.raises(Exception):
        findings.review_finding(conn, fid, "rejected", "J", "auditor", "")


def test_signoff_blocked_until_resolved_then_locked(conn, scope):
    fid = _finding(conn, scope)
    wp = workpaper.build_workpaper(conn, scope, {"audit_objective": {"text": "Assess"}, "audit_scope": {"text": "CS"},
                                                 "audit_criteria": [{"text": "An invented criterion", "evidence_refs": ["POL:POL-NOPE@1#1"]}],
                                                 "draft_conclusion": "exceptions_identified", "conclusion_text": "Exceptions"}, None)["workpaper_id"]
    conn.commit()
    q = workpaper.quality_checks(conn, wp)
    assert any("Unsupported AI statement" in i["message"] for i in q["blocking"]) and any(fid in i["message"] for i in q["blocking"])
    with pytest.raises(Exception):
        workpaper.set_section_accepted(conn, wp, "audit_criteria", True, "J", "auditor")
    with pytest.raises(Exception):
        workpaper.sign_preparer(conn, wp, "Jordan Ellis", "auditor", "exceptions_identified", True)
    workpaper.edit_statement(conn, wp, "audit_criteria", "S-E01", "Lodging cap of $250 per night applies.", "J", "auditor", ["RULE:R-02"])
    findings.review_finding(conn, fid, "accepted", "J", "auditor")
    for s in workpaper.get_workpaper(conn, wp)["content"]["sections"]:
        workpaper.set_section_accepted(conn, wp, s["key"], True, "J", "auditor")
    conn.commit()
    with pytest.raises(Exception):
        workpaper.sign_preparer(conn, wp, "Jordan Ellis", "finance_manager", "exceptions_identified", True)
    workpaper.sign_preparer(conn, wp, "Jordan Ellis", "auditor", "exceptions_identified", True)
    w = workpaper.manager_decision(conn, wp, "Priya Natarajan", "audit_manager", True, "Approved")
    assert w["locked"] == 1 and w["status"] == "approved"
    with pytest.raises(Exception):
        workpaper.edit_statement(conn, wp, "scope", "S-C09", "change", "J", "auditor")
    new = workpaper.new_revision(conn, wp, "J", "auditor", "Correct typo")
    assert new["version"] == 2 and new["locked"] == 0


def test_upload_validation_and_duplicates(fresh_db):
    with TestClient(__import__("app.main", fromlist=["app"]).app) as c:
        r = c.post("/api/audits/ENG-001/upload", files={"files": ("x.exe", b"MZ")}, headers=H).json()["results"][0]
        assert not r["ok"] and "unsupported" in r["error"]
        r = c.post("/api/audits/ENG-001/upload", files={"files": ("empty.pdf", b"")}, headers=H).json()["results"][0]
        assert not r["ok"] and "empty" in r["error"]
        pdf = (config.DATA_DIR / "receipts" / "RCPT-1011.pdf").read_bytes()
        r = c.post("/api/audits/ENG-001/upload", files={"files": ("copy.pdf", pdf)}, headers=H).json()["results"][0]
        assert r["ok"] and r["flags"].get("duplicate_of") == "EV-1011"
        r = c.post("/api/audits/ENG-001/upload", files={"files": ("t.csv", b"transaction_id,employee_id,amount,transaction_date\nT-9001,E-101,10.00,2026-02-30\n")},
                   headers=H).json()["results"][0]
        assert r["document_type"] == "ledger" and r["processing"]["problems"]  # invalid date flagged, not silently accepted


def test_roi_arithmetic(fresh_db):
    with TestClient(__import__("app.main", fromlist=["app"]).app) as c:
        r = c.get("/api/roi?audits_per_year=10&workpapers_per_audit=10&manual_hours_per_workpaper=2&hourly_cost=50&time_saved_pct=50"
                  "&subscription_cost=1000&ai_cost_per_workpaper=1").json()["results"]
        assert r["annual_manual_hours"] == 200 and r["annual_hours_saved"] == 100 and r["annual_labor_value"] == 5000
        assert r["total_platform_cost"] == 1100 and r["net_annual_benefit"] == 3900 and r["roi_pct"] == round(100 * 3900 / 1100, 1)


# 10 agent loop
def _wait(run_id, done=("completed", "failed", "awaiting_input", "stopped_limit", "completed_with_gaps", "cancelled")):
    for _ in range(200):
        with db.session() as c:
            s = c.execute("SELECT status FROM agent_runs WHERE run_id=?", (run_id,)).fetchone()[0]
        if s in done:
            return s
        time.sleep(0.05)
    return s


def test_agent_handles_failed_tool_and_recovers(fresh_db, monkeypatch):
    monkeypatch.setattr(config, "REQUIRE_PLAN_APPROVAL", False)
    from app.agents import tool_executor

    def boom(*a, **k):
        raise RuntimeError("disk failure")
    monkeypatch.setattr(tool_executor.evidence, "reconcile_budget", boom)
    c = ScriptedClient([
        [text("Reconciling budgets."), tool("reconcile_budget", group_by="employee")],
        [tool("run_audit_test", test_type="not_real")],
        [text("The budget tool failed; I cannot complete that step. Stopping."), ],
        [text("I could not generate the workpaper because a tool failed.")],
    ])
    llm.set_client(c)
    rid = audit_agent.start_run("ENG-001")
    assert _wait(rid) in ("completed_with_gaps", "completed")
    with db.session() as conn:
        ev = db.rows(conn.execute("SELECT event_type, status, detail FROM agent_events WHERE run_id=? ORDER BY id", (rid,)))
    errors = [e for e in ev if e["status"] == "error" and e["event_type"] == "tool_call"]
    assert len(errors) == 2 and "Tool failure" in errors[0]["detail"]
    # the model saw the error result, not a fabricated success
    second_call_msgs = c.calls[1]["messages"]
    assert any(isinstance(m["content"], list) and m["content"][0].get("is_error") for m in second_call_msgs if m["role"] == "user")


def test_agent_api_error_stops_safely(fresh_db, monkeypatch):
    monkeypatch.setattr(config, "REQUIRE_PLAN_APPROVAL", False)
    llm.set_client(ScriptedClient([LLMError("rate_limited", "Rate limited")]))
    rid = audit_agent.start_run("ENG-001")
    assert _wait(rid) == "failed"
    with db.session() as conn:
        r = db.row(conn.execute("SELECT error FROM agent_runs WHERE run_id=?", (rid,)).fetchone())
    assert r["error"] == "rate_limited"


def test_agent_pause_resume_and_iteration_limit(fresh_db, monkeypatch):
    monkeypatch.setattr(config, "AGENT_MAX_ITERATIONS", 3)
    c = ScriptedClient([
        [tool("submit_audit_plan", objective_summary="Plan", procedures=[{"step": 1, "action": "tests", "rationale": "x"}])],
        [tool("request_human_input", kind="missing_evidence", question="Supporting receipt not found for T-1008. Upload it or proceed?",
              options=["Upload the receipt", "Proceed with an insufficient-evidence finding"], related_transaction_ids=["T-1008"])],
        [tool("get_financial_transactions", limit=1)],
        [tool("get_financial_transactions", limit=1)],
    ])
    llm.set_client(c)
    rid = audit_agent.start_run("ENG-001")
    assert _wait(rid) == "awaiting_input"
    with db.session() as conn:
        req = conn.execute("SELECT request_id FROM human_requests WHERE status='open'").fetchone()[0]
    audit_agent.respond(req, "", "Approve plan", "J", "auditor")
    assert _wait(rid) == "awaiting_input"
    with db.session() as conn:
        req = conn.execute("SELECT request_id, kind FROM human_requests WHERE status='open'").fetchone()
    assert req[1] == "missing_evidence"
    audit_agent.respond(req[0], "Proceed", "Proceed with an insufficient-evidence finding", "J", "auditor")
    assert _wait(rid) == "stopped_limit"


def test_truncated_tool_call_is_not_executed(fresh_db, monkeypatch):
    """A reply cut off at max_tokens leaves the last tool call incomplete; it must be refused with guidance, not run with empty input."""
    monkeypatch.setattr(config, "REQUIRE_PLAN_APPROVAL", False)
    c = ScriptedClient([
        {"blocks": [text("Recording findings."), tool("record_findings")], "stop": "max_tokens"},
        [text("Done.")],
        [text("Done.")],
    ])
    llm.set_client(c)
    rid = audit_agent.start_run("ENG-001")
    _wait(rid)
    with db.session() as conn:
        ev = db.rows(conn.execute("SELECT event_type, title FROM agent_events WHERE run_id=? ORDER BY id", (rid,)))
        n = conn.execute("SELECT COUNT(*) FROM audit_findings").fetchone()[0]
    assert any(e["event_type"] == "warning" and "cut off" in e["title"] for e in ev)
    assert not any(e["event_type"] == "tool_call" and e["title"].startswith("Recording") for e in ev) and n == 0
    results = [b for m in c.calls[1]["messages"] if m["role"] == "user" and isinstance(m["content"], list) for b in m["content"]]
    assert any(b.get("is_error") and "output-token limit" in b.get("content", "") for b in results)


# Excel workpaper: lead schedule, tickmark testing grid, document requests, through the export API
def test_excel_workpaper_export(conn, scope):
    from openpyxl import load_workbook
    for t in ("duplicate_detection", "missing_documentation", "approval_verification", "budget_compliance"):
        audit_tests.run_audit_test(conn, scope, t)
    conn.commit()
    _finding(conn, scope, transaction_ids=["T-1008"], exception_type="missing_receipt", classification="insufficient_evidence",
             title="No receipt for T-1008", missing_information="Itemized taxi receipt", evidence_refs=["TXN:T-1008"])
    _finding(conn, scope, classification="no_exception", title="Amtrak legs are two trips")   # T-1017/T-1018 cleared
    workpaper.build_workpaper(conn, scope, None, None, actor="Jordan Ellis")
    conn.commit()
    client = TestClient(__import__("app.main", fromlist=["app"]).app)
    r = client.get(f"/api/audits/{scope.engagement_id}/workpaper/export?format=xlsx", headers=H)
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument.spreadsheetml")
    path = config.EXPORT_DIR / "check.xlsx"
    path.write_bytes(r.content)
    wb = load_workbook(path)
    assert wb.sheetnames == ["Cover", "Lead", "Testing", "Findings", "Doc requests", "Workpaper", "Review notes", "Sources"]
    ws = wb["Testing"]
    head = [c.value for c in ws[5]]
    rows = {row[0]: dict(zip(head, row)) for row in ws.iter_rows(min_row=6, values_only=True) if row[0] and str(row[0]).startswith("T-")}
    assert len(rows) == 30
    assert rows["T-1008"]["Receipt on file"] == "⚠"          # missing receipt
    assert rows["T-1003"]["Not a duplicate"] == "✗"          # exact duplicate invoice
    assert rows["T-1017"]["Not a duplicate"] == "C"          # flagged, then cleared by a no-exception finding
    assert rows["T-1015"]["Approved"] == "✗"                 # no approval on file
    assert rows["T-1005"]["Within policy cap"] == "n/t"      # that test was not run
    lead = wb["Lead"]
    assert any(isinstance(c.value, str) and c.value.startswith("=SUM(") for row in lead.iter_rows() for c in row)
    docs = [row for row in wb["Doc requests"].iter_rows(min_row=6, values_only=True) if row[0]]
    assert any(d[1] == "T-1008" and "taxi receipt" in d[2] and d[5] == "Open" for d in docs)
