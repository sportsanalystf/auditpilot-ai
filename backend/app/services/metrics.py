"""Dashboard, analytics, API usage and ROI. Every number is computed from the database."""
from __future__ import annotations

from collections import defaultdict

from app import config
from app.database import db


def dashboard(conn) -> dict:
    engs = db.rows(conn.execute("SELECT engagement_id, name, department, status, period_start, period_end FROM audit_engagements ORDER BY engagement_id"))
    tx = db.rows(conn.execute("SELECT * FROM transactions"))
    tested_engs = {r[0] for r in conn.execute("SELECT DISTINCT engagement_id FROM audit_tests")}
    tested_tx = set()
    for e in engs:
        if e["engagement_id"] in tested_engs:
            dept = None if (e["department"] or "").lower().startswith("all") else e["department"]
            tested_tx |= {t["transaction_id"] for t in tx if dept is None or t["department"] == dept}
    fs = db.rows(conn.execute("SELECT * FROM audit_findings"))
    open_fs = [f for f in fs if f["review_status"] != "rejected" and f["classification"] != "no_exception"]
    by_type = defaultdict(int)
    for f in open_fs:
        by_type[f["exception_type"]] += 1
    risk = defaultdict(int)
    for f in open_fs:
        risk[f["severity"]] += 1
    monthly = defaultdict(float)
    for t in tx:
        if t["transaction_date"]:
            monthly[t["transaction_date"][:7]] += t["amount"]
    by_dept = defaultdict(float)
    for t in tx:
        by_dept[t["department"]] += t["amount"]
    budgets = db.rows(conn.execute("SELECT * FROM budgets WHERE employee_id IS NULL"))
    bva = []
    for d in sorted({b["department"] for b in budgets}):
        alloc = sum(b["allocated_amount"] for b in budgets if b["department"] == d)
        bva.append({"department": d, "budget": round(alloc, 2), "actual": round(by_dept.get(d, 0), 2)})
    status = defaultdict(int)
    for e in engs:
        status[e["status"]] += 1
    wps = db.rows(conn.execute("SELECT status, COUNT(*) n FROM workpapers WHERE status != 'superseded' GROUP BY status"))
    awaiting = sum(w["n"] for w in wps if w["status"] in ("draft", "preparer_signed"))
    n_wp = conn.execute("SELECT COUNT(DISTINCT engagement_id) FROM workpapers").fetchone()[0]
    usage = conn.execute("SELECT COALESCE(SUM(cost_usd),0), COALESCE(SUM(input_tokens),0), COALESCE(SUM(output_tokens),0) FROM api_usage").fetchone()
    roi = config.ROI_DEFAULTS
    hours_saved = round(n_wp * roi["workpapers_per_audit"] * roi["manual_hours_per_workpaper"] * roi["time_saved_pct"] / 100, 1)
    activity = db.rows(conn.execute("SELECT actor, actor_role, action, engagement_id, object_type, object_id, created_at FROM audit_log ORDER BY id DESC LIMIT 15"))
    return {
        "kpis": {
            "engagements": len(engs), "in_progress": sum(1 for e in engs if e["status"] not in ("completed", "planning")),
            "completed": sum(1 for e in engs if e["status"] == "completed"), "planning": sum(1 for e in engs if e["status"] == "planning"),
            "transactions_total": len(tx), "transactions_analyzed": len(tested_tx),
            "expenditure_total": round(sum(t["amount"] for t in tx), 2),
            "expenditure_reviewed": round(sum(t["amount"] for t in tx if t["transaction_id"] in tested_tx), 2),
            "exceptions": len(open_fs), "high_risk": risk.get("high", 0),
            "missing_documentation": sum(1 for f in open_fs if f["exception_type"] in ("missing_receipt", "missing_documentation", "missing_business_purpose")),
            "duplicates": sum(1 for f in open_fs if "duplicate" in (f["exception_type"] or "")),
            "budget_overruns": sum(1 for f in open_fs if "budget" in (f["exception_type"] or "") or "overrun" in (f["exception_type"] or "")),
            "workpapers_awaiting_approval": awaiting, "estimated_hours_saved": hours_saved,
            "api_cost_usd": round(usage[0], 4), "tokens": int(usage[1] + usage[2]),
        },
        "hours_saved_basis": f"Modeled: {n_wp} drafted workpaper set(s) × {roi['workpapers_per_audit']} papers × {roi['manual_hours_per_workpaper']} h × {roi['time_saved_pct']}% saved. An assumption, not a measurement.",
        "status_distribution": [{"status": k, "count": v} for k, v in status.items()],
        "expenditure_by_department": [{"department": k, "amount": round(v, 2)} for k, v in sorted(by_dept.items(), key=lambda x: -x[1])],
        "exceptions_by_category": [{"category": k.replace("_", " "), "count": v} for k, v in sorted(by_type.items(), key=lambda x: -x[1])],
        "risk_distribution": [{"severity": k, "count": risk.get(k, 0)} for k in ("high", "medium", "low")],
        "monthly_expenditure": [{"month": k, "amount": round(v, 2)} for k, v in sorted(monthly.items()) if "2025-07" <= k <= "2026-06"],
        "budget_vs_actual": bva,
        "engagements": engs,
        "activity": activity,
    }


def analytics(conn) -> dict:
    tx = db.rows(conn.execute("SELECT * FROM transactions"))
    by_cat = defaultdict(float)
    by_dept_cat = defaultdict(lambda: defaultdict(float))
    for t in tx:
        by_cat[t["expense_category"]] += t["amount"]
        by_dept_cat[t["department"]][t["expense_category"]] += t["amount"]
    ind = db.rows(conn.execute("SELECT b.*, e.employee_name FROM budgets b LEFT JOIN employees e ON e.employee_id = b.employee_id WHERE b.employee_id IS NOT NULL"))
    spent = defaultdict(float)
    for t in tx:
        spent[t["employee_id"]] += t["amount"]
    util = [{"employee_id": b["employee_id"], "employee_name": b["employee_name"], "department": b["department"], "budget": b["allocated_amount"],
             "spent": round(spent.get(b["employee_id"], 0), 2), "utilization_pct": round(100 * spent.get(b["employee_id"], 0) / b["allocated_amount"], 1)}
            for b in ind]
    fs = db.rows(conn.execute("SELECT f.*, e.name AS engagement FROM audit_findings f JOIN audit_engagements e ON e.engagement_id = f.engagement_id"))
    rec = defaultdict(lambda: {"count": 0, "accepted": 0, "rejected": 0, "pending": 0})
    for f in fs:
        r = rec[f["exception_type"]]
        r["count"] += 1
        r[{"accepted": "accepted", "edited": "accepted", "rejected": "rejected"}.get(f["review_status"], "pending")] += 1
    reviews = db.rows(conn.execute("SELECT decision, COUNT(*) n FROM human_reviews GROUP BY decision"))
    return {
        "expenditure_by_category": [{"category": k, "amount": round(v, 2)} for k, v in sorted(by_cat.items(), key=lambda x: -x[1])],
        "department_category": [{"department": d, **{k: round(v, 2) for k, v in cats.items()}} for d, cats in by_dept_cat.items()],
        "budget_utilization": sorted(util, key=lambda x: -x["utilization_pct"]),
        "recurring_exceptions": [{"exception_type": k.replace("_", " "), **v} for k, v in sorted(rec.items(), key=lambda x: -x[1]["count"])],
        "review_decisions": reviews,
        "ai_acceptance_rate": round(100 * sum(1 for f in fs if f["review_status"] in ("accepted", "edited")) / max(1, sum(1 for f in fs if f["review_status"] != "pending")), 1),
    }


def usage(conn) -> dict:
    calls = db.rows(conn.execute("SELECT * FROM api_usage ORDER BY id DESC LIMIT 200"))
    runs = db.rows(conn.execute("SELECT run_id, engagement_id, run_type, status, started_at, ended_at, iterations, tool_calls, input_tokens, output_tokens, cost_usd, model, prompt_version, error "
                                "FROM agent_runs ORDER BY started_at DESC"))
    tot = conn.execute("SELECT COUNT(*), COALESCE(SUM(input_tokens),0), COALESCE(SUM(output_tokens),0), COALESCE(SUM(cost_usd),0), "
                       "COALESCE(AVG(latency_ms),0), SUM(status='error'), COALESCE(SUM(cache_read_tokens),0), COALESCE(SUM(cache_write_tokens),0) FROM api_usage").fetchone()
    by_purpose = db.rows(conn.execute("SELECT purpose, COUNT(*) calls, SUM(input_tokens) input_tokens, SUM(cache_read_tokens) cache_read_tokens, SUM(output_tokens) output_tokens, ROUND(SUM(cost_usd),5) cost_usd "
                                      "FROM api_usage GROUP BY purpose ORDER BY cost_usd DESC"))
    wp_runs = [r for r in runs if r["run_type"] == "audit" and r["status"] in ("completed", "completed_with_gaps")]
    per_engagement = db.rows(conn.execute("SELECT engagement_id, ROUND(SUM(cost_usd),5) cost_usd, SUM(input_tokens) input_tokens, SUM(output_tokens) output_tokens "
                                          "FROM agent_runs GROUP BY engagement_id"))
    return {"totals": {"calls": tot[0], "input_tokens": tot[1], "output_tokens": tot[2], "cost_usd": round(tot[3], 5), "avg_latency_ms": round(tot[4]),
                       "errors": tot[5] or 0, "cache_read_tokens": tot[6], "cache_write_tokens": tot[7],
                       "cache_hit_pct": round(100 * tot[6] / tot[1], 1) if tot[1] else 0},
            "by_purpose": by_purpose, "runs": runs, "calls": calls, "per_engagement": per_engagement,
            "measured_cost_per_audit_run": round(sum(r["cost_usd"] for r in wp_runs) / len(wp_runs), 5) if wp_runs else None,
            "pricing": {k: {"input_per_mtok": v[0], "output_per_mtok": v[1]} for k, v in config.MODEL_PRICING.items()},
            "model": config.ANTHROPIC_MODEL}


def roi(conn, p: dict) -> dict:
    a = {**config.ROI_DEFAULTS, **{k: float(v) for k, v in p.items() if k in config.ROI_DEFAULTS and v not in (None, "")}}
    manual_hours = a["audits_per_year"] * a["workpapers_per_audit"] * a["manual_hours_per_workpaper"]
    saved_hours = manual_hours * a["time_saved_pct"] / 100
    labor_value = saved_hours * a["hourly_cost"]
    ai_cost = a["audits_per_year"] * a["workpapers_per_audit"] * a["ai_cost_per_workpaper"]
    platform_cost = a["subscription_cost"] + ai_cost
    net = labor_value - platform_cost
    monthly = labor_value / 12
    u = usage(conn)
    return {"assumptions": a,
            "results": {"annual_manual_hours": round(manual_hours, 1), "annual_hours_saved": round(saved_hours, 1), "annual_labor_value": round(labor_value, 2),
                        "annual_ai_cost": round(ai_cost, 2), "total_platform_cost": round(platform_cost, 2), "net_annual_benefit": round(net, 2),
                        "roi_pct": round(100 * net / platform_cost, 1) if platform_cost else None,
                        "payback_months": round(platform_cost / monthly, 1) if monthly else None},
            "measured": {"api_cost_usd_to_date": u["totals"]["cost_usd"], "audit_runs": len([r for r in u["runs"] if r["run_type"] == "audit"]),
                         "measured_cost_per_audit_run": u["measured_cost_per_audit_run"]},
            "pricing_tiers": [
                {"tier": "Small organizations", "price": "$5,000–$12,000 / year", "includes": "Limited engagements, basic ingestion, standard templates"},
                {"tier": "Mid-market enterprises", "price": "$15,000–$40,000 / year", "includes": "Multiple departments, configurable policies, collaboration, advanced reporting"},
                {"tier": "Large enterprises and financial institutions", "price": "Custom", "includes": "Advanced access control, dedicated infrastructure, integrations, governance"},
            ],
            "note": "Modeled savings use the editable assumptions above. They are hypotheses to validate with pilots, not measured results. "
                    "Pricing tiers are proposed experiments, not validated market prices."}
