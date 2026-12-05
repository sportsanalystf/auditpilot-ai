"""Deterministic audit procedures. All arithmetic happens here, never in the language model."""
from __future__ import annotations

import random
import re
import statistics
from collections import defaultdict
from datetime import date

from app.database import db
from app.rag.retrieval import applicable_rules
from app.tools.context import Scope, ToolError, money, scoped_transactions

TEST_CATALOG = {
    "duplicate_detection": ("Duplicate transaction detection", "Compares invoice numbers, receipt numbers, merchant, date, amount and employee to find exact and potential duplicate claims."),
    "budget_compliance": ("Budget compliance", "Compares individual and category spending against approved budgets, counting only approved reallocations."),
    "missing_documentation": ("Missing documentation", "Checks every transaction at or above the receipt threshold for a matching receipt or invoice and a business purpose."),
    "policy_threshold": ("Expense policy threshold compliance", "Compares lodging nightly rates and meal per diems with the policy limits in effect on the expense date."),
    "approval_verification": ("Approval verification", "Checks for an approval record, second-level approval at or above the threshold, self-approval, approver authority and approved amount."),
    "period_compliance": ("Period compliance", "Checks that expenses fall inside the audit period and were submitted within the policy deadline."),
    "amount_reconciliation": ("Transaction amount reconciliation", "Compares each ledger amount with the total on its receipt or invoice."),
    "category_compliance": ("Expense category compliance", "Flags categories outside the permitted list and descriptions that match non-reimbursable items."),
    "unusual_expenditure": ("Unusual expenditure analysis", "Finds split purchases just below the approval threshold and statistical outliers within each category."),
    "identifier_consistency": ("Identifier consistency", "Checks employee ID, name and department against the employee master record."),
    "budget_reallocation": ("Budget reallocation reconciliation", "Checks budget transfers above the policy threshold for the required approvals."),
}


def _d(s: str | None) -> date | None:
    try:
        return date.fromisoformat(str(s)[:10])
    except Exception:
        return None


def _rule_ref(r: dict) -> dict:
    return {"text": f"{r['description']} ({r['policy_id']} v{r['version']} s.{r['section']}, effective {r['effective_from']}"
                    + (f" to {r['effective_to']}" if r.get('effective_to') else "") + ")",
            "evidence_ids": [f"RULE:{r['rule_id']}", f"POL:{r['policy_id']}@{r['version']}#{r['section']}"]}


def _one_rule(conn, key: str, on: str | None, scope: Scope) -> dict | None:
    rs = applicable_rules(conn, key, on_date=on) if on else applicable_rules(conn, key, period=scope.period)
    return rs[0] if rs else None


def _exc(t: dict | None, kind: str, cls: str, sev: str, actual: str, expected: str, explanation: str, evidence_ids: list[str],
         tids: list[str] | None = None, amount: float | None = None) -> dict:
    return {"transaction_ids": tids or ([t["transaction_id"]] if t else []), "employee_id": t["employee_id"] if t else None,
            "employee_name": t["employee_name"] if t else None, "amount": amount if amount is not None else (t["amount"] if t else None),
            "exception_kind": kind, "classification_hint": cls, "severity_hint": sev, "actual": actual, "expected": expected,
            "explanation": explanation, "evidence_ids": evidence_ids}


def _receipts(conn, scope: Scope) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = defaultdict(list)
    for r in db.rows(conn.execute(
            "SELECT e.evidence_id, e.transaction_id, e.document_type, e.extracted_fields, e.extraction_status, e.file_name, e.flags "
            "FROM evidence_documents e JOIN engagement_documents ed ON ed.evidence_id = e.evidence_id "
            "WHERE ed.engagement_id = ? AND ed.included = 1 AND e.transaction_id IS NOT NULL", (scope.engagement_id,))):
        out[r["transaction_id"]].append(r)
    return out


# ------------------------------------------------------------------------------------------------
def t_duplicate(conn, scope, txns, p):
    window = int(p.get("window_days", 7))
    exc, seen_pairs = [], set()
    groups = defaultdict(list)
    for t in txns:
        if t.get("invoice_number"):
            groups[("invoice", t["invoice_number"])].append(t)
        if t.get("receipt_id"):
            groups[("receipt", t["receipt_id"])].append(t)
        groups[("exact", t["employee_id"], t["merchant"], round(t["amount"], 2), t["transaction_date"])].append(t)
    for key, g in groups.items():
        ids = sorted({t["transaction_id"] for t in g})
        if len(ids) < 2 or tuple(ids) in seen_pairs:
            continue
        seen_pairs.add(tuple(ids))
        g = sorted(g, key=lambda t: (t["submission_date"] or "", t["transaction_id"]))
        first, dupes = g[0], g[1:]
        basis = {"invoice": f"same invoice number {key[1]}", "receipt": f"same receipt {key[1]}",
                 "exact": "same employee, merchant, amount and date"}[key[0]]
        exc.append(_exc(dupes[-1], "exact_duplicate", "exception", "high",
                        f"{len(ids)} claims ({', '.join(ids)}) with {basis}; {money(sum(t['amount'] for t in dupes))} claimed more than once",
                        "Each expense claimed once (POL-FER s.5)",
                        f"{', '.join(t['transaction_id'] for t in dupes)} repeat{'s' if len(dupes) == 1 else ''} {first['transaction_id']} ({basis}). "
                        f"First submitted {first['submission_date']}; repeat submitted {dupes[-1]['submission_date']}.",
                        [f"TXN:{i}" for i in ids] + ["POL:POL-FER@3.0#5"], tids=ids, amount=round(sum(t["amount"] for t in dupes), 2)))
    exact_ids = {i for e in exc for i in e["transaction_ids"]}
    by_emp = defaultdict(list)
    for t in txns:
        by_emp[(t["employee_id"], t["merchant"], round(t["amount"], 2))].append(t)
    for key, g in by_emp.items():
        g = sorted(g, key=lambda t: t["transaction_date"])
        for a, b in zip(g, g[1:]):
            da, dbb = _d(a["transaction_date"]), _d(b["transaction_date"])
            if not da or not dbb or (dbb - da).days > window or {a["transaction_id"], b["transaction_id"]} <= exact_ids:
                continue
            exc.append(_exc(b, "potential_duplicate", "potential_exception", "medium",
                            f"{a['transaction_id']} and {b['transaction_id']}: same employee, merchant ({a['merchant']}) and amount ({money(a['amount'])}), "
                            f"{(dbb - da).days} day(s) apart",
                            "Each expense claimed once (POL-FER s.5)",
                            f"Invoice numbers differ ({a['invoice_number'] or 'none'} vs {b['invoice_number'] or 'none'}) and descriptions are "
                            f"'{a['description']}' / '{b['description']}'. This may be legitimate (for example two legs of one trip); inspect the receipts before concluding.",
                            [f"TXN:{a['transaction_id']}", f"TXN:{b['transaction_id']}", "POL:POL-FER@3.0#5"],
                            tids=[a["transaction_id"], b["transaction_id"]], amount=b["amount"]))
    return exc, [{"text": "An expense may be claimed only once; the same receipt or invoice may not be submitted twice.", "evidence_ids": ["POL:POL-FER@3.0#5"]}]


def t_budget(conn, scope, txns, p):
    exc, criteria = [], [{"text": "Expenditure above an individual allocation is not reimbursable without an approved supplemental allocation.",
                          "evidence_ids": ["POL:POL-BUD@1.4#2", "RULE:R-11"]},
                         {"text": "Reallocations over $250 require Chair and Finance approval before funds are spent.", "evidence_ids": ["POL:POL-BUD@1.4#4", "RULE:R-12"]}]
    budgets = {b["budget_id"]: b for b in db.rows(conn.execute("SELECT * FROM budgets"))}
    ind = {b["employee_id"]: b for b in budgets.values() if b.get("employee_id")}
    spend = defaultdict(float)
    rows_by = defaultdict(list)
    for t in txns:
        spend[t["employee_id"]] += t["amount"]
        rows_by[t["employee_id"]].append(t["transaction_id"])
    summary = []
    for emp, total in sorted(spend.items()):
        b = ind.get(emp)
        total = round(total, 2)
        if not b:
            exc.append(_exc(None, "missing_budget_allocation", "insufficient_evidence", "medium", f"{emp} spent {money(total)}", "An individual budget allocation",
                            f"No individual budget allocation was found for {emp}.", [f"TXN:{i}" for i in rows_by[emp]], tids=rows_by[emp], amount=total))
            continue
        summary.append({"budget_id": b["budget_id"], "employee_id": emp, "allocated": b["allocated_amount"], "spent": total,
                        "remaining": round(b["allocated_amount"] - total, 2), "utilization_pct": round(100 * total / b["allocated_amount"], 1)})
        if total > b["allocated_amount"] + 0.005:
            over = round(total - b["allocated_amount"], 2)
            name = next(t["employee_name"] for t in txns if t["employee_id"] == emp)
            exc.append({**_exc(None, "individual_budget_overrun", "exception", "high", f"{money(total)} claimed in {len(rows_by[emp])} transactions",
                               f"{money(b['allocated_amount'])} individual allocation ({b['budget_id']})",
                               f"{name} ({emp}) exceeded the approved allocation by {money(over)}.",
                               [f"BUD:{b['budget_id']}"] + [f"TXN:{i}" for i in rows_by[emp]] + ["POL:POL-BUD@1.4#2"], tids=rows_by[emp], amount=over),
                        "employee_id": emp, "employee_name": name})
    # category budgets with approved changes only
    changes = db.rows(conn.execute("SELECT * FROM budget_changes"))
    cat_spend, cat_rows = defaultdict(float), defaultdict(list)
    for t in txns:
        if t.get("budget_id"):
            cat_spend[t["budget_id"]] += t["amount"]
            cat_rows[t["budget_id"]].append(t["transaction_id"])
    for bid, total in sorted(cat_spend.items()):
        b = budgets.get(bid)
        if not b:
            continue
        approved_adj = sum(c["amount"] for c in changes if c["to_budget_id"] == bid and c["approved_by"] and c["finance_approved_by"]) - \
            sum(c["amount"] for c in changes if c["from_budget_id"] == bid and c["approved_by"] and c["finance_approved_by"])
        unapproved_in = [c for c in changes if c["to_budget_id"] == bid and not (c["approved_by"] and c["finance_approved_by"])]
        alloc = round(b["allocated_amount"] + approved_adj, 2)
        total = round(total, 2)
        summary.append({"budget_id": bid, "category": b["category"], "allocated": b["allocated_amount"], "approved_adjustments": approved_adj,
                        "adjusted_allocation": alloc, "spent": total, "remaining": round(alloc - total, 2), "utilization_pct": round(100 * total / alloc, 1) if alloc else None})
        if total > alloc + 0.005:
            over = round(total - alloc, 2)
            note = ""
            if unapproved_in:
                note = (f" An unapproved reallocation ({', '.join(c['change_id'] for c in unapproved_in)}, {money(sum(c['amount'] for c in unapproved_in))}) "
                        "would cover the gap, but it lacks the required approvals and is not counted.")
            exc.append(_exc(None, "category_budget_overrun", "exception", "medium", f"{money(total)} charged to {bid}",
                            f"{money(alloc)} adjusted allocation ({money(b['allocated_amount'])} plus approved changes {money(approved_adj)})",
                            f"Category budget {bid} ({b['category']}) is over by {money(over)}.{note}",
                            [f"BUD:{bid}"] + [f"BCH:{c['change_id']}" for c in unapproved_in] + ["POL:POL-BUD@1.4#4"], tids=cat_rows[bid], amount=over))
    return exc, criteria, {"budget_summary": summary}


def t_missing_docs(conn, scope, txns, p):
    rule = _one_rule(conn, "receipt_required_min", None, scope)
    min_amt = rule["value"] if rule else 25
    rec = _receipts(conn, scope)
    exc = []
    for t in txns:
        docs = [r for r in rec.get(t["transaction_id"], []) if r["document_type"] in ("receipt", "invoice")]
        if t["amount"] >= min_amt and not docs:
            why = "The ledger has no receipt ID and no matching receipt was found in the evidence repository." if not t.get("receipt_id") \
                else f"The ledger cites receipt {t['receipt_id']}, but no matching document is in the engagement's evidence."
            exc.append(_exc(t, "missing_receipt", "insufficient_evidence", "medium", "No receipt or invoice found",
                            f"Itemized receipt for expenses of {money(min_amt)} or more", why + " The expense cannot be verified; this is not by itself evidence of misconduct.",
                            [f"TXN:{t['transaction_id']}", "POL:POL-DOC@1.2#2", "RULE:R-08"]))
        if not (t.get("description") or "").strip():
            exc.append(_exc(t, "missing_business_purpose", "insufficient_evidence", "low", "Blank description", "Stated business purpose (POL-FER s.2.2)",
                            "The claim has no business purpose.", [f"TXN:{t['transaction_id']}", "POL:POL-FER@3.0#2.2"]))
    return exc, [_rule_ref(rule)] if rule else []


def t_threshold(conn, scope, txns, p):
    exc, criteria = [], []
    decision = (scope.policy_decisions or {}).get("lodging_nightly_cap")
    rec = _receipts(conn, scope)
    for t in txns:
        if t["expense_category"] == "Lodging":
            nights = t.get("nights")
            if not nights:
                for r in rec.get(t["transaction_id"], []):
                    nights = (r.get("extracted_fields") or {}).get("nights") or nights
            if not nights:
                exc.append(_exc(t, "lodging_nights_unknown", "insufficient_evidence", "low", "Number of nights not recorded",
                                "Nightly rate within the lodging cap", "The nightly rate cannot be computed without the number of nights.",
                                [f"TXN:{t['transaction_id']}"]))
                continue
            rate = round(t["amount"] / nights, 2)
            rules = applicable_rules(conn, "lodging_nightly_cap", on_date=t["transaction_date"])
            if decision:
                chosen = [r for r in rules if r["rule_id"] == decision.get("rule_id")] or rules
                rules = chosen[:1]
            for r in rules:
                ref = _rule_ref(r)
                if ref not in criteria:
                    criteria.append(ref)
            if not rules:
                continue
            over = [r for r in rules if rate > r["value"] + 0.005]
            ev = [f"TXN:{t['transaction_id']}"] + [f"RULE:{r['rule_id']}" for r in rules] + [f"POL:{r['policy_id']}@{r['version']}#{r['section']}" for r in rules]
            caps = " / ".join(f"{money(r['value'])} ({r['policy_id']} v{r['version']})" for r in rules)
            if over and len(over) == len(rules):
                exc.append(_exc(t, "lodging_over_cap", "exception", "high", f"{money(t['amount'])} for {nights} night(s) = {money(rate)} per night",
                                f"At most {caps} per night", f"The nightly rate exceeds every lodging cap in force on {t['transaction_date']} by "
                                f"{money(round(rate - max(r['value'] for r in rules), 2))} or more. Excess over the cap: "
                                f"{money(round(t['amount'] - nights * max(r['value'] for r in rules), 2))}.", ev,
                                amount=round(t["amount"] - nights * max(r["value"] for r in rules), 2)))
            elif over:
                exc.append(_exc(t, "lodging_cap_conflict", "requires_auditor_decision", "medium", f"{money(rate)} per night for {nights} night(s)",
                                f"Conflicting caps in force: {caps}",
                                f"The rate is within {', '.join(r['policy_id'] + ' v' + r['version'] for r in rules if r not in over)} but over "
                                f"{', '.join(r['policy_id'] + ' v' + r['version'] for r in over)}. Both policies are in force for this date. "
                                "The auditor must confirm which policy applies.", ev))
        if t["expense_category"] == "Meals":
            m = re.search(r"(\d+)-day", t.get("description") or "")
            rule = _one_rule(conn, "meal_daily_per_diem", t["transaction_date"], scope)
            if m and rule:
                days = int(m.group(1))
                per_day = round(t["amount"] / days, 2)
                if _rule_ref(rule) not in criteria:
                    criteria.append(_rule_ref(rule))
                if per_day > rule["value"]:
                    exc.append(_exc(t, "meals_over_per_diem", "exception", "medium", f"{money(per_day)} per day over {days} days",
                                    f"At most {money(rule['value'])} per day", "Meals exceed the per diem.",
                                    [f"TXN:{t['transaction_id']}", f"RULE:{rule['rule_id']}"]))
    return exc, criteria


def t_approval(conn, scope, txns, p):
    exc = []
    appr = defaultdict(list)
    for a in db.rows(conn.execute("SELECT * FROM approvals")):
        appr[a["transaction_id"]].append(a)
    authority = db.rows(conn.execute("SELECT * FROM approval_authority"))
    chairs = {a["approver"] for a in authority if a["role"] in ("Department Chair", "Vice Provost", "Director of Finance")}
    deans = {a["approver"] for a in authority if a["role"] == "Dean"}
    memos = {r["transaction_id"]: r for r in db.rows(conn.execute("SELECT evidence_id, transaction_id FROM evidence_documents WHERE document_type='approval_memo'"))}
    for t in txns:
        tid = t["transaction_id"]
        a = appr.get(tid, [])
        thr = _one_rule(conn, "additional_approval_threshold", t["transaction_date"], scope)
        thr_v = thr["value"] if thr else 2500
        if not a:
            exc.append(_exc(t, "missing_approval", "exception", "high", f"No approval record; ledger status '{t['approval_status']}'",
                            "Department Chair approval before payment" + (f", plus Dean approval (amount ≥ {money(thr_v)})" if t["amount"] >= thr_v else ""),
                            "No approval record exists for this reimbursement.", [f"TXN:{tid}", "POL:POL-APR@2.0#2"] + (["POL:POL-APR@2.0#3", "RULE:R-05"] if t["amount"] >= thr_v else [])))
            continue
        aid = [f"APR:{x['approval_id']}" for x in a]
        if t["amount"] >= thr_v and not any(x["approver"] in deans for x in a):
            exc.append(_exc(t, "missing_additional_approval", "exception", "high", f"{money(t['amount'])} approved only by {', '.join(x['approver'] for x in a)}",
                            f"Dean approval for expenses of {money(thr_v)} or more", "The second-level approval is missing.", [f"TXN:{tid}", "POL:POL-APR@2.0#3", "RULE:R-05"] + aid))
        self_appr = [x for x in a if x["approver"] == t["employee_name"]]
        claimant_is_chair = t["employee_name"] in chairs
        if self_appr or (claimant_is_chair and not any(x["approver"] in deans for x in a)):
            exc.append(_exc(t, "self_approval", "exception", "high", f"Approved by {', '.join(x['approver'] for x in a)}; claimant {t['employee_name']}",
                            "No self-approval; a Chair's expenses must be approved by the Dean", "The claimant approved their own expense.",
                            [f"TXN:{tid}", "POL:POL-APR@2.0#4", "RULE:R-06"] + aid))
        for x in a:
            if x.get("approved_amount") is not None and x["approved_amount"] + 0.005 < t["amount"]:
                ev = [f"TXN:{tid}", f"APR:{x['approval_id']}", "POL:POL-APR@2.0#6"] + ([f"DOC:{memos[tid]['evidence_id']}"] if tid in memos else [])
                exc.append(_exc(t, "approved_amount_mismatch", "conflicting_evidence", "medium", f"Claimed {money(t['amount'])}; approved {money(x['approved_amount'])}",
                                "Reimbursed amount may not exceed the approved amount", "The claim and the approval disagree. The difference of "
                                f"{money(round(t['amount'] - x['approved_amount'], 2))} needs a new approval or an explanation.", ev,
                                amount=round(t["amount"] - x["approved_amount"], 2)))
            dept_ok = any(au["approver"] == x["approver"] and au["department"] in (t["department"], "ALL") for au in authority)
            if not dept_ok:
                exc.append(_exc(t, "approver_lacks_authority", "exception", "medium", f"Approved by {x['approver']}",
                                "An approver with authority for the department", "The approver is not authorised for this department.",
                                [f"TXN:{tid}", f"APR:{x['approval_id']}", "POL:POL-APR@2.0#5"]))
    return exc, [{"text": "Every reimbursement needs Chair approval; $2,500 or more also needs the Dean; no self-approval; reimbursement may not exceed the approved amount.",
                  "evidence_ids": ["POL:POL-APR@2.0#2", "POL:POL-APR@2.0#3", "POL:POL-APR@2.0#4", "POL:POL-APR@2.0#6"]}]


def t_period(conn, scope, txns, p):
    exc = []
    rule = _one_rule(conn, "submission_deadline_days", None, scope)
    days = int(rule["value"]) if rule else 60
    start, end = _d(scope.period_start), _d(scope.period_end)
    for t in txns:
        td, sd = _d(t["transaction_date"]), _d(t["submission_date"])
        if not td:
            exc.append(_exc(t, "invalid_date", "insufficient_evidence", "medium", f"Transaction date '{t['transaction_date']}'", "A valid ISO date",
                            "The transaction date is missing or invalid.", [f"TXN:{t['transaction_id']}"]))
            continue
        if td < start or td > end:
            exc.append(_exc(t, "out_of_period", "exception", "high", f"Expense dated {td}", f"Within {scope.period_start} to {scope.period_end}",
                            f"The expense is outside the audit period but is recorded in the {scope.financial_year} ledger.",
                            [f"TXN:{t['transaction_id']}", "POL:POL-BUD@1.4#5"]))
        if sd and (sd - td).days > days:
            exc.append(_exc(t, "late_submission", "potential_exception", "low", f"Submitted {(sd - td).days} days after the expense",
                            f"Within {days} days", "Late claims need a written explanation approved by the Chair; none is on file in the evidence reviewed.",
                            [f"TXN:{t['transaction_id']}", "POL:POL-DOC@1.2#3", "RULE:R-09"]))
    return exc, [{"text": f"Expenses must fall in the fiscal year charged ({scope.period_start} to {scope.period_end}) and be submitted within {days} days.",
                  "evidence_ids": ["POL:POL-BUD@1.4#5", "POL:POL-DOC@1.2#3"]}]


def t_amounts(conn, scope, txns, p):
    rule = _one_rule(conn, "amount_match_tolerance", None, scope)
    tol = rule["value"] if rule else 0
    rec = _receipts(conn, scope)
    exc, compared = [], 0
    for t in txns:
        docs = [r for r in rec.get(t["transaction_id"], []) if r["document_type"] in ("receipt", "invoice")]
        if not docs:
            continue
        d = docs[0]
        total = (d.get("extracted_fields") or {}).get("total")
        if total is None:
            exc.append(_exc(t, "receipt_total_unreadable", "insufficient_evidence", "low", "Receipt total could not be extracted",
                            "Receipt total matching the ledger", "The receipt total could not be read; compare manually.", [f"TXN:{t['transaction_id']}", f"DOC:{d['evidence_id']}"]))
            continue
        compared += 1
        if abs(total - t["amount"]) > tol + 0.005:
            exc.append(_exc(t, "amount_mismatch", "exception", "medium", f"Ledger {money(t['amount'])}; receipt {money(total)}",
                            "Ledger amount equals the receipt total", f"Difference of {money(round(t['amount'] - total, 2))} between the ledger and receipt {d['file_name']}.",
                            [f"TXN:{t['transaction_id']}", f"DOC:{d['evidence_id']}", "POL:POL-DOC@1.2#4", "RULE:R-10"], amount=round(t["amount"] - total, 2)))
    return exc, [{"text": "The claimed amount must match the receipt or invoice total exactly.", "evidence_ids": ["POL:POL-DOC@1.2#4", "RULE:R-10"]}], {"receipts_compared": compared}


def t_category(conn, scope, txns, p):
    perm = _one_rule(conn, "permitted_categories", None, scope)
    kw = _one_rule(conn, "non_reimbursable_keywords", None, scope)
    allowed = {c.strip().lower() for c in (perm["applies_to"] if perm else "").split(";") if c.strip()}
    words = [w.strip().lower() for w in (kw["applies_to"] if kw else "").split(";") if w.strip()]
    exc = []
    for t in txns:
        cat = (t["expense_category"] or "").lower()
        text = f"{t.get('description') or ''} {t.get('merchant') or ''}".lower()
        hit = [w for w in words if re.search(r"\b" + re.escape(w) + r"\b", text)]
        if allowed and cat not in allowed:
            exc.append(_exc(t, "unpermitted_category", "exception", "medium", f"Category '{t['expense_category']}'", "One of the permitted categories",
                            f"'{t['expense_category']}' is not a permitted category" + (f"; the description matches non-reimbursable item(s): {', '.join(hit)}" if hit else "") + ".",
                            [f"TXN:{t['transaction_id']}", "POL:POL-FER@3.0#2.1", "POL:POL-FER@3.0#4", "RULE:R-13"]))
        elif hit:
            exc.append(_exc(t, "non_reimbursable_item", "potential_exception", "medium", f"Description mentions {', '.join(hit)}",
                            "No personal expenses", "The description matches a non-reimbursable item; confirm with the receipt.",
                            [f"TXN:{t['transaction_id']}", "POL:POL-FER@3.0#4", "RULE:R-14"]))
    return exc, [r for r in (_rule_ref(perm) if perm else None, _rule_ref(kw) if kw else None) if r]


def t_unusual(conn, scope, txns, p):
    thr_rule = _one_rule(conn, "additional_approval_threshold", None, scope)
    thr = thr_rule["value"] if thr_rule else 2500
    win = int(p.get("split_window_days", 14))
    exc, observations = [], []
    groups = defaultdict(list)
    for t in txns:
        groups[(t["employee_id"], t["merchant"])].append(t)
    for (emp, merch), g in groups.items():
        near = sorted([t for t in g if 0.85 * thr <= t["amount"] < thr], key=lambda t: t["transaction_date"])
        if len(near) >= 2:
            span = (_d(near[-1]["transaction_date"]) - _d(near[0]["transaction_date"])).days
            total = round(sum(t["amount"] for t in near), 2)
            if span <= win and total >= thr:
                exc.append(_exc(near[0], "split_below_threshold", "potential_exception", "high",
                                f"{len(near)} claims at {merch} within {span} days ({', '.join(money(t['amount']) for t in near)}), total {money(total)}",
                                f"Single purchases of {money(thr)} or more need Dean approval; splitting is prohibited",
                                "Each claim is just below the Dean-approval threshold. This pattern can indicate a split purchase; it is not proof. "
                                "Ask whether these were one order.", [f"TXN:{t['transaction_id']}" for t in near] + ["POL:POL-FER@3.0#5", "RULE:R-05"],
                                tids=[t["transaction_id"] for t in near], amount=total))
    by_cat = defaultdict(list)
    for t in txns:
        by_cat[t["expense_category"]].append(t)
    for cat, g in by_cat.items():
        if len(g) < 6:
            continue
        vals = [t["amount"] for t in g]
        mu, sd = statistics.mean(vals), statistics.pstdev(vals)
        for t in g:
            if sd and (t["amount"] - mu) / sd > 2.5:
                exc.append(_exc(t, "statistical_outlier", "potential_exception", "low", f"{money(t['amount'])} vs category mean {money(round(mu, 2))}",
                                "Typical amount for the category", f"z-score {round((t['amount'] - mu) / sd, 1)} within {cat}; unusual, not necessarily wrong.",
                                [f"TXN:{t['transaction_id']}"]))
    weekend = [t["transaction_id"] for t in txns if _d(t["transaction_date"]) and _d(t["transaction_date"]).weekday() >= 5 and t["expense_category"] in ("Meals", "Research Equipment", "Software")]
    if weekend:
        observations.append({"observation": "weekend_transactions", "transaction_ids": weekend,
                             "note": "Weekend dates for meals/equipment/software. Shown for context; travel often spans weekends, so these are not exceptions."})
    return exc, [{"text": "Splitting a purchase to avoid an approval threshold is prohibited.", "evidence_ids": ["POL:POL-FER@3.0#5", "RULE:R-05"]}], {"observations": observations}


def t_identifiers(conn, scope, txns, p):
    emps = {e["employee_id"]: e for e in db.rows(conn.execute("SELECT * FROM employees"))}
    exc = []
    for t in txns:
        e = emps.get(t["employee_id"])
        if not e:
            exc.append(_exc(t, "unknown_employee", "exception", "high", f"Employee ID {t['employee_id']}", "An employee in the master file",
                            "The employee ID does not exist in the employee master file.", [f"TXN:{t['transaction_id']}"]))
            continue
        if (t["employee_name"] or "").strip() != e["employee_name"]:
            other = next((x for x in emps.values() if x["employee_name"] == (t["employee_name"] or "").strip()), None)
            exc.append(_exc(t, "employee_name_mismatch", "potential_exception", "medium", f"Ledger: {t['employee_id']} / '{t['employee_name']}'",
                            f"{t['employee_id']} is {e['employee_name']}" + (f"; '{t['employee_name']}' is {other['employee_id']}" if other else ""),
                            "The employee ID and name on the claim do not match the master file. The expense may be charged to the wrong person's budget.",
                            [f"TXN:{t['transaction_id']}", f"EMP:{t['employee_id']}"] + ([f"EMP:{other['employee_id']}"] if other else [])))
        if t["department"] != e["department"]:
            exc.append(_exc(t, "department_mismatch", "potential_exception", "low", f"Ledger department {t['department']}",
                            f"{e['employee_name']} is in {e['department']}", "Department on the claim differs from the master file.", [f"TXN:{t['transaction_id']}", f"EMP:{t['employee_id']}"]))
    return exc, [{"text": "Claims must identify the claimant correctly so the right budget is charged.", "evidence_ids": ["POL:POL-BUD@1.4#2"]}]


def t_reallocation(conn, scope, txns, p):
    rule = _one_rule(conn, "reallocation_approval_threshold", None, scope)
    thr = rule["value"] if rule else 250
    in_scope = {t["budget_id"] for t in txns if t.get("budget_id")}
    if scope.department:
        in_scope |= {b[0] for b in conn.execute("SELECT budget_id FROM budgets WHERE department = ?", (scope.department,))}
    exc = []
    for c in db.rows(conn.execute("SELECT * FROM budget_changes")):
        if c["to_budget_id"] not in in_scope and c["from_budget_id"] not in in_scope:
            continue
        missing = [n for n, v in (("Department Chair", c["approved_by"]), ("Finance Office", c["finance_approved_by"])) if not v]
        if c["amount"] > thr and missing:
            exc.append(_exc(None, "unapproved_reallocation", "exception", "medium", f"{c['change_id']}: {money(c['amount'])} from {c['from_budget_id']} to {c['to_budget_id']}",
                            f"Chair and Finance approval for reallocations over {money(thr)}", f"Missing approval from: {', '.join(missing)}. Requested by {c['requested_by']} on {c['change_date']}.",
                            [f"BCH:{c['change_id']}", "POL:POL-BUD@1.4#4", "RULE:R-12"], tids=[], amount=c["amount"]))
    return exc, [_rule_ref(rule)] if rule else []


TESTS = {
    "duplicate_detection": t_duplicate, "budget_compliance": t_budget, "missing_documentation": t_missing_docs,
    "policy_threshold": t_threshold, "approval_verification": t_approval, "period_compliance": t_period,
    "amount_reconciliation": t_amounts, "category_compliance": t_category, "unusual_expenditure": t_unusual,
    "identifier_consistency": t_identifiers, "budget_reallocation": t_reallocation,
}


def select_sample(txns: list[dict], params: dict) -> tuple[list[dict], dict]:
    method = (params or {}).get("sample_method", "full")
    n = len(txns)
    if method == "full":
        return txns, {"method": "full_population", "population_size": n, "sample_size": n, "selection_criteria": "All transactions in scope"}
    size = max(1, min(int(params.get("sample_size", 10)), n))
    if method == "random":
        seed = int(params.get("seed", 42))
        pick = sorted(random.Random(seed).sample(txns, size), key=lambda t: t["transaction_id"])
        crit = f"Simple random sample, seed {seed}"
    elif method == "risk_based":
        def risk(t):
            return (t["amount"] >= 2000) * 3 + (t["expense_category"] in ("Lodging", "Research Equipment")) * 2 + (not t.get("receipt_id")) * 3 + t["amount"] / 10000
        pick = sorted(sorted(txns, key=risk, reverse=True)[:size], key=lambda t: t["transaction_id"])
        crit = "Highest risk score: amount ≥ $2,000, lodging/equipment, missing receipt, then amount"
    elif method == "manual":
        ids = set(params.get("manual_ids") or [])
        pick = [t for t in txns if t["transaction_id"] in ids]
        if not pick:
            raise ToolError("Manual sample selected, but none of the given transaction IDs are in the population.")
        crit = "Selected by the auditor"
    else:
        raise ToolError(f"Unknown sample_method '{method}'. Use full, random, risk_based or manual.")
    return pick, {"method": method, "population_size": n, "sample_size": len(pick), "selection_criteria": crit,
                  "selected_ids": [t["transaction_id"] for t in pick],
                  "limitation": "Results from a sample do not establish compliance for the whole population."}


def run_audit_test(conn, scope: Scope, test_type: str, transaction_ids: list[str] | None = None, parameters: dict | None = None,
                   executed_by: str = "agent") -> dict:
    if test_type not in TESTS:
        raise ToolError(f"Unknown test_type '{test_type}'. Available: {', '.join(TESTS)}.")
    params = dict(parameters or {})
    population = scoped_transactions(conn, scope)
    if not population:
        raise ToolError("The engagement has no transactions in scope. Upload a transaction ledger first.")
    if transaction_ids:
        wanted = {t.strip() for t in transaction_ids}
        unknown = wanted - {t["transaction_id"] for t in population}
        if unknown:
            raise ToolError(f"Transaction(s) not in this engagement's population: {', '.join(sorted(unknown))}.")
        population = [t for t in population if t["transaction_id"] in wanted]
    sample, sampling = select_sample(population, params)
    out = TESTS[test_type](conn, scope, sample, params)
    exceptions, criteria = out[0], out[1]
    extra = out[2] if len(out) > 2 else {}
    name, desc = TEST_CATALOG[test_type]
    test_run_id = db.next_id(conn, "audit_tests", "test_run_id", "TR-", 4)
    result = {"test_run_id": test_run_id, "evidence_id": f"TEST:{test_run_id}", "test_type": test_type, "test_name": name,
              "description": desc, "criteria": criteria, "records_examined": len(sample), "population_size": sampling["population_size"],
              "sampling": sampling, "exceptions_count": len(exceptions), "exceptions": exceptions, **extra,
              "note": "Potential exceptions are not proof of fraud, misconduct or policy violation. Review the evidence before concluding."}
    conn.execute("INSERT INTO audit_tests VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                 (test_run_id, scope.engagement_id, scope.run_id, test_type, name, db.j(params), sampling["population_size"], len(sample),
                  len(exceptions), db.j(result), db.j(sampling), executed_by, db.now()))
    return result
