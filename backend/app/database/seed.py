"""Load the fictional Northstar dataset into SQLite through the same intake path used for uploads."""
from __future__ import annotations

import csv
import json

from app import config
from app.database import db
from app.rag import retrieval
from app.tools import documents

ENGAGEMENTS = [
    {
        "engagement_id": "ENG-001",
        "name": "FY2026 Computer Science Department Reimbursement Audit",
        "organization": "Northstar University",
        "department": "Computer Science",
        "audit_type": "Expense reimbursement compliance",
        "period_start": "2025-07-01", "period_end": "2026-06-30", "financial_year": "FY2026",
        "objective": ("Review the Computer Science Department's FY2026 faculty reimbursements for compliance with university "
                      "expense policies, approved departmental budgets, and documentation requirements. Identify potential "
                      "exceptions and prepare an evidence-backed audit workpaper."),
        "scope": ("All reimbursement transactions recorded in the FY2026 ledger for the Computer Science Department "
                  "(July 1, 2025 to June 30, 2026), with supporting receipts, approval records, individual and category budgets, "
                  "and the university expense, travel, budget, approval and documentation policies."),
        "responsible_auditor": "Jordan Ellis", "audit_manager": "Priya Natarajan", "budget_allocation": 105000,
    },
    {
        "engagement_id": "ENG-002",
        "name": "FY2026 Faculty and Staff Reimbursement Audit",
        "organization": "Northstar University",
        "department": "All departments",
        "audit_type": "Expense reimbursement compliance",
        "period_start": "2025-07-01", "period_end": "2026-06-30", "financial_year": "FY2026",
        "objective": ("Determine whether faculty and staff reimbursements were authorized, accurately recorded, supported by "
                      "appropriate documentation, and compliant with institutional expenditure policies and approved budgets."),
        "scope": "Reimbursement transactions across all five departments during FY2026, using risk-based sampling where appropriate.",
        "responsible_auditor": "Jordan Ellis", "audit_manager": "Priya Natarajan", "budget_allocation": 380000,
    },
]


def _read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def _register(conn, rel: str, evidence_id: str, doc_type: str | None = None, transaction_id: str | None = None):
    path = config.DATA_DIR / rel
    return documents.register_document(conn, content=path.read_bytes(), file_name=path.name, rel_path=rel, uploaded_by="seed",
                                       document_type=doc_type, transaction_id=transaction_id, evidence_id=evidence_id)


def seed(conn) -> dict:
    d = config.DATA_DIR
    for r in _read_csv(d / "reference" / "employees.csv"):
        conn.execute("INSERT OR REPLACE INTO employees VALUES (?,?,?,?)", (r["employee_id"], r["employee_name"], r["role"], r["department"]))
    for r in _read_csv(d / "reference" / "approval_authority.csv"):
        conn.execute("INSERT INTO approval_authority VALUES (?,?,?,?)", (r["approver"], r["role"], r["department"], float(r["max_amount"])))

    ledger = _register(conn, "transactions/transactions_fy2026.csv", "EV-L001", "ledger")
    documents.import_ledger(conn, ledger)
    budgets = _register(conn, "budgets/budgets_fy2026.xlsx", "EV-B001", "budget")
    documents.import_budgets(conn, budgets)
    appr = _register(conn, "approvals/approvals_fy2026.csv", "EV-A001", "approval_log")
    documents.import_approvals(conn, appr)

    for r in _read_csv(d / "reference" / "evidence_index.csv"):
        _register(conn, r["file_path"], r["evidence_id"], r["document_type"], r["transaction_id"])

    index = json.loads((d / "policies" / "policy_index.json").read_text())
    for i, p in enumerate(sorted(index, key=lambda x: (x["doc_id"], x["effective"])), start=1):
        ev = _register(conn, f"policies/{p['file']}", f"EV-P{i:03d}", "policy")
        documents.ingest_policy(conn, ev, policy_type=p["type"])
    conn.execute("DELETE FROM policy_rules WHERE status = 'proposed'")  # curated rules below replace auto-detected ones
    for r in _read_csv(d / "policies" / "policy_rules.csv"):
        conn.execute("INSERT OR REPLACE INTO policy_rules VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (r["rule_id"], r["policy_id"], r["version"], r["rule_key"], float(r["value"]), r["unit"], r["applies_to"],
                      r["effective_from"], r["effective_to"], r["section"], int(r["page"]), r["description"], "active", "seed", db.now()))

    ts = db.now()
    for e in ENGAGEMENTS:
        conn.execute(
            "INSERT OR REPLACE INTO audit_engagements(engagement_id, name, organization, department, audit_type, period_start, period_end,"
            " financial_year, objective, scope, responsible_auditor, audit_manager, status, budget_allocation, applicable_policies,"
            " policy_decisions, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (e["engagement_id"], e["name"], e["organization"], e["department"], e["audit_type"], e["period_start"], e["period_end"],
             e["financial_year"], e["objective"], e["scope"], e["responsible_auditor"], e["audit_manager"], "planning",
             e["budget_allocation"], db.j(["POL-FER", "POL-TRV", "POL-BUD", "POL-APR", "POL-DOC"]), "{}", ts, ts))
        dept = None if e["department"] == "All departments" else e["department"]
        docs = conn.execute(
            "SELECT ed.evidence_id, ed.document_type FROM evidence_documents ed LEFT JOIN transactions t ON t.transaction_id = ed.transaction_id "
            "WHERE ed.transaction_id IS NULL OR ? IS NULL OR t.department = ?", (dept, dept)).fetchall()
        for ev_id, dtype in docs:
            flags = json.loads(conn.execute("SELECT flags FROM evidence_documents WHERE evidence_id=?", (ev_id,)).fetchone()[0] or "{}")
            conn.execute("INSERT OR REPLACE INTO engagement_documents VALUES (?,?,?,?,?)", (e["engagement_id"], ev_id, 1, dtype, ts))
        db.log_action(conn, "system", "system", "engagement_created", e["engagement_id"], "engagement", e["engagement_id"], after={"name": e["name"]})
    conn.commit()
    n = retrieval.rebuild_index(conn)
    return {"policy_chunks": n}


def ensure_seeded() -> None:
    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    config.EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    with db.session() as conn:
        db.init_schema(conn)
        if conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 0:
            seed(conn)
        # runs that were mid-flight when the server stopped cannot be resumed from memory
        for (rid, eng) in conn.execute("SELECT run_id, engagement_id FROM agent_runs WHERE status IN ('running','queued')").fetchall():
            conn.execute("UPDATE agent_runs SET status='interrupted', ended_at=?, error=? WHERE run_id=?",
                         (db.now(), "The server restarted while this run was in progress.", rid))
            conn.execute("INSERT INTO agent_events(run_id, engagement_id, event_type, title, detail, status, created_at) VALUES (?,?,?,?,?,?,?)",
                         (rid, eng, "run_failed", "Run interrupted", "The server restarted while this run was in progress. Start a new run.",
                          "error", db.now()))
        retrieval.get_store(conn)


def reset_database() -> None:
    if config.DB_PATH.exists():
        config.DB_PATH.unlink()
    for suffix in ("-wal", "-shm"):
        p = config.DB_PATH.with_name(config.DB_PATH.name + suffix)
        if p.exists():
            p.unlink()
    idx = retrieval.INDEX_FILE
    if idx.exists():
        idx.unlink()
    retrieval._store = None
    ensure_seeded()
