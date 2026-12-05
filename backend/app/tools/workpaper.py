"""Workpaper assembly, quality gate, section review, sign-off and versioning.

Deterministic sections (population, test results, evidence lists) are built by the backend. Narrative sections come from
the agent's draft and every statement carries validated references and a support status.
"""
from __future__ import annotations

import copy
from collections import Counter

from app.database import db
from app.tools.context import Scope, ToolError, money, scoped_transactions
from app.tools.validation import validate_refs

SECTIONS = [
    ("A", "engagement_information", "Engagement information"),
    ("B", "audit_objective", "Audit objective"),
    ("C", "scope", "Scope"),
    ("D", "risk_assessment", "Risk assessment"),
    ("E", "audit_criteria", "Audit criteria"),
    ("F", "population_sampling", "Population and sampling"),
    ("G", "audit_procedures", "Audit procedures"),
    ("H", "evidence_reviewed", "Evidence reviewed"),
    ("I", "test_results", "Test results"),
    ("J", "exceptions_findings", "Exceptions and findings"),
    ("K", "limitations", "Limitations"),
    ("L", "conclusion", "Conclusion"),
    ("M", "review_approval", "Auditor review and approval"),
]
CONCLUSIONS = {
    "no_exceptions_within_scope": "No exceptions identified within the scope tested",
    "exceptions_identified": "Exceptions identified",
    "insufficient_evidence": "Evidence insufficient to reach a conclusion",
    "further_investigation_required": "Further investigation required",
}
FINDING_STATUS_TEXT = {
    "verified_exception": "Verified exception", "potential_exception": "Potential exception",
    "insufficient_evidence": "Insufficient evidence", "no_exception": "No exception identified",
    "conflicting_evidence": "Conflicting evidence", "requires_auditor_decision": "Requires auditor decision",
}


FACTUAL_SECTIONS = {"E", "G", "J", "I", "F"}  # statements here must cite evidence; narrative sections need auditor review instead



def _plural(noun: str, n: int) -> str:
    if n == 1:
        return noun
    return noun[:-1] + "ies" if noun.endswith("y") and noun[-2:-1] not in "aeiou" else noun + "s"

def _stmt(conn, sec: str, n: int, text: str, refs: list | None, origin: str, needs_review: bool = False, conflict: bool = False) -> dict:
    v = validate_refs(conn, refs or []) if refs else {"status": "supported" if origin == "system" else "unsupported", "refs": []}
    status = v["status"]
    if origin == "system" and not refs:
        status = "supported"
    if origin == "agent" and not refs and sec not in FACTUAL_SECTIONS:
        status = "requires_review"
    if conflict:
        status = "conflicting"
    elif needs_review and status == "supported":
        status = "requires_review"
    return {"id": f"S-{sec}{n:02d}", "text": text, "origin": origin, "ai_generated": origin == "agent", "status": status,
            "refs": [r["resolved"] | {"ref": r["ref"], "valid": r["valid"], "reason": r["reason"]} if r.get("resolved") else
                     {"ref": r["ref"], "valid": False, "reason": r["reason"]} for r in v["refs"]],
            "resolution": None, "edited": False}


def _latest_tests(conn, engagement_id: str) -> list[dict]:
    latest = {}
    for t in db.rows(conn.execute("SELECT * FROM audit_tests WHERE engagement_id = ? ORDER BY test_run_id", (engagement_id,))):
        latest[t["test_type"]] = t
    return list(latest.values())


def build_workpaper(conn, scope: Scope, draft: dict | None, source_run_id: str | None, actor: str = "agent") -> dict:
    e = db.row(conn.execute("SELECT * FROM audit_engagements WHERE engagement_id = ?", (scope.engagement_id,)).fetchone())
    draft = draft or {}
    pop = scoped_transactions(conn, scope)
    tests = _latest_tests(conn, scope.engagement_id)
    findings = db.rows(conn.execute("SELECT * FROM audit_findings WHERE engagement_id = ? ORDER BY finding_id", (scope.engagement_id,)))
    prev = conn.execute("SELECT MAX(version) FROM workpapers WHERE engagement_id = ?", (scope.engagement_id,)).fetchone()[0] or 0
    version = prev + 1
    wp_id = f"WP-{scope.engagement_id}-v{version}"
    secs: dict[str, dict] = {}

    def add(key, statements, table=None):
        letter, k, title = next(s for s in SECTIONS if s[1] == key)
        secs[key] = {"letter": letter, "key": key, "title": title, "statements": statements, "table": table,
                     "accepted": False, "accepted_by": None, "accepted_at": None, "notes": []}

    def agent_list(sec, items, default_refs=None):
        out = []
        for i, it in enumerate(items or [], start=1):
            if isinstance(it, str):
                it = {"text": it}
            out.append(_stmt(conn, sec, i, it.get("text", ""), it.get("evidence_refs") or default_refs, "agent",
                             bool(it.get("needs_review")), bool(it.get("conflict"))))
        return out

    add("engagement_information", [
        _stmt(conn, "A", 1, f"Organization: {e['organization']}. Department: {e['department']}. Engagement: {e['name']}.", None, "system"),
        _stmt(conn, "A", 2, f"Audit period: {e['period_start']} to {e['period_end']} ({e['financial_year']}). Workpaper reference: {wp_id}.", None, "system"),
        _stmt(conn, "A", 3, f"Responsible auditor: {e['responsible_auditor']}. Reviewer: {e['audit_manager']}. Drafted {db.now()[:10]} with AI assistance.", None, "system"),
    ])
    add("audit_objective", agent_list("B", [draft["audit_objective"]] if draft.get("audit_objective") else []) or
        [_stmt(conn, "B", 1, e["objective"], None, "system")])
    total = round(sum(t["amount"] for t in pop), 2)
    add("scope", agent_list("C", [draft["audit_scope"]] if draft.get("audit_scope") else []) + [
        _stmt(conn, "C", 9, f"Population: {len(pop)} transactions totalling {money(total)} in the {scope.financial_year} ledger"
              f"{' for ' + scope.department if scope.department else ' for all departments'}.", ["DOC:EV-L001"], "system")])
    add("risk_assessment", agent_list("D", draft.get("risk_assessment")) or
        [_stmt(conn, "D", 1, "Risk assessment not drafted by the agent. The auditor should document the key risks.", None, "system", needs_review=True)])
    crit = agent_list("E", draft.get("audit_criteria"))
    for k, dec in (scope.policy_decisions or {}).items():
        crit.append(_stmt(conn, "E", 50 + len(crit), f"Auditor decision on conflicting criteria ({k}): apply {dec.get('label', dec.get('rule_id'))}. "
                          f"Recorded by {dec.get('decided_by', 'auditor')} on {str(dec.get('decided_at', ''))[:10]}.",
                          [f"RULE:{dec['rule_id']}"] if dec.get("rule_id") else None, "auditor"))
    add("audit_criteria", crit or [_stmt(conn, "E", 1, "Criteria not drafted by the agent.", None, "system", needs_review=True)])
    samp_rows = [[t["test_run_id"], t["test_name"], (t["sampling"] or {}).get("method", "full_population"), t["population_count"], t["examined_count"],
                  (t["sampling"] or {}).get("selection_criteria", "")] for t in tests]
    full = all((t["sampling"] or {}).get("method") in (None, "full_population") for t in tests)
    add("population_sampling", [
        _stmt(conn, "F", 1, f"Total population: {len(pop)} transactions; total value {money(total)} (computed by the backend).", ["DOC:EV-L001"], "system"),
        _stmt(conn, "F", 2, "All tests were run on the full population." if full and tests else
              ("Some tests used samples; sample results do not establish population-wide compliance." if tests else "No tests have been run."), None, "system"),
    ], table={"columns": ["Test run", "Test", "Method", "Population", "Examined", "Selection"], "rows": samp_rows})
    procs = agent_list("G", draft.get("audit_procedures"))
    procs += [_stmt(conn, "G", 60 + i, f"Executed {t['test_name']} ({t['test_run_id']}) on {t['examined_count']} records: {t['exceptions_count']} potential exception(s).",
                    [f"TEST:{t['test_run_id']}"], "system") for i, t in enumerate(tests)]
    add("audit_procedures", procs)
    docs = db.rows(conn.execute("SELECT e.evidence_id, e.document_type, e.file_name FROM evidence_documents e JOIN engagement_documents ed "
                                "ON ed.evidence_id = e.evidence_id WHERE ed.engagement_id = ? AND ed.included = 1", (scope.engagement_id,)))
    counts = Counter(d["document_type"] for d in docs)
    add("evidence_reviewed", [
        _stmt(conn, "H", 1, "Evidence in scope: " + ", ".join(f"{v} {_plural(k.replace('_', ' '), v)}" for k, v in sorted(counts.items())) + ".", None, "system"),
    ], table={"columns": ["Evidence ID", "Type", "File"], "rows": [[d["evidence_id"], d["document_type"], d["file_name"]] for d in docs
                                                                   if d["document_type"] in ("ledger", "budget", "approval_log", "policy", "approval_memo")]})
    rows = []
    for t in tests:
        exc = (t["results"] or {}).get("exceptions", [])
        if not exc:
            rows.append([t["test_run_id"], "-", "Criteria met", "No exceptions", "Pass"])
        for x in exc:
            hint = {"exception": "potential_exception"}.get(x["classification_hint"], x["classification_hint"])
            rows.append([t["test_run_id"], ", ".join(x["transaction_ids"]) or "-", x["expected"], x["actual"], FINDING_STATUS_TEXT.get(hint, hint)])
    add("test_results", [_stmt(conn, "I", 1, f"{len(tests)} audit test(s) executed by deterministic backend code; results below.",
                               [f"TEST:{t['test_run_id']}" for t in tests] or None, "system")],
        table={"columns": ["Test run", "Transaction(s)", "Expected", "Actual", "Status"], "rows": rows})
    fstmts, frows = [], []
    for i, f in enumerate(findings, start=1):
        review = f["review_status"]
        cls = FINDING_STATUS_TEXT.get(f["classification"], f["classification"])
        prefix = {"rejected": "Rejected by auditor: ", "accepted": "", "edited": "", "pending": "Pending auditor review: ",
                  "needs_investigation": "Further investigation requested: ", "needs_evidence": "Additional evidence requested: "}.get(review, "")
        text = f"{f['finding_id']} ({cls}, {f['severity']} risk): {prefix}{f['title']}. {f['explanation'] or ''}"
        refs = [r.get("ref") for r in (f["evidence_refs"] or []) if r.get("ref")]
        st = _stmt(conn, "J", i, text, refs, f.get("origin") or "agent", needs_review=review == "pending", conflict=f["classification"] == "conflicting_evidence")
        st["finding_id"] = f["finding_id"]
        st["review_status"] = review
        fstmts.append(st)
        frows.append([f["finding_id"], ", ".join(f["transaction_ids"] or []), f["exception_type"], cls, f["severity"],
                      money(f["amount"]) if f["amount"] is not None else "-", review])
    add("exceptions_findings", fstmts or [_stmt(conn, "J", 1, "No findings recorded.", None, "system")],
        table={"columns": ["Finding", "Transaction(s)", "Type", "Classification", "Risk", "Amount", "Review"], "rows": frows})
    lim = agent_list("K", draft.get("limitations"))
    untested = sorted(set(k for k in ("duplicate_detection", "budget_compliance", "missing_documentation", "policy_threshold", "approval_verification",
                                      "period_compliance", "amount_reconciliation")) - {t["test_type"] for t in tests})
    lim.append(_stmt(conn, "K", 90, "Tests not performed: " + (", ".join(untested) if untested else "none of the core procedures were omitted") +
                     ". Coverage is limited to the tests listed; other exceptions may exist.", None, "system"))
    lim.append(_stmt(conn, "K", 91, "Receipts were read from their text layer; scanned images without text cannot be verified automatically.", None, "system"))
    add("limitations", lim)
    proposed = draft.get("draft_conclusion") if draft.get("draft_conclusion") in CONCLUSIONS else None
    ctext = draft.get("conclusion_text") or "No conclusion drafted by the agent."
    cst = _stmt(conn, "L", 1, f"Draft conclusion proposed by the agent: {CONCLUSIONS.get(proposed, 'none')}. {ctext} "
                              "This is a proposal; the auditor selects the conclusion at sign-off.", draft.get("conclusion_refs"), "agent", needs_review=True)
    add("conclusion", [cst])
    add("review_approval", [_stmt(conn, "M", 1, "Status: draft prepared with AI assistance. Not reviewed or signed.", None, "system")])
    content = {"workpaper_id": wp_id, "version": version, "engagement_id": scope.engagement_id, "proposed_conclusion": proposed,
               "sections": [secs[k] for _, k, _ in SECTIONS], "generated_by": actor, "source_run_id": source_run_id,
               "ai_draft_notice": "AI-generated draft. Statements marked AI were drafted by the agent and must be reviewed by an auditor."}
    # carry forward accepted sections whose content is unchanged from the previous version
    prev_wp = db.row(conn.execute("SELECT * FROM workpapers WHERE engagement_id = ? ORDER BY version DESC LIMIT 1", (scope.engagement_id,)).fetchone())
    if prev_wp and not prev_wp["locked"]:
        conn.execute("UPDATE workpapers SET status = 'superseded' WHERE workpaper_id = ?", (prev_wp["workpaper_id"],))
    ts = db.now()
    conn.execute("INSERT INTO workpapers(workpaper_id, engagement_id, version, status, content, conclusion, source_run_id, locked, stale, created_at, updated_at)"
                 " VALUES (?,?,?,?,?,?,?,?,?,?,?)", (wp_id, scope.engagement_id, version, "draft", db.j(content), proposed, source_run_id, 0, 0, ts, ts))
    conn.execute("INSERT INTO workpaper_revisions(workpaper_id, section_key, statement_id, actor, actor_role, action, before, after, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                 (wp_id, None, None, actor, "agent" if actor == "agent" else "auditor", "generated", None, db.j({"version": version}), ts))
    conn.execute("UPDATE audit_engagements SET status = 'in_review', updated_at = ? WHERE engagement_id = ?", (ts, scope.engagement_id))
    return {"workpaper_id": wp_id, "version": version, "quality": quality_checks(conn, wp_id)}


# ------------------------------------------------------------------------------------------------
def get_workpaper(conn, workpaper_id: str) -> dict:
    w = db.row(conn.execute("SELECT * FROM workpapers WHERE workpaper_id = ?", (workpaper_id,)).fetchone())
    if not w:
        raise ToolError(f"Workpaper {workpaper_id} does not exist.")
    return w


def quality_checks(conn, workpaper_id: str) -> dict:
    w = get_workpaper(conn, workpaper_id)
    c = w["content"]
    issues = []
    for s in c["sections"]:
        for st in s["statements"]:
            resolved = bool(st.get("resolution"))
            if st["status"] == "unsupported" and st["origin"] == "agent" and not resolved:
                issues.append({"severity": "blocking", "section": s["key"], "statement_id": st["id"],
                               "message": "Unsupported AI statement: edit it, add evidence, or document a resolution."})
            elif st["status"] == "conflicting" and not resolved:
                issues.append({"severity": "blocking", "section": s["key"], "statement_id": st["id"],
                               "message": "Conflicting evidence must be escalated and resolved with a note."})
            elif st["status"] == "partially_supported" and not resolved:
                issues.append({"severity": "warning", "section": s["key"], "statement_id": st["id"],
                               "message": "Some references could not be validated."})
            elif st["status"] == "requires_review" and not resolved and s["key"] != "conclusion":
                issues.append({"severity": "warning", "section": s["key"], "statement_id": st["id"], "message": "Requires auditor review."})
    fs = db.rows(conn.execute("SELECT finding_id, review_status, severity, classification FROM audit_findings WHERE engagement_id = ?", (w["engagement_id"],)))
    for f in fs:
        if f["review_status"] in ("pending", "needs_investigation", "needs_evidence"):
            issues.append({"severity": "blocking", "section": "exceptions_findings", "statement_id": None, "finding_id": f["finding_id"],
                           "message": f"{f['finding_id']} is unresolved ({f['review_status'].replace('_', ' ')})."})
    open_req = conn.execute("SELECT COUNT(*) FROM human_requests WHERE engagement_id = ? AND status = 'open'", (w["engagement_id"],)).fetchone()[0]
    if open_req:
        issues.append({"severity": "blocking", "section": None, "statement_id": None, "message": f"{open_req} agent question(s) await an auditor answer."})
    accepted_exc = [f for f in fs if f["review_status"] in ("accepted", "edited") and f["classification"] not in ("no_exception",)]
    if c.get("proposed_conclusion") == "no_exceptions_within_scope" and accepted_exc:
        issues.append({"severity": "blocking", "section": "conclusion", "statement_id": "S-L01",
                       "message": "The draft conclusion says no exceptions, but accepted exceptions exist."})
    if w["stale"]:
        issues.append({"severity": "warning", "section": None, "statement_id": None,
                       "message": "Findings changed after this draft was generated. Regenerate the draft to include the latest decisions."})
    for s in c["sections"]:
        if not s["accepted"]:
            issues.append({"severity": "signoff", "section": s["key"], "statement_id": None, "message": f"Section {s['letter']} ({s['title']}) not yet accepted."})
    for q in (w.get("qa_report") or {}).get("issues", []):
        if not q.get("dismissed"):
            issues.append({"severity": "warning", "section": q.get("section"), "statement_id": q.get("statement_id"), "message": "AI QA: " + q.get("message", ""), "source": "ai_qa"})
    return {"blocking": [i for i in issues if i["severity"] == "blocking"], "warnings": [i for i in issues if i["severity"] == "warning"],
            "signoff": [i for i in issues if i["severity"] == "signoff"], "issues": issues}


def _require_editable(w: dict) -> None:
    if w["locked"]:
        raise ToolError("This workpaper is signed and locked. Create a new revision to make changes.")
    if w["status"] == "superseded":
        raise ToolError("This version has been superseded by a newer draft.")


def _save(conn, w: dict, content: dict) -> None:
    conn.execute("UPDATE workpapers SET content = ?, updated_at = ? WHERE workpaper_id = ?", (db.j(content), db.now(), w["workpaper_id"]))


def _find(content: dict, section_key: str, statement_id: str | None = None):
    s = next((s for s in content["sections"] if s["key"] == section_key), None)
    if not s:
        raise ToolError(f"Section {section_key} does not exist.")
    if statement_id is None:
        return s, None
    st = next((x for x in s["statements"] if x["id"] == statement_id), None)
    if not st:
        raise ToolError(f"Statement {statement_id} does not exist in {section_key}.")
    return s, st


def edit_statement(conn, workpaper_id: str, section_key: str, statement_id: str, text: str, actor: str, role: str, refs: list | None = None) -> dict:
    w = get_workpaper(conn, workpaper_id)
    _require_editable(w)
    content = w["content"]
    s, st = _find(content, section_key, statement_id)
    before = copy.deepcopy(st)
    st["text"] = text.strip()
    st["edited"] = True
    st["origin"] = "auditor"
    st["ai_generated"] = False
    if refs is not None:
        v = validate_refs(conn, refs)
        st["refs"] = [r["resolved"] | {"ref": r["ref"], "valid": r["valid"], "reason": r["reason"]} if r.get("resolved") else {"ref": r["ref"], "valid": False, "reason": r["reason"]} for r in v["refs"]]
        st["status"] = v["status"] if refs else "auditor_attested"
    elif st["status"] in ("unsupported", "requires_review", "partially_supported"):
        st["status"] = "auditor_attested"
    s["accepted"] = False
    _save(conn, w, content)
    conn.execute("INSERT INTO workpaper_revisions(workpaper_id, section_key, statement_id, actor, actor_role, action, before, after, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                 (workpaper_id, section_key, statement_id, actor, role, "edited", db.j(before), db.j(st), db.now()))
    return st


def resolve_statement(conn, workpaper_id: str, section_key: str, statement_id: str, note: str, actor: str, role: str) -> dict:
    if not (note or "").strip():
        raise ToolError("A resolution note is required.")
    w = get_workpaper(conn, workpaper_id)
    _require_editable(w)
    content = w["content"]
    s, st = _find(content, section_key, statement_id)
    st["resolution"] = {"note": note.strip(), "by": actor, "role": role, "at": db.now()}
    _save(conn, w, content)
    conn.execute("INSERT INTO workpaper_revisions(workpaper_id, section_key, statement_id, actor, actor_role, action, before, after, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                 (workpaper_id, section_key, statement_id, actor, role, "resolved", None, db.j(st["resolution"]), db.now()))
    return st


def set_section_accepted(conn, workpaper_id: str, section_key: str, accepted: bool, actor: str, role: str) -> dict:
    w = get_workpaper(conn, workpaper_id)
    _require_editable(w)
    content = w["content"]
    s, _ = _find(content, section_key)
    if accepted:
        bad = [st["id"] for st in s["statements"] if st["status"] in ("unsupported", "conflicting") and st["origin"] == "agent" and not st.get("resolution")]
        bad += [st["id"] for st in s["statements"] if st["status"] == "conflicting" and not st.get("resolution") and st["id"] not in bad]
        if bad:
            raise ToolError(f"Section {s['letter']} has unresolved unsupported or conflicting statements ({', '.join(bad)}). Edit or resolve them first.")
    s["accepted"] = accepted
    s["accepted_by"] = actor if accepted else None
    s["accepted_at"] = db.now() if accepted else None
    _save(conn, w, content)
    conn.execute("INSERT INTO workpaper_revisions(workpaper_id, section_key, statement_id, actor, actor_role, action, before, after, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                 (workpaper_id, section_key, None, actor, role, "section_accepted" if accepted else "section_reopened", None, None, db.now()))
    return s


def replace_section_statements(conn, workpaper_id: str, section_key: str, statements: list[dict], actor: str, role: str) -> dict:
    w = get_workpaper(conn, workpaper_id)
    _require_editable(w)
    content = w["content"]
    s, _ = _find(content, section_key)
    before = copy.deepcopy(s["statements"])
    keep = [st for st in s["statements"] if st["origin"] == "system"]
    new = [_stmt(conn, s["letter"], i, it.get("text", ""), it.get("evidence_refs"), "agent", bool(it.get("needs_review")), bool(it.get("conflict")))
           for i, it in enumerate(statements, start=20)]
    s["statements"] = new + keep
    s["accepted"] = False
    _save(conn, w, content)
    conn.execute("INSERT INTO workpaper_revisions(workpaper_id, section_key, statement_id, actor, actor_role, action, before, after, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                 (workpaper_id, section_key, None, actor, role, "section_revised_by_agent", db.j(before), db.j(s["statements"]), db.now()))
    return s


def sign_preparer(conn, workpaper_id: str, name: str, role: str, conclusion: str, attestation: bool) -> dict:
    w = get_workpaper(conn, workpaper_id)
    _require_editable(w)
    if role != "auditor":
        raise ToolError("Only the Auditor role can sign as preparer.")
    if not (name or "").strip():
        raise ToolError("Enter your name to sign.")
    if not attestation:
        raise ToolError("Confirm the review attestation to sign.")
    if conclusion not in CONCLUSIONS:
        raise ToolError("Select a conclusion.")
    q = quality_checks(conn, workpaper_id)
    if q["blocking"] or q["signoff"]:
        raise ToolError(f"Sign-off blocked: {len(q['blocking'])} blocking issue(s) and {len(q['signoff'])} section(s) not accepted.")
    content = w["content"]
    m = next(s for s in content["sections"] if s["key"] == "review_approval")
    m["statements"].append({"id": "S-M02", "text": f"Prepared and signed by {name} (Auditor) on {db.now()}. Conclusion: {CONCLUSIONS[conclusion]}.",
                            "origin": "auditor", "ai_generated": False, "status": "auditor_attested", "refs": [], "resolution": None, "edited": False})
    conn.execute("UPDATE workpapers SET status='preparer_signed', preparer=?, preparer_signed_at=?, conclusion=?, attestation=1, content=?, updated_at=? WHERE workpaper_id=?",
                 (name.strip(), db.now(), conclusion, db.j(content), db.now(), workpaper_id))
    conn.execute("UPDATE audit_engagements SET status='awaiting_approval', updated_at=? WHERE engagement_id=?", (db.now(), w["engagement_id"]))
    db.log_action(conn, name, role, "workpaper_signed_preparer", w["engagement_id"], "workpaper", workpaper_id, after={"conclusion": conclusion})
    return get_workpaper(conn, workpaper_id)


def manager_decision(conn, workpaper_id: str, name: str, role: str, approve: bool, comments: str | None) -> dict:
    w = get_workpaper(conn, workpaper_id)
    if role != "audit_manager":
        raise ToolError("Only the Audit Manager role can approve or return a workpaper.")
    if w["status"] != "preparer_signed":
        raise ToolError("The preparer must sign before the manager can review.")
    content = w["content"]
    m = next(s for s in content["sections"] if s["key"] == "review_approval")
    if approve:
        m["statements"].append({"id": "S-M03", "text": f"Reviewed and approved by {name} (Audit Manager) on {db.now()}." + (f" Comments: {comments}" if comments else ""),
                                "origin": "auditor", "ai_generated": False, "status": "auditor_attested", "refs": [], "resolution": None, "edited": False})
        conn.execute("UPDATE workpapers SET status='approved', reviewer=?, reviewer_signed_at=?, reviewer_comments=?, locked=1, content=?, updated_at=? WHERE workpaper_id=?",
                     (name, db.now(), comments, db.j(content), db.now(), workpaper_id))
        conn.execute("UPDATE audit_engagements SET status='completed', updated_at=? WHERE engagement_id=?", (db.now(), w["engagement_id"]))
    else:
        if not (comments or "").strip():
            raise ToolError("Add comments when returning a workpaper.")
        conn.execute("UPDATE workpapers SET status='draft', preparer=NULL, preparer_signed_at=NULL, attestation=0, reviewer_comments=?, updated_at=? WHERE workpaper_id=?",
                     (comments, db.now(), workpaper_id))
        conn.execute("UPDATE audit_engagements SET status='in_review', updated_at=? WHERE engagement_id=?", (db.now(), w["engagement_id"]))
    db.log_action(conn, name, role, "workpaper_approved" if approve else "workpaper_returned", w["engagement_id"], "workpaper", workpaper_id, after={"comments": comments})
    return get_workpaper(conn, workpaper_id)


def new_revision(conn, workpaper_id: str, actor: str, role: str, reason: str) -> dict:
    w = get_workpaper(conn, workpaper_id)
    if not w["locked"]:
        raise ToolError("Only signed workpapers need a new revision; edit this draft directly.")
    if not (reason or "").strip():
        raise ToolError("Give a reason for the revision.")
    version = (conn.execute("SELECT MAX(version) FROM workpapers WHERE engagement_id=?", (w["engagement_id"],)).fetchone()[0] or 0) + 1
    content = copy.deepcopy(w["content"])
    new_id = f"WP-{w['engagement_id']}-v{version}"
    content.update(workpaper_id=new_id, version=version, revision_of=workpaper_id, revision_reason=reason)
    for s in content["sections"]:
        s["accepted"] = False
    ts = db.now()
    conn.execute("INSERT INTO workpapers(workpaper_id, engagement_id, version, status, content, conclusion, source_run_id, locked, stale, created_at, updated_at)"
                 " VALUES (?,?,?,?,?,?,?,?,?,?,?)", (new_id, w["engagement_id"], version, "draft", db.j(content), w["conclusion"], w["source_run_id"], 0, 0, ts, ts))
    conn.execute("INSERT INTO workpaper_revisions(workpaper_id, section_key, statement_id, actor, actor_role, action, before, after, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                 (new_id, None, None, actor, role, "revision_created", db.j({"from": workpaper_id}), db.j({"reason": reason}), ts))
    db.log_action(conn, actor, role, "workpaper_revision_created", w["engagement_id"], "workpaper", new_id, before={"from": workpaper_id}, after={"reason": reason})
    return get_workpaper(conn, new_id)
