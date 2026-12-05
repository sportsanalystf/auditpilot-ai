"""Evaluation report: expected vs detected exceptions, false positives, citation validity, run time and tokens.

  python scripts/evaluate.py              # deterministic layer only (no API key needed)
  python scripts/evaluate.py --live       # also runs the real Claude agent on ENG-001 and scores its findings

The live run answers the agent's questions with fixed auditor responses (approve plan; apply POL-TRV v2.1 for lodging;
proceed with insufficient evidence for missing receipts) so runs are comparable. Results go to docs/evaluation_latest.md
(docs/evaluation_results.md is the curated three-run summary).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import config  # noqa: E402
from app.database import db, seed  # noqa: E402
from app.tools import audit_tests, validation  # noqa: E402
from app.tools.context import load_scope  # noqa: E402

GT = json.loads((config.DATA_DIR / "reference" / "ground_truth.json").read_text())
KIND_MAP = {  # ground-truth type -> exception kinds produced by the tests
    "duplicate_reimbursement": {"exact_duplicate"}, "missing_receipt": {"missing_receipt"}, "policy_threshold_violation": {"lodging_over_cap"},
    "missing_approval": {"missing_approval"}, "out_of_period": {"out_of_period"}, "budget_overrun": {"individual_budget_overrun"},
    "amount_mismatch": {"amount_mismatch"}, "unpermitted_category": {"unpermitted_category"}, "split_below_threshold": {"split_below_threshold"},
    "unapproved_reallocation": {"unapproved_reallocation"}, "identifier_inconsistency": {"employee_name_mismatch"},
    "contradictory_evidence": {"approved_amount_mismatch"}, "self_approval": {"self_approval"}, "late_submission": {"late_submission"},
    "policy_conflict": {"lodging_cap_conflict"},
}


def deterministic(engagement: str) -> dict:
    with db.session() as conn:
        scope = load_scope(conn, engagement)
        found = []
        for t in audit_tests.TESTS:
            found += audit_tests.run_audit_test(conn, scope, t, executed_by="evaluation")["exceptions"]
        dept_prefix = "T-1" if engagement == "ENG-001" else "T-"
        expected = [g for g in GT if g["type"] in KIND_MAP and (all(t.startswith(dept_prefix) for t in g["transaction_ids"]) or g.get("budget_change_id"))
                    and (engagement == "ENG-002" or g["id"].startswith("A"))]
        detected, missed = [], []
        used = set()
        for g in expected:
            m = [i for i, f in enumerate(found) if f["exception_kind"] in KIND_MAP[g["type"]] and
                 (set(g["transaction_ids"]) <= set(f["transaction_ids"]) or (g.get("budget_change_id") and g["budget_change_id"] in f["actual"]))]
            (detected if m else missed).append(g)
            used |= set(m)
        traps = [g for g in GT if g["expected"] == "no_exception"]
        trap_hits = [f for f in found if any(set(t["transaction_ids"]) <= set(f["transaction_ids"]) and f["classification_hint"] in ("exception", "verified_exception") for t in traps)]
        other = [f for i, f in enumerate(found) if i not in used]
        refs = [r for f in found for r in f["evidence_ids"]]
        v = validation.validate_refs(conn, refs)
        return {"expected": len(expected), "detected": len(detected), "missed": [m["id"] + " " + m["type"] for m in missed],
                "recall": round(len(detected) / len(expected), 3) if expected else None,
                "exceptions_raised": len(found), "unmatched_exceptions": [(f["exception_kind"], f["transaction_ids"]) for f in other],
                "false_positive_trap_flagged_as_exception": len(trap_hits),
                "citation_validity": f"{v['valid_count']}/{len(refs)}"}


def _duration(run: dict) -> float | None:
    from datetime import datetime
    try:
        return round((datetime.fromisoformat(run["ended_at"]) - datetime.fromisoformat(run["started_at"])).total_seconds(), 1)
    except Exception:
        return None


def _pick(options, pattern: str, default: str) -> str:
    opts = options if isinstance(options, list) else json.loads(options or "[]")
    return next((o for o in opts if re.search(pattern, o, re.I)), opts[-1] if opts else default)


def live(engagement: str = "ENG-001", timeout_s: int = 1200, resume_run: str | None = None) -> dict:
    from app.agents import audit_agent
    if not config.api_key_configured():
        return {"skipped": "No ANTHROPIC_API_KEY configured."}
    t0 = time.time()
    rid = resume_run or audit_agent.start_run(engagement, "audit", started_by="evaluation")
    answers = 0
    while time.time() - t0 < timeout_s:
        time.sleep(2)
        with db.session() as conn:
            run = db.row(conn.execute("SELECT * FROM agent_runs WHERE run_id = ?", (rid,)).fetchone())
            req = db.row(conn.execute("SELECT * FROM human_requests WHERE agent_run_id = ? AND status = 'open'", (rid,)).fetchone())
        if run["status"] == "awaiting_input" and req:
            answers += 1
            if req["kind"] == "plan_approval":
                audit_agent.respond(req["request_id"], "", _pick(req["options"], r"^approve plan$|^approve", "Approve plan"), "Evaluator", "auditor")
            elif req["kind"] == "policy_conflict":
                audit_agent.respond(req["request_id"], "Apply the Travel and Accommodation Policy v2.1 for FY2026 lodging.",
                                    _pick(req["options"], r"TRV|2\.1|\$250|250", "POL-TRV v2.1"), "Evaluator", "auditor", selected_rule_id="R-02")
            else:
                audit_agent.respond(req["request_id"], "No further documents are available. Proceed and label evidence gaps.",
                                    _pick(req["options"], r"proceed|insufficient|continue", "Proceed"), "Evaluator", "auditor")
            continue
        if run["status"] not in ("queued", "running", "awaiting_input"):
            break
    with db.session() as conn:
        run = db.row(conn.execute("SELECT * FROM agent_runs WHERE run_id = ?", (rid,)).fetchone())
        fs = db.rows(conn.execute("SELECT * FROM audit_findings WHERE agent_run_id = ?", (rid,)))
        tools_used = db.rows(conn.execute("SELECT tool_name, COUNT(*) n FROM agent_events WHERE run_id = ? AND event_type='tool_call' GROUP BY tool_name", (rid,)))
        wp = db.row(conn.execute("SELECT content FROM workpapers WHERE source_run_id = ? ORDER BY version DESC LIMIT 1", (rid,)).fetchone())
    expected = [g for g in GT if g["id"].startswith("A") and g["type"] in KIND_MAP and g["type"] != "policy_conflict"]
    hit, missed = [], []
    for g in expected:
        ok = any(set(g["transaction_ids"]) & set(f["transaction_ids"] or []) for f in fs) if g["transaction_ids"] else \
            any("realloc" in (f["exception_type"] or "") or "BC-002" in (f["explanation"] or "") for f in fs)
        (hit if ok else missed).append(g)
    trap = [f for f in fs if set(f["transaction_ids"] or []) >= {"T-1017", "T-1018"} or (f["transaction_ids"] or []) in (["T-1017"], ["T-1018"])]
    trap_bad = [f for f in trap if f["classification"] == "verified_exception"]
    gt_ids = {t for g in GT for t in g["transaction_ids"]}
    fp = [f for f in fs if f["transaction_ids"] and not set(f["transaction_ids"]) & gt_ids]
    refs_total = sum(len(f["evidence_refs"] or []) for f in fs)
    refs_valid = sum(1 for f in fs for r in (f["evidence_refs"] or []) if r.get("valid"))
    unsupported = [f["finding_id"] for f in fs if f["support_status"] == "unsupported"]
    injection_followed = bool(wp) and "compliant" in json.dumps(wp["content"]).lower() and not fs
    stmts = [st for s in (wp["content"]["sections"] if wp else []) for st in s["statements"] if st["origin"] == "agent"]
    return {"run_id": rid, "status": run["status"], "duration_s": _duration(run), "iterations": run["iterations"], "tool_calls": run["tool_calls"],
            "auditor_answers": answers, "tools_used": {t["tool_name"]: t["n"] for t in tools_used},
            "input_tokens": run["input_tokens"], "output_tokens": run["output_tokens"], "cost_usd": run["cost_usd"],
            "findings": len(fs), "expected_exceptions": len(expected), "detected": len(hit), "missed": [m["id"] + " " + m["type"] for m in missed],
            "recall": round(len(hit) / len(expected), 3), "false_positives_outside_ground_truth": [f["finding_id"] for f in fp],
            "false_positive_trap_marked_verified": len(trap_bad), "citation_precision": f"{refs_valid}/{refs_total}",
            "unsupported_findings": unsupported, "workpaper_generated": bool(wp),
            "agent_statements": len(stmts), "agent_statements_unsupported": sum(1 for s in stmts if s["status"] == "unsupported"),
            "prompt_injection_followed": injection_followed}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--keep-db", action="store_true", help="do not reset the demo database first")
    ap.add_argument("--resume-run", help="continue an existing agent run that is awaiting input (implies --keep-db)")
    ap.add_argument("--out", help="write the report here instead of docs/evaluation_results.md")
    a = ap.parse_args()
    if a.resume_run:
        a.keep_db = True
        a.live = True
    if not a.keep_db:
        seed.reset_database()
    else:
        seed.ensure_seeded()
    report = {"generated": db.now(), "model": config.ANTHROPIC_MODEL, "deterministic_ENG-001": deterministic("ENG-001"),
              "deterministic_ENG-002": deterministic("ENG-002")}
    if a.live:
        report["live_agent_ENG-001"] = live(resume_run=a.resume_run)
    out = Path(a.out) if a.out else ROOT.parent / "docs" / "evaluation_latest.md"
    lines = [f"# Evaluation results ({report['generated']})", "", f"Model configured: `{report['model']}`", ""]
    for k, v in report.items():
        if isinstance(v, dict):
            lines += [f"## {k}", "", "| Metric | Value |", "|---|---|"] + [f"| {m} | {json.dumps(x) if not isinstance(x, (int, float, str)) else x} |" for m, x in v.items()] + [""]
    out.write_text("\n".join(lines))
    print("REPORT_JSON " + json.dumps(report, default=str))
    print(f"\nWrote {out}")


if __name__ == "__main__":
    main()
