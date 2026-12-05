"""Evidence-reference validation. The model may cite, but only the backend decides what a citation points to."""
from __future__ import annotations

import re

from app import config
from app.database import db

REF_RX = re.compile(r"^(TXN|POL|DOC|APR|TEST|BUD|BCH|RULE|EMP):(.+)$")


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9$.%]+", " ", (s or "").lower()).strip()


def resolve_ref(conn, ref: str | dict) -> dict:
    """Return {ref, valid, reason, resolved{...}}. Accepts 'TYPE:id' strings or dicts with evidence_id + optional excerpt/page."""
    claimed_excerpt = None
    claimed_page = None
    if isinstance(ref, dict):
        claimed_excerpt = ref.get("excerpt")
        claimed_page = ref.get("page")
        ref = ref.get("evidence_id") or ref.get("ref") or ""
    ref = str(ref).strip()
    m = REF_RX.match(ref)
    if not m:
        return {"ref": ref, "valid": False, "reason": "Unrecognised reference format. Use an evidence_id returned by a tool (e.g. TXN:T-1011)."}
    kind, ident = m.group(1), m.group(2).strip()
    out = {"ref": ref, "valid": True, "reason": "ok", "kind": kind}
    res: dict = {}
    if kind == "TXN":
        tid = ident.split(".")[0]
        t = db.row(conn.execute("SELECT * FROM transactions WHERE transaction_id = ?", (tid,)).fetchone())
        if not t:
            return {**out, "valid": False, "reason": f"Transaction {tid} does not exist."}
        src = db.row(conn.execute("SELECT file_name FROM evidence_documents WHERE evidence_id = ?", (t["source_evidence_id"],)).fetchone()) or {}
        res = {"evidence_id": t["source_evidence_id"], "source_document": src.get("file_name"), "transaction_id": tid, "row": t["source_row"],
               "section": "Transaction ledger", "page": None,
               "excerpt": f"{tid} | {t['transaction_date']} | {t['employee_id']} {t['employee_name']} | {t['expense_category']} | {t['merchant']} | {t['description']} | ${t['amount']:,.2f} | approval {t['approval_status']} | receipt {t['receipt_id'] or '(none)'}"}
    elif kind == "POL":
        c = db.row(conn.execute("SELECT c.*, d.title, d.file_name, d.evidence_id, d.version FROM policy_chunks c JOIN policy_documents d ON d.doc_key = c.doc_key "
                                "WHERE c.chunk_id = ?", (ident,)).fetchone())
        if not c:
            return {**out, "valid": False, "reason": f"Policy section {ident} does not exist."}
        res = {"evidence_id": c["evidence_id"], "source_document": c["file_name"], "page": c["page"], "section": f"{c['section']} {c['section_title']}",
               "excerpt": c["text"], "effective_from": c["effective_from"], "effective_to": c["effective_to"], "policy": f"{c['title']} v{c['version']}"}
    elif kind == "DOC":
        ev_id, _, pg = ident.partition("@p")
        d = db.row(conn.execute("SELECT * FROM evidence_documents WHERE evidence_id = ?", (ev_id,)).fetchone())
        if not d:
            return {**out, "valid": False, "reason": f"Document {ev_id} does not exist."}
        if not (config.DATA_DIR / d["file_path"]).exists():
            return {**out, "valid": False, "reason": f"The file for {ev_id} is missing from storage."}
        page = int(pg) if pg.isdigit() else (claimed_page or (1 if d.get("page_count") else None))
        if page and d.get("page_count") and not (1 <= int(page) <= d["page_count"]):
            return {**out, "valid": False, "reason": f"{ev_id} has {d['page_count']} page(s); page {page} does not exist."}
        pages = d.get("pages") or []
        text = pages[int(page) - 1] if page and pages else (d.get("text") or "")
        res = {"evidence_id": ev_id, "source_document": d["file_name"], "page": page, "section": d["document_type"], "transaction_id": d["transaction_id"],
               "excerpt": " ".join(text.split())[:600]}
    elif kind == "APR":
        a = db.row(conn.execute("SELECT * FROM approvals WHERE approval_id = ?", (ident,)).fetchone())
        if not a:
            return {**out, "valid": False, "reason": f"Approval {ident} does not exist."}
        res = {"evidence_id": a["source_evidence_id"], "source_document": "approvals_fy2026.csv", "row": a["source_row"], "transaction_id": a["transaction_id"],
               "section": "Approval log", "excerpt": f"{a['approval_id']} | {a['transaction_id']} | {a['approver']} ({a['approver_role']}, level {a['approval_level']}) | {a['approval_date']} | {a['approval_status']} | approved ${a['approved_amount'] or 0:,.2f}"}
    elif kind == "TEST":
        tid, _, idx = ident.partition("#")
        t = db.row(conn.execute("SELECT * FROM audit_tests WHERE test_run_id = ?", (tid,)).fetchone())
        if not t:
            return {**out, "valid": False, "reason": f"Test run {tid} does not exist."}
        r = t["results"] or {}
        res = {"evidence_id": tid, "source_document": f"Audit test {tid}", "section": r.get("test_name"),
               "excerpt": f"{r.get('test_name')}: {r.get('records_examined')} records examined, {r.get('exceptions_count')} exception(s)."}
    elif kind == "BUD":
        b = db.row(conn.execute("SELECT * FROM budgets WHERE budget_id = ?", (ident,)).fetchone())
        if not b:
            return {**out, "valid": False, "reason": f"Budget {ident} does not exist."}
        res = {"evidence_id": b["source_evidence_id"], "source_document": "budgets_fy2026.xlsx", "section": "Budget schedule",
               "excerpt": f"{b['budget_id']} | {b['department']} | {b['employee_id'] or ''} | {b['category']} | allocated ${b['allocated_amount']:,.2f} | {b['period_start']} to {b['period_end']}"}
    elif kind == "BCH":
        c = db.row(conn.execute("SELECT * FROM budget_changes WHERE change_id = ?", (ident,)).fetchone())
        if not c:
            return {**out, "valid": False, "reason": f"Budget change {ident} does not exist."}
        res = {"evidence_id": "EV-B001", "source_document": "budgets_fy2026.xlsx (Changes sheet)", "section": "Budget change log",
               "excerpt": f"{c['change_id']} | ${c['amount']:,.2f} from {c['from_budget_id']} to {c['to_budget_id']} | {c['change_date']} | requested by {c['requested_by']} | "
                          f"chair approval: {c['approved_by'] or 'NONE'} | finance approval: {c['finance_approved_by'] or 'NONE'}"}
    elif kind == "RULE":
        r = db.row(conn.execute("SELECT * FROM policy_rules WHERE rule_id = ?", (ident,)).fetchone())
        if not r:
            return {**out, "valid": False, "reason": f"Policy rule {ident} does not exist."}
        res = {"evidence_id": ident, "source_document": f"{r['policy_id']} v{r['version']}", "section": r["section"], "page": r["page"],
               "excerpt": r["description"], "effective_from": r["effective_from"], "effective_to": r["effective_to"] or None}
    elif kind == "EMP":
        e = db.row(conn.execute("SELECT * FROM employees WHERE employee_id = ?", (ident,)).fetchone())
        if not e:
            return {**out, "valid": False, "reason": f"Employee {ident} does not exist."}
        res = {"evidence_id": "employees.csv", "source_document": "employees.csv", "section": "Employee master",
               "excerpt": f"{e['employee_id']} | {e['employee_name']} | {e['role']} | {e['department']}"}
    if claimed_excerpt:
        ok = _norm(claimed_excerpt) in _norm(res.get("excerpt", "") + " " + (db.row(conn.execute(
            "SELECT text FROM evidence_documents WHERE evidence_id=?", (res.get("evidence_id"),)).fetchone()) or {}).get("text", ""))
        res["claimed_excerpt"] = claimed_excerpt
        res["excerpt_matches_source"] = ok
        if not ok:
            out["reason"] = "Cited excerpt does not match the source; the source excerpt is shown instead."
            out["excerpt_mismatch"] = True
    out["resolved"] = res
    return out


def validate_refs(conn, refs: list) -> dict:
    results = [resolve_ref(conn, r) for r in (refs or [])]
    valid = [r for r in results if r["valid"] and not r.get("excerpt_mismatch")]
    if not results:
        status = "unsupported"
    elif len(valid) == len(results):
        status = "supported"
    elif valid:
        status = "partially_supported"
    else:
        status = "unsupported"
    return {"status": status, "refs": results, "valid_count": len(valid), "invalid_count": len(results) - len(valid)}
