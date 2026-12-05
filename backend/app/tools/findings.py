"""Findings: creation with validated evidence, versioning and human review history."""
from __future__ import annotations

from app.database import db
from app.tools.context import Scope, ToolError, get_transaction
from app.tools.validation import validate_refs

CLASSIFICATIONS = ["verified_exception", "potential_exception", "insufficient_evidence", "no_exception",
                   "conflicting_evidence", "requires_auditor_decision"]
SEVERITIES = ["high", "medium", "low"]
REVIEW_DECISIONS = ["accepted", "rejected", "edited", "needs_investigation", "needs_evidence"]


def _snapshot(conn, finding_id: str, changed_by: str, reason: str) -> None:
    f = db.row(conn.execute("SELECT * FROM audit_findings WHERE finding_id = ?", (finding_id,)).fetchone())
    conn.execute("INSERT INTO finding_versions(finding_id, version, snapshot, changed_by, change_reason, created_at) VALUES (?,?,?,?,?,?)",
                 (finding_id, f["version"], db.j(f), changed_by, reason, db.now()))


def support_status(classification: str, validation: dict, test_ids: list[str]) -> str:
    if classification == "conflicting_evidence":
        return "conflicting"
    if classification == "requires_auditor_decision":
        return "requires_review"
    has_txn = any(r["valid"] and r.get("kind") == "TXN" for r in validation["refs"])
    if validation["status"] == "supported" and (has_txn or test_ids):
        return "supported"
    if validation["valid_count"]:
        return "partially_supported"
    return "unsupported"


def record_finding(conn, scope: Scope, f: dict, actor: str = "agent") -> dict:
    tids = [t.strip() for t in f.get("transaction_ids") or [] if t and t.strip()]
    for t in tids:
        get_transaction(conn, scope, t)  # raises if missing or out of scope
    cls = f.get("classification")
    if cls not in CLASSIFICATIONS:
        raise ToolError(f"classification must be one of {', '.join(CLASSIFICATIONS)}.")
    sev = f.get("severity", "medium")
    if sev not in SEVERITIES:
        raise ToolError("severity must be high, medium or low.")
    test_ids = []
    for tr in f.get("test_run_ids") or []:
        tr = tr.replace("TEST:", "").strip()
        if not conn.execute("SELECT 1 FROM audit_tests WHERE test_run_id = ? AND engagement_id = ?", (tr, scope.engagement_id)).fetchone():
            raise ToolError(f"Test run {tr} does not exist in this engagement. Cite a test_run_id returned by run_audit_test.")
        test_ids.append(tr)
    refs = list(f.get("evidence_refs") or [])
    for t in tids:
        if not any((r if isinstance(r, str) else r.get("evidence_id", "")) == f"TXN:{t}" for r in refs):
            refs.insert(0, f"TXN:{t}")
    refs += [f"TEST:{t}" for t in test_ids if f"TEST:{t}" not in refs]
    validation = validate_refs(conn, refs)
    status = support_status(cls, validation, test_ids)
    emp = None
    if tids:
        emp = conn.execute("SELECT employee_id FROM transactions WHERE transaction_id = ?", (tids[0],)).fetchone()[0]
    amount = f.get("amount")
    if amount is None and tids:
        q = f"SELECT amount FROM transactions WHERE transaction_id IN ({','.join('?' * len(tids))})"
        amount = round(sum(r[0] for r in conn.execute(q, tids)), 2)
    # one finding per (transaction set, exception type): re-recording updates the existing draft
    existing = None
    for r in db.rows(conn.execute("SELECT * FROM audit_findings WHERE engagement_id = ? AND exception_type = ?", (scope.engagement_id, f.get("exception_type")))):
        if sorted(r["transaction_ids"] or []) == sorted(tids):
            existing = r
            break
    ts = db.now()
    vals = (db.j(tids), emp, f.get("exception_type"), cls, sev, f.get("title"), amount, f.get("explanation"), f.get("reason_flagged"),
            f.get("missing_information"), f.get("recommended_next_step"), f.get("confidence", "medium"), db.j(test_ids),
            db.j([r["resolved"] | {"ref": r["ref"], "valid": r["valid"], "reason": r["reason"]} if r.get("resolved") else r for r in validation["refs"]]),
            db.j({"status": validation["status"], "valid": validation["valid_count"], "invalid": validation["invalid_count"]}), status)
    if existing:
        if existing["review_status"] not in ("pending",):
            return {"finding_id": existing["finding_id"], "status": "unchanged",
                    "message": f"{existing['finding_id']} already has an auditor decision ({existing['review_status']}); the agent cannot change it."}
        _snapshot(conn, existing["finding_id"], actor, "Re-recorded by agent")
        conn.execute("UPDATE audit_findings SET transaction_ids=?, employee_id=?, exception_type=?, classification=?, severity=?, title=?, amount=?, explanation=?,"
                     " reason_flagged=?, missing_information=?, recommended_next_step=?, confidence=?, test_run_ids=?, evidence_refs=?, validation=?,"
                     " support_status=?, version=version+1, updated_at=? WHERE finding_id=?", vals + (ts, existing["finding_id"]))
        fid = existing["finding_id"]
    else:
        fid = db.next_id(conn, "audit_findings", "finding_id", "F-", 4)
        conn.execute("INSERT INTO audit_findings(finding_id, engagement_id, agent_run_id, transaction_ids, employee_id, exception_type, classification, severity,"
                     " title, amount, explanation, reason_flagged, missing_information, recommended_next_step, confidence, test_run_ids, evidence_refs,"
                     " validation, support_status, review_status, origin, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (fid, scope.engagement_id, scope.run_id) + vals + ("pending", actor, ts, ts))
        _snapshot(conn, fid, actor, "Created")
    mark_workpaper_stale(conn, scope.engagement_id)
    return {"finding_id": fid, "support_status": status, "evidence_validation": validation["status"],
            "invalid_refs": [{"ref": r["ref"], "reason": r["reason"]} for r in validation["refs"] if not r["valid"] or r.get("excerpt_mismatch")],
            "message": "Recorded as a draft finding for auditor review." + (" Some references could not be validated and are marked unverified." if validation["invalid_count"] else "")}


def mark_workpaper_stale(conn, engagement_id: str) -> None:
    conn.execute("UPDATE workpapers SET stale = 1 WHERE engagement_id = ? AND locked = 0", (engagement_id,))


def review_finding(conn, finding_id: str, decision: str, reviewer: str, role: str, feedback: str | None = None, edits: dict | None = None) -> dict:
    f = db.row(conn.execute("SELECT * FROM audit_findings WHERE finding_id = ?", (finding_id,)).fetchone())
    if not f:
        raise ToolError(f"Finding {finding_id} does not exist.")
    if decision not in REVIEW_DECISIONS:
        raise ToolError(f"decision must be one of {', '.join(REVIEW_DECISIONS)}.")
    if decision in ("rejected", "needs_investigation", "needs_evidence") and not (feedback or "").strip():
        raise ToolError("Feedback is required when rejecting a finding or asking for more work.")
    _snapshot(conn, finding_id, reviewer, f"Before auditor decision: {decision}")
    sets, params = ["review_status = ?", "updated_at = ?", "version = version + 1"], [decision, db.now()]
    if decision == "edited" and edits:
        for k in ("title", "explanation", "classification", "severity", "recommended_next_step", "missing_information", "management_response"):
            if k in edits and edits[k] is not None:
                if k == "classification" and edits[k] not in CLASSIFICATIONS:
                    raise ToolError("Invalid classification.")
                sets.append(f"{k} = ?")
                params.append(edits[k])
    conn.execute(f"UPDATE audit_findings SET {', '.join(sets)} WHERE finding_id = ?", params + [finding_id])
    conn.execute("INSERT INTO human_reviews(finding_id, engagement_id, reviewer, role, decision, feedback, edits, created_at) VALUES (?,?,?,?,?,?,?,?)",
                 (finding_id, f["engagement_id"], reviewer, role, decision, feedback, db.j(edits or {}), db.now()))
    db.log_action(conn, reviewer, role, f"finding_{decision}", f["engagement_id"], "finding", finding_id,
                  before={"review_status": f["review_status"]}, after={"review_status": decision, "feedback": feedback, "edits": edits})
    mark_workpaper_stale(conn, f["engagement_id"])
    return db.row(conn.execute("SELECT * FROM audit_findings WHERE finding_id = ?", (finding_id,)).fetchone())


def apply_agent_reassessment(conn, finding_id: str, assessment: dict, run_id: str) -> dict:
    """Store the agent's reassessment. It never changes the auditor's review decision."""
    f = db.row(conn.execute("SELECT * FROM audit_findings WHERE finding_id = ?", (finding_id,)).fetchone())
    if not f:
        raise ToolError(f"Finding {finding_id} does not exist.")
    _snapshot(conn, finding_id, "agent", "Before agent reassessment")
    validation = validate_refs(conn, assessment.get("evidence_refs") or [])
    reassess = {**assessment, "run_id": run_id, "at": db.now(), "evidence_validation": validation["status"],
                "evidence_refs": [r["resolved"] | {"ref": r["ref"], "valid": r["valid"]} if r.get("resolved") else r for r in validation["refs"]]}
    updates = {"agent_reassessment": db.j(reassess)}
    new_cls = assessment.get("revised_classification")
    if new_cls and new_cls in CLASSIFICATIONS:
        updates["classification"] = new_cls
    if assessment.get("revised_explanation"):
        updates["explanation"] = assessment["revised_explanation"]
    sets = ", ".join(f"{k} = ?" for k in updates) + ", version = version + 1, updated_at = ?"
    conn.execute(f"UPDATE audit_findings SET {sets} WHERE finding_id = ?", list(updates.values()) + [db.now(), finding_id])
    db.log_action(conn, "agent", "agent", "finding_reassessed", f["engagement_id"], "finding", finding_id,
                  before={"classification": f["classification"], "explanation": f["explanation"]}, after=reassess)
    mark_workpaper_stale(conn, f["engagement_id"])
    return db.row(conn.execute("SELECT * FROM audit_findings WHERE finding_id = ?", (finding_id,)).fetchone())
