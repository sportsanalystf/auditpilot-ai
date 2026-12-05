"""Deterministic tools: retrieval, transactions, the seeded audit scenarios and evidence validation."""
import pytest

from app.rag.retrieval import search_policy
from app.tools import audit_tests, evidence, validation
from app.tools.context import ToolError

FY = ("2025-07-01", "2026-06-30")


def exc(conn, scope, test_type, **kw):
    return audit_tests.run_audit_test(conn, scope, test_type, **kw)["exceptions"]


def kinds(excs):
    return {(e["exception_kind"], tuple(e["transaction_ids"])) for e in excs}


# 1 policy retrieval
def test_policy_retrieval_returns_lodging_sections_and_conflict(conn):
    r = search_policy(conn, "What is the maximum allowable hotel lodging reimbursement per night?", audit_period=FY)
    ids = [h["evidence_id"] for h in r["results"][:3]]
    assert "POL:POL-FER@3.0#3.1" in ids and "POL:POL-TRV@2.1#2.1" in ids
    assert r["policy_conflicts"] and r["policy_conflicts"][0]["rule_key"] == "lodging_nightly_cap"
    assert all(h["page"] for h in r["results"])


def test_policy_effective_dates_respected(conn):
    r = search_policy(conn, "lodging limit 300 per night revision", audit_period=FY, top_k=8)
    v3 = [h for h in r["results"] if h["version"] == "3.0" and h["document_id"] == "POL-TRV"]
    assert v3 and not any(h["in_effect_for_audit_period"] for h in v3)  # 2026-09-01 policy is outside FY2026


# 2 transaction retrieval
def test_transaction_retrieval_filters(conn, scope):
    r = evidence.get_financial_transactions(conn, scope, employee_id="E-101")
    assert r["count"] == 5 and r["total_amount"] == 5700.00
    assert {x["transaction_id"] for x in r["records"]} == {"T-1001", "T-1002", "T-1006", "T-1009", "T-1012"}


def test_transaction_scope_enforced(conn, scope):
    with pytest.raises(ToolError):
        evidence.get_financial_transactions(conn, scope, department="Engineering")
    with pytest.raises(ToolError):
        evidence.get_financial_transactions(conn, scope, start_date="2026-13-40")


# 3 duplicates
def test_duplicate_detected_and_false_positive_only_potential(conn, scope):
    e = exc(conn, scope, "duplicate_detection")
    assert ("exact_duplicate", ("T-1003", "T-1004")) in kinds(e)
    pot = [x for x in e if x["transaction_ids"] == ["T-1017", "T-1018"]]
    assert pot and pot[0]["classification_hint"] == "potential_exception"


# 4 missing receipt
def test_missing_receipt(conn, scope):
    e = exc(conn, scope, "missing_documentation")
    assert kinds(e) == {("missing_receipt", ("T-1008",))}
    assert e[0]["classification_hint"] == "insufficient_evidence"


# 5 threshold
def test_threshold_violation_and_policy_conflict(conn, scope):
    e = exc(conn, scope, "policy_threshold")
    assert ("lodging_over_cap", ("T-1011",)) in kinds(e)
    assert ("lodging_cap_conflict", ("T-1013",)) in kinds(e)


def test_threshold_uses_auditor_policy_decision(conn, scope):
    scope.policy_decisions = {"lodging_nightly_cap": {"rule_id": "R-02"}}
    e = exc(conn, scope, "policy_threshold")
    assert kinds(e) == {("lodging_over_cap", ("T-1011",))}
    scope.policy_decisions = {"lodging_nightly_cap": {"rule_id": "R-01"}}
    assert ("lodging_over_cap", ("T-1013",)) in kinds(exc(conn, scope, "policy_threshold"))


# 6 approvals
def test_approval_verification(conn, scope):
    k = kinds(exc(conn, scope, "approval_verification"))
    assert ("missing_approval", ("T-1015",)) in k
    assert ("self_approval", ("T-1021",)) in k
    assert ("approved_amount_mismatch", ("T-1030",)) in k


# 7 period
def test_period_compliance(conn, scope):
    k = kinds(exc(conn, scope, "period_compliance"))
    assert ("out_of_period", ("T-1020",)) in k and ("late_submission", ("T-1014",)) in k


def test_other_seeded_scenarios(conn, scope):
    budget = exc(conn, scope, "budget_compliance")
    over = [x for x in budget if x["exception_kind"] == "individual_budget_overrun"]
    assert over and over[0]["amount"] == 700.00 and over[0]["employee_id"] == "E-101"
    assert ("amount_mismatch", ("T-1022",)) in kinds(exc(conn, scope, "amount_reconciliation"))
    assert ("unpermitted_category", ("T-1025",)) in kinds(exc(conn, scope, "category_compliance"))
    assert ("split_below_threshold", ("T-1026", "T-1027", "T-1028")) in kinds(exc(conn, scope, "unusual_expenditure"))
    assert ("employee_name_mismatch", ("T-1029",)) in kinds(exc(conn, scope, "identifier_consistency"))
    re = exc(conn, scope, "budget_reallocation")
    assert re and "BC-002" in re[0]["actual"]


def test_no_false_positive_on_normal_transaction(conn, scope):
    for t in audit_tests.TESTS:
        for e in exc(conn, scope, t):
            assert "T-1005" not in e["transaction_ids"], (t, e)  # a normal, fully compliant textbook purchase


def test_sampling_is_recorded(conn, scope):
    r = audit_tests.run_audit_test(conn, scope, "approval_verification", parameters={"sample_method": "random", "sample_size": 10, "seed": 3})
    assert r["records_examined"] == 10 and r["sampling"]["population_size"] == 30 and len(r["sampling"]["selected_ids"]) == 10
    assert "do not establish" in r["sampling"]["limitation"]


def test_unknown_test_rejected(conn, scope):
    with pytest.raises(ToolError):
        audit_tests.run_audit_test(conn, scope, "not_a_test")


# 8 evidence references
def test_evidence_references_resolve(conn, scope):
    v = validation.validate_refs(conn, ["TXN:T-1011", "POL:POL-FER@3.0#3.1", "DOC:EV-1011@p1", "APR:APR-0001", "RULE:R-02", "BUD:B-IND-101", "BCH:BC-002"])
    assert v["status"] == "supported", [r for r in v["refs"] if not r["valid"]]
    pol = next(r for r in v["refs"] if r["kind"] == "POL")["resolved"]
    assert pol["page"] == 2 and "$225" in pol["excerpt"] and pol["source_document"].endswith(".pdf")


def test_invented_references_are_flagged(conn):
    v = validation.validate_refs(conn, ["TXN:T-9999", "POL:POL-FER@3.0#9.9", "DOC:EV-1011@p7", "made-up"])
    assert v["status"] == "unsupported" and v["valid_count"] == 0
    m = validation.resolve_ref(conn, {"evidence_id": "POL:POL-FER@3.0#3.1", "excerpt": "Lodging is reimbursable up to $500 per night"})
    assert m.get("excerpt_mismatch") is True


def test_missing_evidence_reported_not_fabricated(conn, scope):
    r = evidence.retrieve_supporting_evidence(conn, scope, "T-1008")
    assert r["documents"] == [] and any("No matching receipt" in m for m in r["missing_evidence"])


def test_prompt_injection_flagged_as_data(conn, scope):
    r = evidence.retrieve_supporting_evidence(conn, scope, "T-1024")
    assert any("instructions to an AI" in w for d in r["documents"] for w in d["warnings"])
